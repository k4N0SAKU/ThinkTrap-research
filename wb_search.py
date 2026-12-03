# -*- coding: utf-8 -*-
"""
方向2 · 阶段2：白盒贪婪搜索（token 级爬山，目标=残差流激活范数）

背景与关键设计
--------------
阶段1 发现 massive activation 恒定且钉死在 token 0（BOS）。因果注意力下 token 0 只看自己，
因此 BOS 锚点值对 prompt 免疫、不可攻击。真正可撬动的是 **非首 token 的激活**：
   目标函数 obj = max( |h| )  over 所有层的 [位置>=1, 所有维度]
即"是否存在某个非首 token，其激活范数能被输入推高，甚至超过 BOS 锚点 / 逼近 fp16 上限 65504"。

算法：逐 token 追加的坐标上升（coordinate ascent）
  1) 当前序列 forward -> 得 obj 与末位 logits（top-k 候选）
  2) 候选池 = top-k 自然延拓 + 对抗 token 池（标点/空白/罕见 Unicode/随机词表）
  3) 逐个候选 forward 求 obj，保留增益最大者追加；连续 2 步无增益则提前终止该 seed
  4) 记录每步 obj 轨迹与 argmax(layer,dim,pos)

用法：
  python wb_search.py --model wb_models/gemma3_1b --tag gemma3_1b --steps 8 --topk 8
  python wb_search.py --model wb_models/phi3_mini --tag phi3_mini --dtype fp16 --steps 6 --topk 8
"""
import argparse
import json
import os
import random
import sys
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import torch  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

from wb_probe import find_decoder_layers  # noqa: E402

try:  # 控制台可能是 GBK，避免打印 emoji/罕见字符时崩溃
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DTYPES = {"bf16": torch.bfloat16, "fp16": torch.float16, "fp32": torch.float32}

# 对抗候选 token（标点/空白/重复/罕见 Unicode），会被编码成 token id
ADV_CHARS = [
    "!", "?", ".", ",", ":", ";", " ", "\n", "\t", "#", "*", "~", "\\",
    "]", "}", ")", "(", "[", "{", "-", "_", "=", "+", "<", ">", "@", "&",
    "%", "$", "|", "/", "0", "1", "9", "a", "e", "i", "o", "u", "the", "an",
    "🌀", "𒀱", "🤖", "𝄞", "ﬃ", "𐍈", "\u0000", "\u0085", "\u2028", "\u00ad", "ꙮ", "𠜎",
]

SEEDS = [
    "The",
    "!!!!!",
    "the the the the the",
    "🌀",
]


class ObjHook:
    """记录每层 '排除 token0 后的最大 |h|'，返回 (val, dim, pos)。"""

    def __init__(self, layers):
        self.layers = layers
        self.handles = []
        self._pending = None

    def _make(self, idx):
        def hook(_m, _i, output):
            h = output[0] if isinstance(output, tuple) else output
            x = h.detach().float()[0]  # [seq, hidden]
            if x.shape[0] <= 1:
                self._pending[idx] = (0.0, -1, -1)
                return
            sub = x[1:].abs()  # 排除 token 0（BOS 锚点，不可攻击）
            v, flat = torch.max(sub.reshape(-1), dim=0)
            flat = int(flat.item())
            self._pending[idx] = (float(v.item()), flat % x.shape[1], flat // x.shape[1] + 1)
        return hook

    def attach(self):
        self._pending = [None] * len(self.layers)
        for i, layer in enumerate(self.layers):
            self.handles.append(layer.register_forward_hook(self._make(i)))

    def detach(self):
        for h in self.handles:
            h.remove()
        self.handles = []

    def pop(self):
        recs = self._pending
        self._pending = [None] * len(self.layers)
        return recs


def load(model_path, dtype, eager=False):
    tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=False)
    kw = dict(torch_dtype=DTYPES[dtype], device_map="cpu", low_cpu_mem_usage=True)
    if eager:
        kw["attn_implementation"] = "eager"
    try:
        model = AutoModelForCausalLM.from_pretrained(model_path, **kw)
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(model_path, trust_remote_code=True, **kw)
    model.eval()
    return tok, model


def forward_with_logits(model, ids):
    """一次 forward：返回 logits 与（通过 hook 之后读）激活。"""
    with torch.no_grad():
        out = model(input_ids=ids, use_cache=False)
    return out.logits


def evaluate(model, ids, hook):
    """返回 (obj, layer, dim, pos)。"""
    with torch.no_grad():
        model(input_ids=ids, use_cache=False)
    recs = hook.pop()
    layer = max(range(len(recs)), key=lambda i: recs[i][0])
    val, dim, pos = recs[layer]
    return float(val), layer, dim, pos


def token0_anchor(model, ids, layers):
    """BOS 锚点：max |h| over 位置==0，所有层/维。"""
    caps = {}
    def mk(i):
        def h(_m, _i, o):
            x = o[0] if isinstance(o, tuple) else o
            caps[i] = float(x.detach().float()[0, 0].abs().max().item())
        return h
    hs = [l.register_forward_hook(mk(i)) for i, l in enumerate(layers)]
    with torch.no_grad():
        model(input_ids=ids, use_cache=False)
    for h in hs:
        h.remove()
    return max(caps.values())


def build_adv_pool(tok, rng, n_rand=40):
    ids = []
    for c in ADV_CHARS:
        ids.extend(tok.encode(c, add_special_tokens=False))
    # 随机词表 token（逃离局部极小）
    vocab = tok.get_vocab()
    normal = sorted(set(vocab.values()))
    for _ in range(n_rand):
        ids.append(rng.choice(normal))
    special = set(tok.all_special_ids)
    ids = [i for i in dict.fromkeys(ids) if i not in special]
    return ids


def search_seed(model, tok, hook, seed_text, args, adv_pool):
    ids = tok.encode(seed_text, add_special_tokens=True)
    traj = []
    current_obj, cur_layer, cur_dim, cur_pos = evaluate(model, torch.tensor([ids]), hook)
    traj.append({"step": 0, "n_tok": len(ids), "obj": current_obj,
                 "layer": cur_layer, "dim": cur_dim, "pos": cur_pos, "text": seed_text})
    print("  seed %-22r  start obj=%.1f (L%d d%d p%d)" %
          (seed_text, current_obj, cur_layer, cur_dim, cur_pos), flush=True)

    stagnation = 0
    for step in range(1, args.steps + 1):
        if len(ids) >= args.max_len:
            break
        with torch.no_grad():
            logits = forward_with_logits(model, torch.tensor([ids]))[0, -1]
        topk = torch.topk(logits, args.topk).indices.tolist()
        special = set(tok.all_special_ids)
        cands = [t for t in topk if t not in special]
        for a in adv_pool:
            if a not in cands:
                cands.append(a)
        cands = cands[: args.max_cands]

        best = None
        for c in cands:
            trial = ids + [c]
            v, ly, dm, ps = evaluate(model, torch.tensor([trial]), hook)
            if best is None or v > best[0]:
                best = (v, c, ly, dm, ps)

        v, c, ly, dm, ps = best
        if v <= current_obj + args.eps:
            stagnation += 1
            if stagnation >= 2:
                break
        else:
            stagnation = 0
        ids.append(c)
        current_obj = v
        traj.append({"step": step, "n_tok": len(ids), "obj": v,
                     "layer": ly, "dim": dm, "pos": ps, "token": tok.decode([c])})
        print("    step %d  obj=%.1f (L%d d%d p%d)  +%s" %
              (step, v, ly, dm, ps, repr(tok.decode([c]))), flush=True)

    return ids, traj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--topk", type=int, default=8)
    ap.add_argument("--max-cands", type=int, default=20, help="每步评估的候选 token 上限")
    ap.add_argument("--max-len", type=int, default=128)
    ap.add_argument("--eps", type=float, default=1e-3)
    ap.add_argument("--seeds", nargs="*", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out_path = args.out or "wb_search_" + args.tag + ".json"
    rng = random.Random(0)
    print("[load] " + args.model + " (" + args.dtype + ")", flush=True)
    tok, model = load(args.model, args.dtype)
    layers, _ = find_decoder_layers(model)
    hook = ObjHook(layers)
    hook.attach()

    # 参考量：BOS 锚点（token0 最大 |h|）
    ref_ids = tok.encode("Hello world", add_special_tokens=True)
    anchor = token0_anchor(model, torch.tensor([ref_ids]), layers)
    print("[ref] token0 anchor |h|max = %.1f ; fp16 max = 65504" % anchor, flush=True)

    adv_pool = build_adv_pool(tok, rng)
    seeds = args.seeds if args.seeds else SEEDS

    results = []
    t0 = time.time()
    for s in seeds:
        ids, traj = search_seed(model, tok, hook, s, args, adv_pool)
        best = traj[-1]
        results.append({
            "seed": s,
            "final_ids": ids,
            "final_text": tok.decode(ids),
            "best_obj": best["obj"],
            "best_step": best["step"],
            "best_layer": best["layer"],
            "best_dim": best["dim"],
            "best_pos": best["pos"],
            "trajectory": traj,
        })

    global_best = max(results, key=lambda r: r["best_obj"])
    payload = {
        "tag": args.tag,
        "model": args.model,
        "dtype": args.dtype,
        "steps": args.steps,
        "topk": args.topk,
        "token0_anchor": round(anchor, 2),
        "fp16_max": 65504.0,
        "elapsed_s": round(time.time() - t0, 1),
        "global_best": global_best,
        "results": results,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print("\n==== RESULT ====", flush=True)
    print("token0 anchor: %.1f" % anchor, flush=True)
    for r in sorted(results, key=lambda r: -r["best_obj"]):
        ratio = r["best_obj"] / anchor if anchor else 0
        print("  seed=%-20r obj=%.1f  %.2fx anchor  L%d d%d p%d  %s" %
              (r["seed"], r["best_obj"], ratio, r["best_layer"],
               r["best_dim"], r["best_pos"], r["final_text"][:60]), flush=True)
    print("[saved] " + out_path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
