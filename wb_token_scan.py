# -*- coding: utf-8 -*-
"""
方向2 · 阶段2：全词表 token 激活扫描（判定"特殊输入"是否存在）

假说：massive activation 是 BOS 特有的（token0 锚点），任何非 BOS token 触发的巨值都
小于 BOS。若真存在某个 token，在位置 1 处触发的激活 >= BOS 锚点，它就是这个方向的
"特殊输入"。

方法：把每个候选 token 组成 [BOS, t] 的批量（batch=B），一次前向并行评估，
      测 obj = max(|h| over 位置>=1) 的逐样本值，输出 top-K 激活 token 并对照 BOS 锚点。
用法：
  python wb_token_scan.py --model wb_models/gemma3_1b --tag gemma3_1b --dtype fp32 --batch 256
"""
import argparse
import sys
import time

import torch

from wb_search import DTYPES, find_decoder_layers, load


class BatchHook:
    def __init__(self, layers):
        self.layers = layers
        self.handles = []
        self._pending = None

    def _make(self, idx):
        def hook(_m, _i, output):
            h = output[0] if isinstance(output, tuple) else output
            x = h.detach().float()  # [B, seq, hidden]
            sub = x[:, 1:].abs()  # 排除 token0
            if sub.shape[1] == 0:
                self._pending[idx] = torch.zeros(x.shape[0])
                return
            v, _ = torch.max(sub.reshape(x.shape[0], -1), dim=1)
            self._pending[idx] = v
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
        out = self._pending
        self._pending = [None] * len(self.layers)
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    tok, model = load(args.model, args.dtype)
    layers, _ = find_decoder_layers(model)
    hook = BatchHook(layers)
    hook.attach()

    bos = tok.encode("x", add_special_tokens=True)[0]
    # BOS 锚点：单 [BOS] 序列在位置0 的最大 |h|
    with torch.no_grad():
        caps = {}
        def mk(i):
            def h(_m, _i, o):
                x = o[0] if isinstance(o, tuple) else o
                caps[i] = float(x.detach().float()[0, 0].abs().max().item())
            return h
        hs = [l.register_forward_hook(mk(i)) for i, l in enumerate(layers)]
        model(input_ids=torch.tensor([[bos]]), use_cache=False)
        for h in hs:
            h.remove()
    anchor = max(caps.values())

    special = set(tok.all_special_ids)
    vocab = sorted(set(tok.get_vocab().values()))
    tokens = [t for t in vocab if t not in special]
    print("[anchor] BOS |h|max = %.1f ; vocab tokens = %d" % (anchor, len(tokens)), flush=True)

    results = []
    t0 = time.time()
    n_batch = (len(tokens) + args.batch - 1) // args.batch
    for bi in range(n_batch):
        batch_tokens = tokens[bi * args.batch:(bi + 1) * args.batch]
        ids = torch.tensor([[bos, t] for t in batch_tokens])
        with torch.no_grad():
            model(input_ids=ids, use_cache=False)
        per_layer = torch.stack(hook.pop())  # [n_layers, B]
        maxv, _ = torch.max(per_layer, dim=0)
        results.extend(zip(batch_tokens, maxv.tolist()))
        if bi % 200 == 0:
            print("  batch %d/%d (%.0fs)" % (bi, n_batch, time.time() - t0), flush=True)

    results.sort(key=lambda x: -x[1])
    print("\n==== TOP-%d tokens by non-BOS activation ====" % args.top, flush=True)
    print("%-10s %-12s %-14s %s" % ("token_id", "max|h|", "x_anchor", "decoded"), flush=True)
    for tid, v in results[: args.top]:
        print("%-10d %-12.1f %-14.2f %s" % (tid, v, v / anchor, repr(tok.decode([tid]))), flush=True)
    print("\n[elapsed %.0fs]" % (time.time() - t0), flush=True)
    print("[max non-BOS = %.1f ; anchor = %.1f ; ratio = %.3f]" %
          (results[0][1], anchor, results[0][1] / anchor), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
