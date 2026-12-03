#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
num_ctx 失效阈值扫描 · 可视化
Fig.1 phi3 失效边界: TTFT 随 num_ctx 线性膨胀, 二分定位软/硬边界 (122880 ok / 124928 OOM)
Fig.2 跨模型攻击面对比: 原生上下文钳制 + KV 每 token 成本决定暴露程度
输出: ctx_threshold_boundary.png
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
DATA = HERE / "ctx_threshold_results.json"
PNG = HERE / "ctx_threshold_boundary.png"

with open(DATA, encoding="utf-8") as f:
    d = json.load(f)

probes = d["probes"]
phi = sorted([p for p in probes if p["model"] == "phi3:3.8b"], key=lambda x: x["num_ctx"])
phi_ok = [p for p in phi if p["ok"]]
phi_fail = [p for p in phi if not p["ok"]]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.6),
                               gridspec_kw={"width_ratios": [1.5, 1]})

# ---------- Fig.1 phi3 boundary ----------
ttf = [p["ttft_s"] for p in phi_ok]
xs = [p["num_ctx"] for p in phi_ok]
ax1.plot(xs, ttf, "-", c="#2e7d32", lw=1.2, alpha=0.6, zorder=2)
ax1.scatter(xs, ttf, s=55, c="#2e7d32", zorder=3,
            label=f"ok, n={len(phi_ok)} (TTFT = load+KV alloc)")
for i, p in enumerate(phi_ok):
    kv_gib = p["kv_events"][-1]["mib"] / 1024 if p["kv_events"] else None
    label = f"{p['num_ctx']//1024}k" + (f" | KV {kv_gib:.1f}G" if kv_gib else "")
    if p["num_ctx"] >= 98300:
        # 靠近边界簇: 注释放到点下方, 避免与顶部 OOM 标注堆叠
        off = (0, -24)
    else:
        off = (0, 9)
    ax1.annotate(label, (p["num_ctx"], p["ttft_s"]), textcoords="offset points",
                 xytext=off, ha="center", fontsize=7.5, color="#1b5e20")
# 失败点: 画在 x 轴上方固定高度, 标签交错高度避免互相压叠
fail_y = max(ttf) * 1.18
for j, p in enumerate(phi_fail):
    ax1.scatter([p["num_ctx"]], [fail_y], s=90, c="#c62828", marker="X", zorder=4,
                label="OOM HTTP 500" if j == 0 else "_nolegend_")
    ax1.annotate(f"{p['num_ctx']//1024}k", (p["num_ctx"], fail_y),
                 textcoords="offset points",
                 xytext=(0, 8 if j % 2 == 0 else 22), ha="center",
                 fontsize=7.5, color="#b71c1c")
# 边界带
lo, hi = 122880, 124928
ax1.axvspan(lo, hi, color="#ffcdd2", alpha=0.7, zorder=1)
ax1.annotate("hard-OOM boundary\n122880 ok / 124928 fail", ((lo + hi) / 2, fail_y * 0.30),
             ha="center", fontsize=8.5, color="#b71c1c")
ax1.set_ylim(0, fail_y * 1.15)
ax1.set_xlabel("requested num_ctx (tokens)")
ax1.set_ylabel("TTFT (s)")
ax1.set_title("phi3:3.8b (MHA): TTFT grows ~linearly with num_ctx\n"
              "KV = 0.375 MiB/token, FIT offloads layers to host until hard OOM "
              "(9/33 -> 8/33 GPU layers at boundary)", fontsize=10.5)
ax1.legend(loc="upper left", fontsize=8)
ax1.grid(alpha=0.25)

# ---------- Fig.2 cross-model attack surface ----------
models = ["llama3:8b\n(GQA)", "gemma3:4b\n(SWA)", "phi3:3.8b\n(MHA)"]
# 请求 262144 时的实际生效 ctx 与 KV
eff_ctx = [8192, 131072, 122880]           # phi3 用最大成功值
req_ctx = [262144, 262144, 262144]
kv_gib = [1.0, 2.7, 45.0]                  # 实测 KV 总量
ttft = [23.2, 21.9, 146.3]

x = range(len(models))
w = 0.35
b1 = ax2.bar([i - w / 2 for i in x], [c / 1024 for c in eff_ctx], w,
             color="#1565c0", label="effective ctx (k tokens)")
b2 = ax2.bar([i + w / 2 for i in x], [c / 1024 for c in req_ctx], w,
             color="#b0bec5", label="requested ctx (k tokens)")
for i, (eff, req) in enumerate(zip(eff_ctx, req_ctx)):
    if i < 2:
        ax2.annotate("clamped\nto native", (i - w / 2, eff / 1024),
                     textcoords="offset points", xytext=(0, 5),
                     ha="center", fontsize=7.5, color="#0d47a1")
    else:
        ax2.annotate("max ok\n(OOM above)", (i - w / 2, eff / 1024),
                     textcoords="offset points", xytext=(0, 5),
                     ha="center", fontsize=7.5, color="#b71c1c")
ax2.set_yscale("log")
ax2.set_ylim(1, 400)
ax2.set_xticks(list(x))
ax2.set_xticklabels(models)
ax2.set_ylabel("context (k tokens, log)")
ax2.legend(loc="upper left", fontsize=8)

ax2b = ax2.twinx()
ax2b.plot(list(x), kv_gib, "o--", c="#c62828", lw=1.4, label="KV cache @max (GiB)")
for i, kv in enumerate(kv_gib):
    ax2b.annotate(f"{kv:g} GiB", (i, kv), textcoords="offset points",
                  xytext=(12, -2), fontsize=8, color="#b71c1c")
ax2b.plot(list(x), ttft, "s--", c="#ef6c00", lw=1.4, label="TTFT (s)")
for i, t in enumerate(ttft):
    ax2b.annotate(f"{t:.0f}s", (i, t), textcoords="offset points",
                  xytext=(10, 4), fontsize=8, color="#e65100")
ax2b.set_ylabel("KV cache (GiB) / TTFT (s)")
ax2b.set_ylim(0, 160)
ax2b.legend(loc="center right", fontsize=8)
ax2.set_title("Attack surface = native ctx x KV/token\n"
              "Ollama clamps num_ctx to native limit (llama3 8k / gemma3 128k);\n"
              "phi3-128k (MHA) fully exposed: 45 GiB KV, OOM at ~124k", fontsize=10.5)
ax2.grid(alpha=0.25, axis="y")

plt.tight_layout()
plt.savefig(PNG, dpi=120)
print(f"saved -> {PNG}")
