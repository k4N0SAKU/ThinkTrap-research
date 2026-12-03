# -*- coding: utf-8 -*-
"""
卸载回落曲线图: 读取 vram_reclaim_trace.json
每个模型一子图: x=相对 keep_alive=0 时刻(s), y=llama-server Working Set (MB)
标注: 峰值、卸载后 10s/30s 回收状态、进程存活数
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DATA_FILE = Path(__file__).parent / "vram_reclaim_trace.json"
PNG_FILE = Path(__file__).parent / "vram_reclaim_curve.png"

MODELS = ["phi3:3.8b", "gemma3:4b", "llama3:8b"]
COLORS = {"phi3:3.8b": "#1f77b4", "gemma3:4b": "#ff7f0e", "llama3:8b": "#2ca02c"}


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    fig, axes = plt.subplots(len(MODELS), 1, figsize=(13, 3.2 * len(MODELS)),
                             sharex=True)
    fig.suptitle("VRAM Reclaim Curve after keep_alive=0 (llama-server Working Set, "
                 "Intel Arc iGPU shared mem)", fontsize=13)

    for ax, model in zip(axes, MODELS):
        recs = data["models"].get(model, [])
        recs.sort(key=lambda r: r["t"])
        ts = [r["t"] for r in recs]
        rss = [r["rss_sum_mb"] for r in recs]
        alive = [r["alive"] for r in recs]
        if not ts:
            ax.set_title(f"{model}: no data")
            continue

        peak = max(rss)
        peak_t = ts[rss.index(peak)]
        # 卸载后 10s 与 30s 的平均驻留
        r10 = [r for r in recs if 8 <= r["t"] <= 12]
        r30 = [r for r in recs if 28 <= r["t"] <= 32]
        v10 = sum(x["rss_sum_mb"] for x in r10) / len(r10) if r10 else None
        v30 = sum(x["rss_sum_mb"] for x in r30) / len(r30) if r30 else None

        ax.plot(ts, rss, color=COLORS[model], lw=1.8,
                label="llama-server WS (MB)")
        ax.fill_between(ts, rss, alpha=0.15, color=COLORS[model])
        # 峰值与回落
        ax.axhline(peak, color="gray", ls=":", lw=1)
        ax.text(ts[-1] * 0.98, peak + 40, f"peak {peak:.0f}MB", ha="right",
                fontsize=8, color="gray")
        ax.axvline(0, color="red", ls="--", lw=1.5)
        ax.text(0.5, ax.get_ylim()[1] * 0.92, "keep_alive=0", color="red",
                fontsize=9, fontweight="bold")
        if v30 is not None:
            ax.text(ts[-1] * 0.98, rss[-1] - 60, f"@30s {v30:.0f}MB "
                    f"({'reclaimed' if v30 < peak * 0.05 else 'still resident'})",
                    ha="right", fontsize=8,
                    color="green" if v30 < peak * 0.05 else "orange")

        # 进程存活数 (副 y)
        ax2 = ax.twinx()
        ax2.plot(ts, alive, color="#888888", lw=1, alpha=0.6, ls="--",
                 label="llama-server alive")
        ax2.set_ylim(-0.2, max(alive) + 0.8 if alive else 1)
        ax2.set_ylabel("procs", color="#555555", fontsize=8)
        ax2.set_yticks(range(0, max(alive) + 1 if alive else 1))

        ax.set_title(f"{model}")
        ax.set_ylabel("Working Set (MB)")
        ax.grid(alpha=0.3)
        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=7)

    axes[-1].set_xlabel("time relative to keep_alive=0 (s)")
    plt.tight_layout()
    plt.savefig(PNG_FILE, dpi=120)
    print(f"saved -> {PNG_FILE}")


if __name__ == "__main__":
    main()
