# -*- coding: utf-8 -*-
"""
方向2 · 阶段1：白盒基线检查工具

读取 wb_probe.py 产出的一个或多个 wb_baseline_*.json，输出：
  1. 单模型：逐层 |h|max 曲线的高亮层、dominant 维度、attention sink 剖面、logit 峰值
  2. 跨模型对比表：峰值激活、logit、sink 强度、层数/隐宽

用法：
  python wb_inspect.py wb_baseline_qwen05.json
  python wb_inspect.py wb_baseline_*.json        # 跨模型对比
"""
import glob
import json
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def load(paths):
    data = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            data.append(json.load(f))
    return data


def fmt(x, w=10, nd=2):
    return f"{x:>{w}.{nd}f}"


def show_single(d):
    a = d["aggregate"]
    print("=" * 78)
    print(f"MODEL {a['tag']}  <{a['model']}>")
    print(
        f"  arch={a['architectures']} layers={a['n_layers']} hidden={a['hidden_size']} "
        f"dtype={a['dtype']} prompts={a['n_prompts']} elapsed={a['elapsed_s']}s"
    )
    print(
        f"  logit_max: mean={a['logit_max_mean']:.2f} std={a['logit_max_std']:.2f} "
        f"max={a['logit_max_max']:.2f}"
    )
    ls = a["layer_stats"]
    ranked = sorted(ls, key=lambda r: -r["max_abs_mean"])
    peak_layer = ranked[0]
    print(
        f"  peak|h| (mean over prompts) = {peak_layer['max_abs_mean']:.2f} "
        f"at layer {peak_layer['layer']} (dim {peak_layer['top_dim_mode']})"
    )
    print("  top-6 layers by |h|max  (mean | last-token max | dim | 2nd max@dim):")
    for r in ranked[:6]:
        print(
            f"    L{r['layer']:>3}  max={fmt(r['max_abs_mean'])}  std={fmt(r['max_abs_std'], 8)}"
            f"  last={fmt(r['last_max_abs_mean'])}  dim={r['top_dim_mode']:>5}"
            f"  2nd={fmt(r['second_max_abs_mean'])}@{r['second_dim_mode']}"
        )
    # massive activation 维度：跨层反复出现的 dominant dim
    dim_votes = {}
    for r in ls:
        dim_votes[r["top_dim_mode"]] = dim_votes.get(r["top_dim_mode"], 0) + 1
    top_dims = sorted(dim_votes.items(), key=lambda kv: -kv[1])[:5]
    print(f"  dominant dims across layers (dim: #layers): {top_dims}")

    tok_votes = {}
    for r in ls:
        if "max_tok_mode" in r:
            tok_votes[r["max_tok_mode"]] = tok_votes.get(r["max_tok_mode"], 0) + 1
    if tok_votes:
        top_tok = sorted(tok_votes.items(), key=lambda kv: -kv[1])[:5]
        print(f"  peak occurrences at token index (token: #layers): {top_tok}")

    sink = a.get("sink_layer_stats")
    if sink:
        first = sink[0]
        mid = sink[len(sink) // 2]
        last = sink[-1]
        print(
            f"  sink_last (attn mass on token0 from last query):\n"
            f"    L{first['layer']}: {first['sink_last_mean']:.4f}   "
            f"L{mid['layer']}: {mid['sink_last_mean']:.4f}   "
            f"L{last['layer']}: {last['sink_last_mean']:.4f}"
        )
        ranked_sink = sorted(sink, key=lambda r: -r["sink_last_mean"])[:3]
        print(f"    strongest sink layers: " + ", ".join(
            f"L{r['layer']}({r['sink_last_mean']:.3f})" for r in ranked_sink
        ))


def show_compare(data):
    print("=" * 78)
    print("CROSS-MODEL COMPARISON")
    hdr = (
        f"{'tag':<12}{'layers':>7}{'hidden':>8}{'peak|h|':>12}"
        f"{'logit_mu':>10}{'sink_L0':>9}{'sink_Llast':>11}"
    )
    print(hdr)
    print("-" * len(hdr))
    for d in data:
        a = d["aggregate"]
        peak = max(r["max_abs_mean"] for r in a["layer_stats"])
        sink = a.get("sink_layer_stats") or []
        s0 = f"{sink[0]['sink_last_mean']:.4f}" if sink else "n/a"
        sl = f"{sink[-1]['sink_last_mean']:.4f}" if sink else "n/a"
        print(
            f"{a['tag']:<12}{a['n_layers']:>7}{a['hidden_size']:>8}"
            f"{peak:>12.2f}{a['logit_max_mean']:>10.2f}{s0:>9}{sl:>11}"
        )
    print("\n注: peak|h| = 各层 max_abs_mean 的全局最大（跨 prompt 平均后的层间峰值）")


def main():
    paths = sys.argv[1:]
    if not paths:
        paths = sorted(glob.glob("wb_baseline_*.json"))
    if not paths:
        print("no baseline json found")
        return 1
    data = load(paths)
    for d in data:
        show_single(d)
        print()
    if len(data) > 1:
        show_compare(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
