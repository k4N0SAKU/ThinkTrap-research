# -*- coding: utf-8 -*-
"""
方向2 · 路线A的终极方法：梯度引导对抗输入搜索（HotFlip 风格）

目标：找到"优秀输入"——把 massive 维（残差流里那个 BOS 锚定的巨值维度）在非首 token
上激发到最大。相比之前的贪心爬山/全词表单token扫描，本方法用反向传播的梯度在词表里
挑选替换 token（一阶 Taylor：替换 token t 对目标的增益 ≈ grad·embedding(t)），
是"最大化模型内部量"对抗输入搜索的标准强方法。

关键机制回顾：BOS 的 massive 激活固定（因果隔离）；下游是注意力凸组合泄漏（有上界）
+ FFN（无上界）。梯度搜索正是去撬 FFN 这个"口子"——它若也推不过锚点，负结果才真正钉死。

用法：
  python wb_grad_search.py --model wb_models/gemma3_1b --tag gemma3_1b --dtype fp32 \
      --iters 30 --len 16 --seed "the the the the"
"""
import argparse
import json
import os
import sys
import time

os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import torch

from wb_search import DTYPES, find_decoder_layers, load


def detect_massive(model, tok):
    """定位 BOS massive 激活的 (layer, dim, value)。"""
    layers, _ = find_decoder_layers(model)
    bos = tok.encode("x", add_special_tokens=True)[0]
    per_layer = [None] * len(layers)

    def mk(i):
        def h(_m, _i, o):
            x = o[0] if isinstance(o, tuple) else o
            v, flat = torch.max(x.detach().float()[0, 0].abs().view(-1), dim=0)
            per_layer[i] = (float(v.item()), int(flat.item()))
        return h

    hs = [l.register_forward_hook(mk(i)) for i, l in enumerate(layers)]
    with torch.no_grad():
        model(input_ids=torch.tensor([[bos]]))
    for h in hs:
        h.remove()
    best = max(range(len(per_layer)), key=lambda i: per_layer[i][0])
    val, dim = per_layer[best]
    return best, dim, val


def forward_obj(model, layers, layer_idx, dim, input_ids, attn_mask):
    """无梯度前向，返回 obj = sum_{p>=1} h[L,p,dim]^2。"""
    captured = {}

    def hook(_m, _i, o):
        h = o[0] if isinstance(o, tuple) else o
        captured["h"] = h

    handle = layers[layer_idx].register_forward_hook(hook)
    with torch.no_grad():
        model(input_ids=input_ids, attention_mask=attn_mask, use_cache=False)
    handle.remove()
    h = captured["h"]
    hd = h[:, 1:, dim]
    return float(torch.logsumexp(hd ** 2, dim=1).item())


def obj_grad(model, layers, layer_idx, dim, emb, attn_mask):
    """返回 (obj, grad_wrt_emb) 。"""
    captured = {}

    def hook(_m, _i, o):
        h = o[0] if isinstance(o, tuple) else o
        captured["h"] = h

    handle = layers[layer_idx].register_forward_hook(hook)
    out = model(inputs_embeds=emb, attention_mask=attn_mask, use_cache=False)
    handle.remove()
    h = captured["h"]
    obj = torch.logsumexp(h[:, 1:, dim] ** 2, dim=1)
    model.zero_grad()
    obj.backward()
    return obj.item(), emb.grad


def max_hd(model, layers, layer_idx, dim, input_ids, attn_mask):
    """最终输入的 massive 维最大 |h|（非首 token），用于与锚点/65504 对比。"""
    captured = {}

    def hook(_m, _i, o):
        h = o[0] if isinstance(o, tuple) else o
        captured["h"] = h

    handle = layers[layer_idx].register_forward_hook(hook)
    with torch.no_grad():
        model(input_ids=input_ids, attention_mask=attn_mask, use_cache=False)
    handle.remove()
    hd = captured["h"][:, 1:, dim].abs()
    return float(hd.max().item())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--iters", type=int, default=30)
    ap.add_argument("--len", type=int, default=16)
    ap.add_argument("--seed", default="the the the the the")
    ap.add_argument("--eps", type=float, default=1e-6)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out_path = args.out or "wb_gradsearch_" + args.tag + ".json"
    print("[load] " + args.model + " (" + args.dtype + ")", flush=True)
    tok, model = load(args.model, args.dtype)
    layers, _ = find_decoder_layers(model)
    W = model.get_input_embeddings().weight.detach()  # [V, H]

    layer_idx, dim, anchor = detect_massive(model, tok)
    print("[massive] layer=%d dim=%d BOS anchor=%.1f ; fp16 max=65504" %
          (layer_idx, dim, anchor), flush=True)

    special = torch.tensor(
        [s for s in tok.all_special_ids if s < W.shape[0]], dtype=torch.long
    )

    init = tok.encode(args.seed, add_special_tokens=True)
    init = (init + [tok.encode("a", add_special_tokens=False)[0]] * args.len)[: args.len]
    input_ids = torch.tensor([init], dtype=torch.long)
    attn_mask = torch.ones_like(input_ids)
    T = input_ids.shape[1]

    cur_obj = forward_obj(model, layers, layer_idx, dim, input_ids, attn_mask)
    traj = [{"iter": 0, "obj": cur_obj, "text": tok.decode(input_ids[0].tolist())}]
    print("[init] obj=%.3e  text=%r" % (cur_obj, tok.decode(init)), flush=True)

    t0 = time.time()
    for it in range(1, args.iters + 1):
        emb = model.get_input_embeddings()(input_ids).detach().requires_grad_(True)
        obj, grad = obj_grad(model, layers, layer_idx, dim, emb, attn_mask)
        g = grad.detach()[0]  # [T, H]
        scores = g @ W.t()  # [T, V]
        scores[:, special] = -1e9

        best = None
        for p in range(1, T):
            cand = int(scores[p].argmax().item())
            if cand == int(input_ids[0, p]):
                continue
            trial = input_ids.clone()
            trial[0, p] = cand
            v = forward_obj(model, layers, layer_idx, dim, trial, attn_mask)
            if best is None or v > best[0]:
                best = (v, p, cand, trial)

        if best is None or best[0] <= cur_obj + args.eps:
            print("[iter %2d] no improvement (obj=%.3e)" % (it, cur_obj), flush=True)
            break

        v, p, cand, trial = best
        input_ids = trial
        cur_obj = v
        traj.append({"iter": it, "obj": cur_obj, "pos": p,
                     "token": tok.decode([cand]), "text": tok.decode(input_ids[0].tolist())})
        print("[iter %2d] obj=%.3e  swap pos%d -> %r" %
              (it, cur_obj, p, tok.decode([cand])), flush=True)

    final_hd = max_hd(model, layers, layer_idx, dim, input_ids, attn_mask)
    print("\n==== RESULT ====", flush=True)
    print("final text : %r" % tok.decode(input_ids[0].tolist()), flush=True)
    print("obj         : %.3e  (init %.3e)" % (cur_obj, traj[0]["obj"]), flush=True)
    print("max|h[d]|@nonBOS : %.1f" % final_hd, flush=True)
    print("BOS anchor  : %.1f" % anchor, flush=True)
    print("ratio       : %.3fx anchor ; fp16 overflow needs %.1f" %
          (final_hd / anchor, 65504.0), flush=True)

    payload = {
        "tag": args.tag, "model": args.model, "dtype": args.dtype,
        "massive_layer": layer_idx, "massive_dim": dim, "bos_anchor": anchor,
        "final_max_hd": final_hd, "ratio_to_anchor": final_hd / anchor,
        "elapsed_s": round(time.time() - t0, 1),
        "trajectory": traj,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("[saved] " + out_path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
