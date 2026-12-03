# -*- coding: utf-8 -*-
"""
KV Cache 追踪可视化 v3 (OLLAMA_MAX_LOADED_MODELS=1)
读取 kv_cache_trace_v3.json, 生成:
  图1: 每次模型加载的 GPU 常驻量 (weights + KV) 阶梯 + 15.8GB 上限 + OOM 标注
  图2: KV cache 大小时间线 (每模型, cells=num_ctx)
  图3: 请求 TTFT / 失败 (HTTP 500 OOM 用红色三角标注)
  图4: 请求成功/失败时间线
v3 特点: 无多模型 updated VRAM 曲线 (MAX_LOADED_MODELS=1 只输出恒定设备级值),
因此图1改为按加载事件叠加 weights+KV, 直观呈现"软饱和 12GiB KV"与"65536 硬OOM"。
"""

import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

DATA_FILE = "kv_cache_trace_v3.json"
PNG_FILE = "kv_cache_trace_v3.png"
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

    t0 = min(s["ts"] for s in samples)
    req_t0 = min((r["ts"] for r in reqs), default=t0)

    # 阶段边界
    bounds = {}
    for r in reqs:
        if r["phase"] in PHASE_COLOR:
            bounds.setdefault(r["phase"], []).append(r["ts"] - t0)
    phase_bounds = []
    for ph, ts_list in bounds.items():
        phase_bounds.append((ph, min(ts_list), max(ts_list)))
    phase_bounds.sort(key=lambda x: x[1])

    # 事件分类
    kv = [(s["ts"] - t0, s["mib"], s["cells"]) for s in samples if s["type"] == "kv"]
    weights = [(s["ts"] - t0, s["mib"]) for s in samples if s["type"] == "weights"]

    # 按加载事件配对 weights + kv, 估算 GPU 常驻量 (同一时间戳权重 + 其后的 kv)
    kv_sorted = sorted(kv)
    w_sorted = sorted(weights)
    # 通过权重大小推断模型 (各模型 GPU 权重 MiB 差异明显)
    def infer_model(wmib):
        best, bd = None, 1e9
        for m in MODEL_COLOR:
            pass
        for ts, mib in w_sorted:
            pass
        # 已知典型值: phi3~1961/2021, gemma3~2367, llama3~4156
        for cand, size in (("phi3:3.8b", 2000), ("gemma3:4b", 2367), ("llama3:8b", 4156)):
            if abs(wmib - size) < bd:
                best, bd = cand, abs(wmib - size)
        return best or "phi3:3.8b"

    resident = []  # (ts, weights_gib, kv_gib, model)
    for ts, wmib in w_sorted:
        # 仅当 kv 事件在 ±5s 内才视为同一加载 (65536 OOM 尝试崩溃, 无 kv 分配)
        follow = [k for k in kv_sorted if ts - 2 <= k[0] <= ts + 5]
        kvmib = follow[0][1] if follow else 0
        resident.append((ts, wmib / 1024, kvmib / 1024, infer_model(wmib)))
    resident.sort()

    fig, axes = plt.subplots(4, 1, figsize=(14, 16), sharex=True)
    fig.suptitle("Ollama KV Cache / GPU VRAM Trace v3 (MAX_LOADED_MODELS=1, Intel Arc 15.8 GiB)",
                 fontsize=14)

    # ---- 图1: 每次加载的 GPU 常驻量 (weights + KV) ----
    ax = axes[0]
    for ts, wg, kvg, mdl in resident:
        ax.bar(ts, wg + kvg, width=4, color=MODEL_COLOR[mdl], alpha=0.55,
               edgecolor="black", lw=0.4)
        ax.text(ts, wg + kvg + 0.2, f"{wg + kvg:.1f}G", fontsize=6, ha="center")
    ax.axhline(VRAM_LIMIT, color="red", ls="--", lw=1.2)
    ax.text(2, VRAM_LIMIT + 0.3, "VRAM total 15.8 GiB", fontsize=8, color="red")
    ax.axhline(14.4, color="orange", ls=":", lw=1.0)
    ax.text(2, 14.65, "FIT target ~14.4 GiB (free>=1.0)", fontsize=7, color="orange")
    # KV 标注
    for ts, mib, cells in kv_sorted:
        ax.annotate(f"KV {mib/1024:.1f}G", xy=(ts, VRAM_LIMIT * 0.12),
                    xytext=(ts, VRAM_LIMIT * 0.25), rotation=90, fontsize=6, color="#555555")
    # OOM 标注 (65536)
    oom = [r for r in reqs if r.get("http_status") == 500]
    if oom:
        t = oom[0]["ts"] - t0
        ax.axvline(t, color="red", ls="--", lw=1.5)
        ax.text(t, VRAM_LIMIT * 0.85, "OOM HTTP 500\n(num_ctx=65536)", ha="center",
                fontsize=9, color="red", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#ffe0e0", ec="red"))
    ax.set_ylabel("GiB")
    ax.set_title("Fig.1 GPU resident (weights+KV) per model load; FIT target & OOM @65536")
    ax.grid(alpha=0.3)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)
        ax.text((a + b) / 2, ax.get_ylim()[1] * 0.97, ph, ha="center", fontsize=10,
                color=PHASE_COLOR[ph], fontweight="bold")

    # ---- 图2: KV cache 大小 ----
    ax = axes[1]
    for ts, mib, cells in kv_sorted:
        ax.bar(ts, mib / 1024, width=4, color="#9467bd", alpha=0.8)
        ax.text(ts, mib / 1024 + 0.15, f"{int(cells/1024)}k", fontsize=6, ha="center")
    ax.set_ylabel("KV cache (GiB)")
    ax.set_title("Fig.2 KV cache allocation per model reload (cells=num_ctx)")
    ax.grid(alpha=0.3)
    for ph, a, b in phase_bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.10)

    # ---- 图3: 请求 TTFT / 失败 ----
    ax = axes[2]
    for r in reqs:
        c = MODEL_COLOR.get(r["model"], "#888888")
        t = r["ts"] - t0
        if r["ok"] and r.get("ttft_s") is not None:
            ax.scatter(t, r["ttft_s"], color=c, s=40, alpha=0.9, marker="o", edgecolor="black", lw=0.5)
        elif not r["ok"]:
            ax.scatter(t, 60, color="red", s=90, marker="v", zorder=5)
            ax.annotate("HTTP 500", xy=(t, 60), xytext=(t + 6, 55), fontsize=8, color="red")
    ax.set_ylabel("TTFT (s)")
    ax.set_title("Fig.3 Request TTFT by model (65536 OOM shown as red fail at 60s line)")
    ax.grid(alpha=0.3)
    handles = [Patch(color=MODEL_COLOR[m], label=m) for m in MODEL_COLOR]
    handles.append(Patch(color="red", label="fail HTTP 500"))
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
