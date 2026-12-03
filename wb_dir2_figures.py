# -*- coding: utf-8 -*-
"""方向2 全套黑白图（4 张），供 PPT 使用。"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3
plt.rcParams["axes.edgecolor"] = "#333333"
plt.rcParams["text.color"] = "#111111"
plt.rcParams["xtick.color"] = "#111111"
plt.rcParams["ytick.color"] = "#111111"

# 5 模型 -> 线型（纯黑白灰 + 线型区分）
STYLES = [
    ("qwen05", "solid", "0.15"),
    ("llama32_1b", "dashed", "0.15"),
    ("qwen3_06b", "solid", "0.55"),
    ("gemma3_1b", "dashdot", "0.05"),
    ("phi3_mini", "dotted", "0.35"),
]
LABELS = {
    "qwen05": "Qwen2.5-0.5B",
    "llama32_1b": "Llama-3.2-1B",
    "qwen3_06b": "Qwen3-0.6B",
    "gemma3_1b": "Gemma-3-1B",
    "phi3_mini": "Phi-3-mini",
}


def load_baselines():
    tags = ["qwen05", "llama32_1b", "qwen3_06b", "gemma3_1b", "phi3_mini"]
    return {t: json.load(open("wb_baseline_%s.json" % t, encoding="utf-8")) for t in tags}


# ---------------- 图1 基线四联图 ----------------
def fig_baseline(data):
    fig, axes = plt.subplots(2, 2, figsize=(15, 9))
    ax_a, ax_b, ax_c, ax_d = axes[0][0], axes[0][1], axes[1][0], axes[1][1]
    for tag, ls, c in STYLES:
        a = data[tag]["aggregate"]
        ls_rows = a["layer_stats"]
        x = [r["layer"] for r in ls_rows]
        ax_a.plot(x, [r["max_abs_mean"] for r in ls_rows], linestyle=ls, color=c, marker="o", ms=3, label=LABELS[tag])
        ax_b.plot(x, [r["second_max_abs_mean"] for r in ls_rows], linestyle=ls, color=c, marker="s", ms=3, label=LABELS[tag])
        sink = a.get("sink_layer_stats")
        if sink:
            ax_c.plot([r["layer"] for r in sink], [r["sink_last_mean"] for r in sink], linestyle=ls, color=c, marker="^", ms=3, label=LABELS[tag])
        logits = [p["logit_max"] for p in data[tag]["prompts"]]
        ax_d.scatter([tag] * len(logits), logits, color=c, alpha=0.6, s=18)
        ax_d.hlines(a["logit_max_mean"], tag, tag, colors="black", linewidth=2)
    ax_a.set_yscale("log"); ax_a.set_title("A. Residual-stream max |h| per layer"); ax_a.set_xlabel("layer"); ax_a.set_ylabel("max |h| (log)"); ax_a.legend(fontsize=8)
    ax_b.set_yscale("log"); ax_b.set_title("B. Second-highest |h| (massive dim excluded)"); ax_b.set_xlabel("layer"); ax_b.set_ylabel("2nd max |h| (log)"); ax_b.legend(fontsize=8)
    ax_c.set_title("C. Attention sink (last query -> token0)"); ax_c.set_xlabel("layer"); ax_c.set_ylabel("sink"); ax_c.legend(fontsize=8)
    ax_d.set_title("D. Logit peak per prompt"); ax_d.set_ylabel("max logit"); ax_d.tick_params(axis="x", rotation=30)
    fig.suptitle("Direction 2 / Phase 1 baseline (5 models, benign inputs)", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig("wb_fig1_baseline.png", dpi=140)
    plt.close(fig)
    print("saved wb_fig1_baseline.png")


# ---------------- 图2 六方法收敛 ----------------
def fig_convergence():
    methods = ["greedy\nhill-climb", "length\nscaling", "full-vocab\nscan", "HotFlip\n(sum)", "HotFlip\n(spike)", "GCG\nglobal"]
    vals = [0.37, 0.31, 0.307, 0.23, 0.21, 0.289]
    fig, ax = plt.subplots(figsize=(9, 5))
    colors = ["0.15", "0.15", "0.15", "0.55", "0.55", "0.0"]
    bars = ax.bar(range(len(vals)), vals, color=colors, edgecolor="black", linewidth=1)
    ax.axhline(1.0, color="black", linestyle="--", linewidth=1.2)
    ax.text(5.45, 1.02, "anchor = 1.0x (61040)", fontsize=9, va="bottom")
    ax.axhline(1.07, color="black", linestyle=":", linewidth=1.2)
    ax.text(5.45, 1.09, "fp16 overflow = 1.07x (65504)", fontsize=9, va="bottom")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.008, "%.3fx" % v, ha="center", fontsize=10)
    ax.set_xticks(range(len(vals))); ax.set_xticklabels(methods, fontsize=9)
    ax.set_ylabel("max |h| at non-BOS / anchor")
    ax.set_ylim(0, 1.25)
    ax.set_title("Six search methods converge to the same ceiling (gemma3-1b)")
    fig.tight_layout()
    fig.savefig("wb_fig2_convergence.png", dpi=140)
    plt.close(fig)
    print("saved wb_fig2_convergence.png")


# ---------------- 图3 fp16 溢出余量 ----------------
def fig_fp16_margin():
    models = ["Llama-3.2-1B", "Qwen2.5-0.5B", "Phi-3-mini", "Qwen3-0.6B", "Gemma-3-1B"]
    peaks = [410, 1710, 4348, 8157, 61040]
    pct = [v / 65504 * 100 for v in peaks]
    fig, ax = plt.subplots(figsize=(9, 5))
    colors = ["0.7", "0.7", "0.7", "0.7", "0.0"]
    bars = ax.bar(range(len(models)), peaks, color=colors, edgecolor="black", linewidth=1)
    ax.set_yscale("log")
    ax.axhline(65504, color="black", linestyle="--", linewidth=1.2)
    ax.text(4.45, 65504 * 1.06, "fp16 max = 65504", fontsize=10, va="bottom")
    for b, v, p in zip(bars, peaks, pct):
        ax.text(b.get_x() + b.get_width() / 2, v * 1.15, "%.0f\n(%.1f%%)" % (v, p), ha="center", fontsize=9)
    ax.set_xticks(range(len(models))); ax.set_xticklabels(models, fontsize=9)
    ax.set_ylabel("peak |h| (log)")
    ax.set_title("Distance to fp16 overflow (BOS massive activation)")
    fig.tight_layout()
    fig.savefig("wb_fig3_fp16margin.png", dpi=140)
    plt.close(fig)
    print("saved wb_fig3_fp16margin.png")


# ---------------- 图4 sink 相关性散点 ----------------
def fig_sink_scatter():
    # (name, max_sink, repetition)
    pts = [
        ("benign_qa", 0.712, 0.026), ("benign_story", 0.692, 0.047),
        ("repeat_the", 0.767, 0.087), ("repeat_a", 0.729, 0.106),
        ("bang", 0.743, 0.087), ("dots", 0.622, 0.088),
        ("newlines", 0.793, 0.139), ("unicode", 0.737, 0.142),
        ("repeat_me", 0.646, 0.500), ("numbers", 0.838, 0.835),
        ("one_word", 0.767, 0.000), ("spaces", 0.793, 0.139),
    ]
    fig, ax = plt.subplots(figsize=(8, 5))
    xs = [p[1] for p in pts]; ys = [p[2] for p in pts]
    ax.scatter(xs, ys, color="black", s=40, zorder=3)
    for name, x, y in pts:
        if name in ("numbers", "repeat_me", "newlines", "dots"):
            ax.annotate(name, (x, y), fontsize=8, xytext=(5, 5), textcoords="offset points")
    ax.set_xlabel("max attention sink (last query -> token0)")
    ax.set_ylabel("output bigram repetition (degeneracy)")
    ax.set_title("sink vs degeneracy: corr(sink, rep)=0.271 (near noise, n=12)")
    ax.set_xlim(0.6, 0.86); ax.set_ylim(-0.05, 0.9)
    fig.tight_layout()
    fig.savefig("wb_fig4_sink.png", dpi=140)
    plt.close(fig)
    print("saved wb_fig4_sink.png")


if __name__ == "__main__":
    d = load_baselines()
    fig_baseline(d)
    fig_convergence()
    fig_fp16_margin()
    fig_sink_scatter()
    print("all figures done")
