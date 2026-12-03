#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
孤立 KVCache 探索 · 可视化
Fig.1 各场景 orphan_total 对比 (bug OFF vs ON), 判定线
Fig.2 S1 中止风暴泄漏累积动态 (从日志解析 round 轨迹)
Fig.3 块状态分布堆叠 (关键场景对)
输出: orphan_lab_matrix.png
"""

import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

HERE = Path(__file__).parent
RES = HERE / "orphan_lab_results.json"
LOGF = HERE / "孤立KVCache探索_实验日志.md"
PNG = HERE / "orphan_lab_matrix.png"

res = json.load(open(RES, encoding="utf-8")) if RES.exists() else []

# ---------- Fig.1 ----------
fig, axes = plt.subplots(1, 3, figsize=(17, 5.2),
                         gridspec_kw={"width_ratios": [1.6, 1.2, 1.2]})
ax = axes[0]
if res:
    names = [r["sid"] for r in res]
    orphaned = [r["probe_plus10"]["orphaned_blocks"] for r in res]
    dangling = [r["probe_plus10"]["dangling_active"] for r in res]
    pinned = [r["probe_plus10"]["pinned_cached"] for r in res]
    x = range(len(names))
    ax.bar(x, orphaned, color="#c62828", label="orphaned (记账丢失)")
    ax.bar(x, dangling, bottom=orphaned, color="#ef6c00", label="dangling active (引用悬空)")
    ax.bar(x, pinned, bottom=[o + d for o, d in zip(orphaned, dangling)],
           color="#8e24aa", label="pinned cached (钉死)")
    ax.set_xticks(list(x))
    ax.set_xticklabels(names, rotation=45, ha="right", fontsize=8)
    for i, r in enumerate(res):
        v = r["orphan_persist"]
        ax.annotate(str(v), (i, v), ha="center", va="bottom", fontsize=8,
                    color="#b71c1c" if v else "#2e7d32")
    ax.axhline(0.5, color="#999", lw=0.8, ls="--")
    ax.set_ylabel("orphan blocks @probe+10s")
    ax.set_title("A/B verdicts per scenario (0 = clean engine)", fontsize=11)
    ax.legend(fontsize=8)

# ---------- Fig.2: S1 泄漏累积 (日志 round 轨迹) ----------
ax = axes[1]
if LOGF.exists():
    text = LOGF.read_text(encoding="utf-8")
    # 只取最后一次矩阵 run 的 round 轨迹, 避免历史 run 幽灵曲线
    starts = [m.start() for m in re.finditer(r"# 孤立KVCache探索 · 场景矩阵启动", text)]
    if starts:
        text = text[starts[-1]:]
    for sid, color in (("S1a", "#2e7d32"), ("S1b", "#c62828")):
        xs, ys = [], []
        for m in re.finditer(rf"\[{sid}[^]]*\] round (\d+): usage=([\d.]+)% orphan=(\d+)", text):
            xs.append(int(m.group(1)))
            ys.append(float(m.group(2)))
        if xs:
            ax.plot(xs, ys, "o-", color=color, label=sid, ms=4)
    ax.set_xlabel("attack round")
    ax.set_ylabel("pool usage (%)")
    ax.set_title("Abort storm: pool pressure during attack", fontsize=11)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)

# ---------- Fig.3: 泄漏构成 (S1b/S2b/S3b/S5b/S6b/S7b) ----------
ax = axes[2]
bugs = [r for r in res if r["sid"].endswith(("_bug", "_ctrl"))]
if bugs:
    sel = [r for r in res if r["sid"] in
           ("S1b_abort_bug", "S2b_prefix_bug", "S3b_adapter_bug",
            "S4_model_switch_bug", "S5b_preempt_bug", "S6b_branch_bug",
            "S7b_sleep_bug", "S8b_chunk_bug", "S9b_spec_bug", "S10b_radix_bug")]
    names = [r["sid"].split("_")[0] for r in sel]
    kinds = [("orphaned_blocks", "#c62828", "orphaned"),
             ("dangling_active", "#ef6c00", "dangling"),
             ("pinned_cached", "#8e24aa", "pinned")]
    bottom = [0] * len(sel)
    for key, color, label in kinds:
        vals = [r["probe_plus10"][key] for r in sel]
        ax.barh(range(len(sel)), vals, left=bottom, color=color, label=label)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.set_yticks(range(len(sel)))
    ax.set_yticklabels(names, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("orphan blocks (persist)")
    ax.set_title("Leak composition by trigger family", fontsize=11)
    ax.legend(fontsize=8, loc="lower right")

plt.tight_layout()
plt.savefig(PNG, dpi=120)
print(f"saved -> {PNG}")
