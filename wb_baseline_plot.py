# -*- coding: utf-8 -*-
"""
方向2 · 阶段1：白盒基线可视化

读取 wb_baseline_*.json，输出四联图 wb_baseline_profile.png：
  A. 逐层 |h|max（log y）—— 展示 massive activation 的出现层与饱和平台
  B. 逐层次高激活 |h|2nd（log y）—— 排除恒定 massive 维后、对输入更敏感的指标
  C. 逐层 attention sink（末位 query 落在首 token 的注意力占比）
  D. logit 峰值分布（每 prompt 散点 + 均值线）

用法：python wb_baseline_plot.py [wb_baseline_xxx.json ...]
"""
import glob
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3


def load(paths):
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        out.append((p, d))
    return out


def onset_layer(layer_stats):
    """定位 massive activation 跃升层：首个 max_abs_mean 相比 5 层中位数放大 >=10 的层。"""
    vals = [r["max_abs_mean"] for r in layer_stats]
    for i in range(1, len(vals)):
        base = min(vals[max(0, i - 3):i]) or 1e-9
        if vals[i] / base >= 10:
            return i
    return None


def main():
    paths = sys.argv[1:] or sorted(glob.glob("wb_baseline_*.json"))
    if not paths:
        print("no baseline json")
        return 1
    data = load(paths)

    fig, axes = plt.subplots(2, 2, figsize=(15, 9))
    ax_a, ax_b, ax_c, ax_d = axes[0][0], axes[0][1], axes[1][0], axes[1][1]

    for path, d in data:
        a = d["aggregate"]
        ls = a["layer_stats"]
        tag = a["tag"]
        x = [r["layer"] for r in ls]

        ax_a.plot(x, [r["max_abs_mean"] for r in ls], marker="o", ms=3,
                  label=f"{tag} ({a['dtype']})")
        ax_b.plot(x, [r["second_max_abs_mean"] for r in ls], marker="s", ms=3, label=tag)

        sink = a.get("sink_layer_stats")
        if sink:
            sx = [r["layer"] for r in sink]
            ax_c.plot(sx, [r["sink_last_mean"] for r in sink], marker="^", ms=3, label=tag)

        logits = [p["logit_max"] for p in d["prompts"]]
        ax_d.scatter([tag] * len(logits), logits, alpha=0.5, s=18)
        ax_d.hlines(a["logit_max_mean"], tag, tag, colors="k", linewidth=2)

        ol = onset_layer(ls)
        if ol is not None:
            ax_a.axvline(ol, ls=":", lw=1, alpha=0.6)
            ax_a.annotate(f"onset L{ol}", (ol, max(r['max_abs_mean'] for r in ls)),
                          fontsize=8, color="dimgray", rotation=90, va="top")

    ax_a.set_yscale("log")
    ax_a.set_title("A. Residual stream max |h| per layer (massive activation)")
    ax_a.set_xlabel("layer")
    ax_a.set_ylabel("max |h|  (log)")
    ax_a.legend(fontsize=8)

    ax_b.set_yscale("log")
    ax_b.set_title("B. Second-highest |h| per layer (massive dim excluded)")
    ax_b.set_xlabel("layer")
    ax_b.set_ylabel("2nd max |h|  (log)")
    ax_b.legend(fontsize=8)

    ax_c.set_title("C. Attention sink: mass on token 0 from last query")
    ax_c.set_xlabel("layer")
    ax_c.set_ylabel("sink_last (mean over heads)")
    ax_c.legend(fontsize=8)

    ax_d.set_title("D. Logit peak per benign prompt")
    ax_d.set_ylabel("max logit")
    ax_d.tick_params(axis="x", rotation=20)

    fig.suptitle("Direction 2 / Phase 1: benign activation baseline (CPU, forward-hook)", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = "wb_baseline_profile.png"
    fig.savefig(out, dpi=140)
    print("saved ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
