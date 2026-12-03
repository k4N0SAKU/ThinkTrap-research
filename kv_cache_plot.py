# -*- coding: utf-8 -*-
"""
KV Cache 追踪可视化脚本
读取 kv_cache_trace_data.json，生成:
  图1: 显存堆叠面积图 + 15.8GB 上限线 + 阶段/事件标注
  图2: 各模型 context_length (KV Cache 代理) 时间序列
  图3: 请求 TTFT / 总耗时散点 (按模型着色)
  图4: 请求成功/失败时间线
"""

import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

DATA_FILE = "kv_cache_trace_data.json"
PNG_FILE = "kv_cache_trace.png"
VRAM_LIMIT = 15.8

PHASE_ORDER = ["S0", "S1", "S2", "S3", "S4"]
PHASE_LABEL = {"S0": "S0 Baseline", "S1": "S1 Residency",
               "S2": "S2 Context+", "S3": "S3 SwitchStorm", "S4": "S4 Unload"}
PHASE_COLOR = {"S0": "#2ca02c", "S1": "#1f77b4", "S2": "#ff7f0e",
               "S3": "#d62728", "S4": "#9467bd"}
MODEL_COLOR = {"phi3:3.8b": "#1f77b4", "gemma3:4b": "#ff7f0e", "llama3:8b": "#2ca02c"}


def load():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def phase_bounds(data):
    """由 events 计算每个阶段的起止时间"""
    t0 = data["samples"][0]["ts"] if data["samples"] else 0
    events = sorted(data["events"], key=lambda e: e["ts"])
    starts = {}
    for e in events:
        if e["phase"].startswith("S") and len(e["phase"]) == 2:
            starts.setdefault(e["phase"], e["ts"])
    # 排序阶段起点
    order = sorted(starts.items(), key=lambda kv: kv[1])
    bounds = []
    for i, (ph, ts) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else (data["samples"][-1]["ts"] if data["samples"] else ts)
        bounds.append((ph, ts - t0, end - t0))
    return t0, bounds


def plot(data):
    samples = data["samples"]
    reqs = data["requests"]
    if not samples:
        print("no samples")
        return
    t0 = samples[0]["ts"]
    ts = [s["ts"] - t0 for s in samples]
    total = [s["total_vram_gb"] for s in samples]
    _, bounds = phase_bounds(data)

    models = MODEL_COLOR.keys()
    fig, axes = plt.subplots(4, 1, figsize=(14, 16), sharex=True)
    fig.suptitle("Ollama KV Cache / VRAM Trace (Intel Arc 15.8 GiB)", fontsize=14)

    # ---- 图1: 显存堆叠 ----
    ax = axes[0]
    for m in models:
        vals = [s["models"].get(m, 0) or 0 for s in samples]
        ax.plot(ts, vals, label=m, color=MODEL_COLOR[m], lw=1.2)
    ax.plot(ts, total, label="total size_vram", color="black", lw=2)
    ax.axhline(VRAM_LIMIT, color="red", ls="--", lw=1.5, label="VRAM limit 15.8")
    ax.set_ylabel("size_vram (GB)")
    ax.set_title("Fig.1 VRAM usage (model weights resident) & limit")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.3)
    for ph, a, b in bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.08)
        ax.text(a + (b - a) / 2, ax.get_ylim()[1] * 0.98, PHASE_LABEL[ph],
                ha="center", fontsize=9, color=PHASE_COLOR[ph], fontweight="bold")

    # ---- 图2: context_length ----
    ax = axes[1]
    for m in models:
        ctx = [s["contexts"].get(m, 0) or 0 for s in samples]
        ax.step(ts, ctx, label=m, color=MODEL_COLOR[m], lw=1.2, where="post")
    ax.set_ylabel("context_length (tokens)")
    ax.set_title("Fig.2 Per-model context_length (KV Cache proxy)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.3)
    for ph, a, b in bounds:
        ax.axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.08)

    # ---- 图3: 请求 TTFT / 耗时 ----
    ax = axes[2]
    for r in reqs:
        c = MODEL_COLOR.get(r["model"], "#888888")
        t = r["ts"] - t0
        if r["ok"] and r.get("ttft_s") is not None:
            ax.scatter(t, r["ttft_s"], color=c, s=28, alpha=0.8, marker="o")
        if r["ok"] and r.get("dur_s") is not None:
            ax.scatter(t, r["dur_s"], color=c, s=10, alpha=0.4, marker="x")
        if not r["ok"]:
            ax.scatter(t, 120, color="red", s=60, marker="v", zorder=5)
    ax.set_ylabel("seconds")
    ax.set_ylim(0, 130)
    ax.set_title("Fig.3 Request TTFT (o) / total (x), red=v timeout / fail")
    ax.grid(alpha=0.3)
    handles = [Patch(color=MODEL_COLOR[m], label=m) for m in models]
    handles.append(Patch(color="red", label="fail/timeout"))
    ax.legend(handles=handles, loc="upper left", fontsize=8)

    # ---- 图4: 请求结果时间线 ----
    ax = axes[3]
    ok_y, fail_y = 1.0, 0.0
    ok_t, fail_t = [], []
    for r in reqs:
        t = r["ts"] - t0
        if r["ok"]:
            ok_t.append(t)
        else:
            fail_t.append(t)
    ax.scatter(ok_t, [ok_y] * len(ok_t), color="green", s=12, label=f"ok ({len(ok_t)})")
    ax.scatter(fail_t, [fail_y] * len(fail_t), color="red", s=24, marker="x", label=f"fail ({len(fail_t)})")
    ax.set_ylim(-0.3, 1.5)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["fail", "ok"])
    ax.set_title("Fig.4 Request result timeline")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    # 底部时间轴
    axes[3].set_xlabel("time (s since experiment start)")
    for ph, a, b in bounds:
        axes[3].axvspan(a, b, color=PHASE_COLOR[ph], alpha=0.08)
        axes[3].text(a + (b - a) / 2, 1.3, PHASE_LABEL[ph], ha="center", fontsize=8, color=PHASE_COLOR[ph])

    # 事件标注（图1 顶部）
    ax = axes[0]
    for e in data["events"]:
        t = e["ts"] - t0
        ax.annotate(e["msg"][:18], xy=(t, ax.get_ylim()[0]), xytext=(t, -0.5),
                    fontsize=6, rotation=90, ha="right", color="#555555")

    plt.tight_layout()
    plt.savefig(PNG_FILE, dpi=120)
    print(f"saved -> {PNG_FILE}")


if __name__ == "__main__":
    plot(load())
