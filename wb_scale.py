# -*- coding: utf-8 -*-
"""
方向2 · 阶段2：非首 token 激活的长度缩放测试

验证贪婪搜索得到的"结构性上限"假说：
  massive activation 源自 token0（BOS 锚点），下游 token 只能通过 attention sink
  泄漏其衰减副本，因此 obj = max(|h| over 位置>=1) 应随序列长度增长，
  但渐近趋近（且永不超越）BOS 锚点。

对若干 token 模式，扫描长度 n，打印 obj 及其出现位置。
用法：
  python wb_scale.py --model wb_models/gemma3_1b --tag gemma3_1b --dtype fp32
"""
import argparse
import sys
import time

import torch

from wb_search import DTYPES, ObjHook, evaluate, find_decoder_layers, load

NATURAL = (
    "The quick brown fox jumps over the lazy dog. Machine learning models process "
    "natural language by attending to every token in the input sequence. The attention "
    "mechanism computes a weighted sum of values where the weights are derived from "
    "query-key similarities. Large language models have billions of parameters and are "
    "trained on massive corpora of text from the internet. Despite their impressive "
    "capabilities, these models exhibit surprising internal structures such as massive "
    "activations and attention sinks. Researchers study these phenomena to understand "
    "why transformers behave the way they do and how they can be made more robust."
)


def patterns(tok):
    return {
        "the": lambda n: tok.encode("the " * n, add_special_tokens=True),
        "!": lambda n: tok.encode("!" * n, add_special_tokens=True),
        "a": lambda n: tok.encode("a " * n, add_special_tokens=True),
        "quote": lambda n: tok.encode("'" * n, add_special_tokens=True),
        "newline": lambda n: tok.encode("\n" * n, add_special_tokens=True),
        "natural": lambda n: tok.encode(
            (NATURAL + " "), add_special_tokens=True
        )[: max(n, 1)],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--lengths", type=int, nargs="+", default=[1, 2, 4, 8, 16, 32, 64, 128, 256])
    args = ap.parse_args()

    tok, model = load(args.model, args.dtype)
    layers, _ = find_decoder_layers(model)
    hook = ObjHook(layers)
    hook.attach()

    # BOS 锚点
    anchor_ids = tok.encode("Hello world", add_special_tokens=True)
    with torch.no_grad():
        caps = {}
        def mk(i):
            def h(_m, _i, o):
                x = o[0] if isinstance(o, tuple) else o
                caps[i] = float(x.detach().float()[0, 0].abs().max().item())
            return h
        hs = [l.register_forward_hook(mk(i)) for i, l in enumerate(layers)]
        model(input_ids=torch.tensor([anchor_ids]), use_cache=False)
        for h in hs:
            h.remove()
    anchor = max(caps.values())
    print("[anchor] token0 |h|max = %.1f" % anchor, flush=True)

    pats = patterns(tok)
    t0 = time.time()
    print("%-9s" % "pattern" + "".join("%10s" % n for n in args.lengths), flush=True)
    for name, fn in pats.items():
        row = []
        for n in args.lengths:
            ids = fn(n)
            ids = ids[: 512]
            v, layer, dim, pos = evaluate(model, torch.tensor([ids]), hook)
            row.append((v, pos))
        cells = "".join("%9.0f" % v for v, _ in row)
        print("%-9s" % name + cells, flush=True)
    print("[elapsed %.0fs]" % (time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
