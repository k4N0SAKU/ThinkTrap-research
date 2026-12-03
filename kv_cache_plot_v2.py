# -*- coding: utf-8 -*-
"""
KV Cache 追踪可视化 v2
读取 kv_cache_trace_v2.json (serve 日志事件 + 请求记录), 生成:
  图1: GPU 显存可用量曲线 (vram 事件阶梯) + KV cache 分配标注 + 15.8GB 上限
  图2: KV cache 大小时间线 (每模型)
  图3: 请求 TTFT / 总耗时 (按模型着色)
  图4: 请求成功/失败时间线
"""

import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

DATA_FILE = "kv_cache_trace_v2.json"
PNG_FILE = "kv_cache_trace_v2.png"
VRAM_LIMIT = 15.8

MODEL_COLOR = {"phi3:3.8b": "#1f77b4", "gemma3:4b": "#ff7f0e", "llama3:8b": "#2ca02c"}
PHASE_COLOR = {"S0": "#2ca02c", "S1": "#1f77b4", "S2": "#d62728", "S3": "#9467bd"}


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    samples = data["samples"]
    reqs = data["requests"]
    if not samples:
        print("no samples")
        return

    # 时间归一化: 以 serve 日志最早事件为 0
    t0 = min(s["ts"] for s in samples)
    req_t0 = min((r["ts"] for r in reqs), default=t0)

    # 阶段边界 (基于请求 phase)
    bounds = {}
    for r in reqs:
        if r["phase"] in PHASE_COLOR:
            bounds.setdefault(r["phase"], []).append(r["ts"] - t0)
    phase_bounds = []
    for ph, ts_list in bounds.items():
        phase_bounds.append((ph, min(ts_list), max(ts_list)))
    phase_bounds.sort(key=lambda x: x[1])

    # 事件分类
    vram = [(s["ts"] - t0, s["available_gb"]) for s in samples if s["type"] == "vram"]
    kv = [(s["ts"] - t0, s["mib"], s["cells"]) for s in samples if s["type"] == "kv"]
    weights = [(s["ts"] - t0, s["mib"]) for s in samples if s["type"] == "weights"]

    fig, axes = plt.subplots(4, 1, figsize=(14, 16), sharex=True)
    fig.suptitle("Ollama KV Cache / GPU VRAM Trace (Intel Arc 15.8 GiB, Vulkan)",
                 fontsize=14)

    # ---- 图1: 显存可用量 + 已占用 ----
    ax = axes[0]
    if vram:
        vram_sorted = sorted(vram)
        ts_v = [v[0] for v in vram_sorted]
        avail = [v[1] for v in vram_sorted]
        ax.step(ts_v, avail, where="post", color="tab:blue", lw=2, label="available (VRAM)")
        used = [VRAM_LIMIT - a for a in avail]
        ax.step(ts_v, used, where="post", color="tab:red", lw=2, label="used (15.8 - available)")
    ax.axhline(VRAM_LIMIT, color="red", ls="--", lw=1.2)
    ax.text(ax.get_xlim()[1] * 0.02, VRAM_LIMIT + 0.3, "VRAM total 15.8 GiB", fontsize=8, color="red")
    # KV cache 标注
    kv_sorted = sorted(kv)
    for ts, mib, cells in kv_sorted:
        ax.annotate(f"KV {mib/1024:.1f}G", xy=(ts, VRAM_LIMIT * 0.15),
                    xytext=(ts, VRAM_LIMIT * 0.30), rotation=90, fontsize=6, color="#555555")
    ax.set_ylabel("GiB")
    ax.set_title("Fig.1 GPU VRAM available / used (from serve log) + KV cache alloc")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)
        ax.text((a + b) / 2, ax.get_ylim()[1] * 0.97, ph, ha="center", fontsize=10,
                color=PHASE_COLOR[ph], fontweight="bold")

    # ---- 图2: KV cache 大小 ----
    ax = axes[1]
    for ts, mib, cells in kv_sorted:
        ax.bar(ts, mib / 1024, width=3, color="#9467bd", alpha=0.8)
        ax.text(ts, mib / 1024 + 0.2, f"{int(cells/1024)}k", fontsize=6, ha="center")
    ax.set_ylabel("KV cache (GiB)")
    ax.set_title("Fig.2 KV cache allocation per model reload (cells=num_ctx)")
    ax.grid(alpha=0.3)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)

    # ---- 图3: 请求 TTFT / 耗时 ----
    ax = axes[2]
    for r in reqs:
        c = MODEL_COLOR.get(r["model"], "#888888")
        t = r["ts"] - t0
        if r["ok"] and r.get("ttft_s") is not None:
            ax.scatter(t, r["ttft_s"], color=c, s=40, alpha=0.9, marker="o", edgecolor="black", lw=0.5)
        if not r["ok"]:
            ax.scatter(t, 60, color="red", s=70, marker="v", zorder=5)
    ax.set_ylabel("TTFT (s)")
    ax.set_title("Fig.3 Request TTFT by model (baseline ~0.33s vs attack 18-35s)")
    ax.grid(alpha=0.3)
    handles = [Patch(color=MODEL_COLOR[m], label=m) for m in MODEL_COLOR]
    handles.append(Patch(color="red", label="fail/timeout"))
    ax.legend(handles=handles, loc="upper left", fontsize=8)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)

    # ---- 图4: 结果时间线 ----
    ax = axes[3]
    ok_t = [r["ts"] - t0 for r in reqs if r["ok"]]
    fail_t = [r["ts"] - t0 for r in reqs if not r["ok"]]
    ax.scatter(ok_t, [1.0] * len(ok_t), color="green", s=16, label=f"ok ({len(ok_t)})")
    ax.scatter(fail_t, [0.0] * len(fail_t), color="red", s=28, marker="x", label=f"fail ({len(fail_t)})")
    ax.set_ylim(-0.3, 1.5)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["fail", "ok"])
    ax.set_title("Fig.4 Request result timeline")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)
        ax.text((a + b) / 2, 1.35, ph, ha="center", fontsize=9, color=PHASE_COLOR[ph])

    axes[3].set_xlabel("time (s since serve start)")
    plt.tight_layout()
    plt.savefig(PNG_FILE, dpi=120)
    print(f"saved -> {PNG_FILE}")


if __name__ == "__main__":
    main()
