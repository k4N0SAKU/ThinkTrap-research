#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Crash-Reload 循环攻击实验 · 可视化
3 联图 (共享时间轴):
  Fig.1 正常用户 TTFT 散点 (绿=成功, 红=失败), 攻击期底色 + 崩溃事件刻度
  Fig.2 llama-server 内存锯齿 (WS) + 系统可用内存镜像
  Fig.3 正常流量分桶成功率 (20s/桶)
输出: crash_loop_timeline.png
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
DATA = HERE / "crash_loop_results.json"
PNG = HERE / "crash_loop_timeline.png"

with open(DATA, encoding="utf-8") as f:
    d = json.load(f)

reqs = d["requests"]
samples = d["samples"]
events = d["events"]
summary = d["summary"]

normal = [r for r in reqs if r["role"] == "normal"]
attack = [r for r in reqs if r["role"] == "attack"]
crashes = [r for r in attack if r.get("http_status") == 500]

phase_bounds = {}
for e in events:
    for ph in ("BASELINE", "ATTACK", "RECOVERY"):
        if e["msg"].startswith(f"{ph} start"):
            phase_bounds.setdefault(ph + "_start", e["t_wall"])
        if e["msg"].startswith(f"{ph} end"):
            phase_bounds.setdefault(ph + "_end", e["t_wall"])

t_end = max(s["t_wall"] for s in samples)
fig, axes = plt.subplots(3, 1, figsize=(13, 10), sharex=True,
                         gridspec_kw={"height_ratios": [3, 2, 1.4]})

ax1, ax2, ax3 = axes

# 阶段底色
bands = [("BASELINE", "#e8f4ea"), ("ATTACK", "#fde8e8"), ("RECOVERY", "#e8eef8")]
for ph, color in bands:
    t0 = phase_bounds.get(f"{ph}_start")
    t1 = phase_bounds.get(f"{ph}_end")
    if t0 is not None and t1 is not None:
        for ax in axes:
            ax.axvspan(t0, t1, color=color, zorder=0)
        ax1.text((t0 + t1) / 2, ax1.get_ylim()[1], ph, ha="center", va="bottom",
                 fontsize=9, color="#555")

# Fig.1 正常用户 TTFT
ok_r = [r for r in normal if r["ok"]]
fail_r = [r for r in normal if not r["ok"]]
ax1.scatter([r["ts"] for r in ok_r], [r["ttft_s"] for r in ok_r],
            s=28, c="#2e7d32", zorder=3, label=f"normal ok (n={len(ok_r)})")
if fail_r:
    ax1.scatter([r["ts"] for r in fail_r],
                [r["dur_s"] if r.get("dur_s") else 100 for r in fail_r],
                s=60, c="#c62828", marker="x", zorder=4,
                label=f"normal fail/timeout (n={len(fail_r)})")
# y 上限需覆盖成功 TTFT 与失败请求的实际耗时(超时 ~120s), 否则失败标记会被裁掉
ys = [r["ttft_s"] for r in ok_r if r.get("ttft_s")] + \
     [r["dur_s"] for r in fail_r if r.get("dur_s")]
ymax1 = max(ys) * 1.25 if ys else 1.0
crash_top = [ymax1 * 0.97] * len(crashes)
ax1.scatter([r["ts"] for r in crashes], crash_top, marker="|", s=200,
            c="#b71c1c", zorder=4, label=f"attacker OOM crash (n={len(crashes)})")
ax1.set_ylim(0, ymax1 * 1.08)
ax1.set_ylabel("normal user TTFT (s)")
ax1.legend(loc="upper left", fontsize=8)
nb = summary["normal_traffic"]


def fmt(v, suffix="s"):
    return f"n/a" if v is None else f"{v}{suffix}"


at = nb["ATTACK"]
title1 = (
    "Crash-Reload Loop Attack: normal-user TTFT vs. time  "
    f"(baseline avg {nb['BASELINE']['avg_ttft_s']}s -> ATTACK {at['ok']}/{at['total']} ok "
    f"(all client-timeout >120s) -> recovery first-req {fmt(nb['RECOVERY']['avg_ttft_s'])})")
ax1.set_title(title1, fontsize=11)

# Fig.2 内存锯齿
t = [s["t_wall"] for s in samples]
rss = [s["rss_sum_mb"] for s in samples]
avail = [s["avail_mb"] for s in samples]
ax2.plot(t, rss, c="#1565c0", lw=1.2, label="llama-server WS (MB)")
ax2.plot(t, avail, c="#ef6c00", lw=1.2, alpha=0.8, label="system available (MB)")
ax2.set_ylabel("memory (MB)")
ax2.legend(loc="upper left", fontsize=8)
ax2.set_title("Memory sawtooth from repeated load->OOM-crash cycles "
              f"(peak WS {summary['peak_llama_server_ws_mb']:.0f} MB, "
              f"min system avail {summary['min_system_avail_mb']:.0f} MB)", fontsize=11)

# Fig.3 分桶成功率
BIN = 20.0
bins = {}
for r in normal:
    b = int(r["ts"] // BIN)
    bins.setdefault(b, []).append(r)
xs = sorted(bins)
rates = [100.0 * len([r for r in bins[b] if r["ok"]]) / len(bins[b]) for b in xs]
colors = ["#2e7d32" if r >= 90 else ("#f9a825" if r >= 50 else "#c62828") for r in rates]
ax3.bar([b * BIN + BIN / 2 for b in xs], rates, width=BIN * 0.9, color=colors)
ax3.set_ylim(0, 105)
ax3.set_ylabel("ok rate (%)")
ax3.set_xlabel("t_wall (s)")
ax3.set_title("Normal-traffic success rate per 20s bin", fontsize=11)

plt.tight_layout()
plt.savefig(PNG, dpi=120)
print(f"saved -> {PNG}")
