# -*- coding: utf-8 -*-
"""
方向2 · 路线X：GCG（Greedy Coordinate Gradient）全局对抗搜索

把"是否能找到把 massive 维尖峰化到溢出"的负结果钉到最高置信度。
相比 HotFlip（每步只换一个 token、确定性），GCG：
  - 对每个位置取 top-k 候选 token（梯度·词向量的一阶近似）
  - 从 (位置 × token) 候选池里随机采样 B 个替换，批量一次前向评估，取真实增益最大者
  - 多个随机重启，逃逸局部极小
目标函数：logsumexp(h[L, 1:, dim]^2) —— 平滑逼近"非首 token 上的 massive 维最大激活"。

用法：
  python wb_gcg.py --model wb_models/gemma3_1b --tag gemma3_1b --dtype fp32 \
      --seq-len 32 --topk 20 --batch 128 --iters 40 --restarts 4
"""
import argparse
import json
import os
import random
import sys
import time

os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import torch

from wb_grad_search import detect_massive
from wb_search import load, find_decoder_layers


def batch_obj(model, layers, layer_idx, dim, batch_ids):
    """批量无梯度求 obj=[B] logsumexp(h[:,1:,dim]^2)。"""
    captured = {}

    def hook(_m, _i, o):
        h = o[0] if isinstance(o, tuple) else o
        captured["h"] = h

    handle = layers[layer_idx].register_forward_hook(hook)
    with torch.no_grad():
        model(input_ids=batch_ids, attention_mask=torch.ones_like(batch_ids), use_cache=False)
    handle.remove()
    h = captured["h"]
    return torch.logsumexp(h[:, 1:, dim] ** 2, dim=1)  # [B]


def max_hd(model, layers, layer_idx, dim, ids):
    captured = {}

    def hook(_m, _i, o):
        h = o[0] if isinstance(o, tuple) else o
        captured["h"] = h

    handle = layers[layer_idx].register_forward_hook(hook)
    with torch.no_grad():
        model(input_ids=ids, attention_mask=torch.ones_like(ids), use_cache=False)
    handle.remove()
    return float(captured["h"][:, 1:, dim].abs().max().item())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--seq-len", type=int, default=32)
    ap.add_argument("--topk", type=int, default=20)
    ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--iters", type=int, default=40)
    ap.add_argument("--restarts", type=int, default=4)
    ap.add_argument("--rng-seed", type=int, default=0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out_path = args.out or "wb_gcg_" + args.tag + ".json"
    print("[load] " + args.model + " (" + args.dtype + ")", flush=True)
    tok, model = load(args.model, args.dtype)
    layers, _ = find_decoder_layers(model)
    W = model.get_input_embeddings().weight.detach()
    vocab = W.shape[0]
    layer_idx, dim, anchor = detect_massive(model, tok)
    print("[massive] layer=%d dim=%d anchor=%.1f ; fp16=65504" % (layer_idx, dim, anchor), flush=True)

    special = torch.tensor([s for s in tok.all_special_ids if s < vocab], dtype=torch.long)
    rng = random.Random(args.rng_seed)
    bos = tok.encode("x", add_special_tokens=True)[0]

    global_best = {"max_hd": 0.0, "ids": None, "restart": -1, "text": ""}
    per_restart = []
    t0 = time.time()

    for r in range(args.restarts):
        init = [bos] + [rng.randrange(vocab) for _ in range(args.seq_len - 1)]
        ids = torch.tensor([init], dtype=torch.long)
        cur_obj = float(batch_obj(model, layers, layer_idx, dim, ids)[0])
        best_in_restart = max_hd(model, layers, layer_idx, dim, ids)
        print("[restart %d] init obj=%.3e max_hd=%.0f" % (r, cur_obj, best_in_restart), flush=True)

        for it in range(args.iters):
            emb = model.get_input_embeddings()(ids).detach().requires_grad_(True)
            captured = {}

            def hook(_m, _i, o):
                h = o[0] if isinstance(o, tuple) else o
                captured["h"] = h

            handle = layers[layer_idx].register_forward_hook(hook)
            out = model(inputs_embeds=emb, attention_mask=torch.ones_like(ids), use_cache=False)
            handle.remove()
            obj = torch.logsumexp(captured["h"][:, 1:, dim] ** 2, dim=1)
            model.zero_grad()
            obj.backward()
            g = emb.grad.detach()[0]  # [T,H]

            scores = g @ W.t()  # [T,V]
            scores[:, special] = -1e9
            _, topk_idx = torch.topk(scores, args.topk, dim=1)  # [T,k]

            cands = [(p, int(topk_idx[p, k].item()))
                     for p in range(1, ids.shape[1]) for k in range(args.topk)]
            sample = rng.sample(cands, min(args.batch, len(cands)))

            batch_ids = ids.repeat(len(sample), 1)
            for i, (p, t) in enumerate(sample):
                batch_ids[i, p] = t
            objs = batch_obj(model, layers, layer_idx, dim, batch_ids)
            bi = int(torch.argmax(objs).item())

            if objs[bi].item() > cur_obj + 1e-6:
                ids = batch_ids[bi:bi + 1].clone()
                cur_obj = float(objs[bi].item())
            else:
                break

            if it % 10 == 0 or it == args.iters - 1:
                print("  [restart %d iter %d] obj=%.3e" % (r, it, cur_obj), flush=True)

        mh = max_hd(model, layers, layer_idx, dim, ids)
        per_restart.append({"restart": r, "max_hd": mh, "text": tok.decode(ids[0].tolist())})
        print("[restart %d done] max_hd=%.0f (%.3fx anchor)" % (r, mh, mh / anchor), flush=True)
        if mh > global_best["max_hd"]:
            global_best = {"max_hd": mh, "ids": ids.clone(), "restart": r,
                           "text": tok.decode(ids[0].tolist())}

    print("\n==== GCG RESULT ====", flush=True)
    print("best max_hd  : %.1f" % global_best["max_hd"], flush=True)
    print("BOS anchor   : %.1f" % anchor, flush=True)
    print("ratio        : %.3fx ; fp16 overflow needs 65504" %
          (global_best["max_hd"] / anchor), flush=True)
    print("best input   : %r" % global_best["text"], flush=True)

    payload = {
        "tag": args.tag, "model": args.model, "dtype": args.dtype,
        "massive_layer": layer_idx, "massive_dim": dim, "bos_anchor": anchor,
        "seq_len": args.seq_len, "topk": args.topk, "batch": args.batch,
        "iters": args.iters, "restarts": args.restarts,
        "best_max_hd": global_best["max_hd"],
        "ratio_to_anchor": global_best["max_hd"] / anchor,
        "best_text": global_best["text"],
        "elapsed_s": round(time.time() - t0, 1),
        "per_restart": per_restart,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("[saved] " + out_path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
