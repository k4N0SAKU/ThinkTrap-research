# -*- coding: utf-8 -*-
"""
显存占用随时间变化的折线图
读取 vram_occupancy_trace.json (连续采样, 全局时间轴 t_wall):
  - 主折线: llama-server Working Set (MB) vs 时间 (s)
  - 阶段底纹: 按各模型卸载时刻 unload_t_wall 切分 加载/驻留/回落
  - 辅助: system available 内存 (右轴, 反向) 展示共享内存联动
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

DATA_FILE = Path(__file__).parent / "vram_occupancy_trace.json"
PNG_FILE = Path(__file__).parent / "vram_occupancy_line.png"

MODELS = ["phi3:3.8b", "gemma3:4b", "llama3:8b"]
COLORS = {"phi3:3.8b": "#1f77b4", "gemma3:4b": "#ff7f0e", "llama3:8b": "#2ca02c"}
PEAK_MB = {"phi3:3.8b": 6037, "gemma3:4b": 6479, "llama3:8b": 9367}


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    samples = sorted(data["samples"], key=lambda s: s["t_wall"])
    events = data["events"]
    if not samples:
        print("no samples")
        return

    ts = [s["t_wall"] for s in samples]
    rss = [s["rss_sum_mb"] for s in samples]
    avail = [s["avail_mb"] for s in samples]

    fig, ax = plt.subplots(figsize=(14, 6.5))
    ax.plot(ts, rss, color="#1f77b4", lw=2.0, label="llama-server Working Set (MB)",
            marker="o", markersize=2)
    ax.fill_between(ts, rss, alpha=0.15, color="#1f77b4")

    # 阶段底纹: 每模型 [加载起点 ~ unload_t_wall] 用模型色, 之后回落窗用浅色
    xmin, xmax = min(ts), max(ts)
    prev_unload = xmin
    for ev in events:
        m = ev["model"]
        u = ev["unload_t_wall"]
        # 加载+驻留段 (模型起点 ~ 卸载时刻)
        ax.axvspan(prev_unload, u, color=COLORS[m], alpha=0.08)
        ax.text((prev_unload + u) / 2, max(rss) * 0.97, m, ha="center", fontsize=10,
                color=COLORS[m], fontweight="bold")
        # 卸载时刻竖线
        ax.axvline(u, color="red", ls="--", lw=1.2, alpha=0.7)
        ax.text(u + 0.3, max(rss) * 0.88, "keep_alive=0", fontsize=7, color="red",
                rotation=90, va="top")
        prev_unload = u
    ax.axvspan(prev_unload, xmax, alpha=0.04, color="gray")

    # 峰值标注
    for m in MODELS:
        peak = PEAK_MB[m]
        ax.axhline(peak, color=COLORS[m], ls=":", lw=1, alpha=0.5)
    ax.set_ylim(0, max(rss) * 1.08)
    ax.set_ylabel("llama-server Working Set (MB)")
    ax.set_xlabel("time since sampling start (s)")
    ax.set_title("VRAM occupancy vs time: load -> plateau -> keep_alive=0 -> reclaim "
                 "(Intel Arc iGPU, shared mem)")
    ax.grid(alpha=0.3)

    # 系统可用内存 (右轴)
    ax2 = ax.twinx()
    ax2.plot(ts, avail, color="#888888", lw=1.0, ls="--", alpha=0.8,
             label="system available (MB)")
    ax2.set_ylabel("system available (MB)", color="#555555")
    ax2.tick_params(axis="y", labelcolor="#555555")

    handles = [Patch(color=COLORS[m], label=m) for m in MODELS]
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2 + handles, l1 + l2 + [m for m in MODELS],
              loc="upper right", fontsize=8)
    plt.tight_layout()
    plt.savefig(PNG_FILE, dpi=120)
    print(f"saved -> {PNG_FILE}")


if __name__ == "__main__":
    main()
