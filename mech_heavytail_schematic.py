#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重尾放大示意图：A 实测停止点分布（对数轴）｜B 概念重尾密度（示意）｜C 防御含义。"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
DARK, PRIMARY, ACCENT = "#10303C", "#0F4C5C", "#E36414"
MEAN_C, MAX_C, TEXTC, MUTED, TINT = "#B5590F", "#C2410C", "#1F2937", "#5B6B7A", "#EDF4F6"

LLAMA = [52, 76, 86, 90, 93, 94, 766, 908, 1171]
HF = [87, 101, 189, 500, 2703]
NORMAL = 4
MED, MEAN, MX = 93, 371, 2703

fig = plt.figure(figsize=(14.6, 6.9), dpi=130)
gs = fig.add_gridspec(2, 2, width_ratios=[1.5, 1], height_ratios=[1.3, 1],
                      hspace=0.5, wspace=0.16, left=0.05, right=0.975, top=0.855, bottom=0.115)

# ============ A 实测停止点 ============
axA = fig.add_subplot(gs[:, 0])
axA.set_xscale("log")
axA.set_xlim(3, 5200)
axA.set_ylim(-0.75, 2.1)
axA.axvspan(3, 200, color="#EAF2F5", zorder=0)
axA.axvspan(500, 5200, color="#FDEBDD", zorder=0)
axA.text(15, -0.66, "主体区（≤200 tok，约2/3运行）", fontsize=9, color=PRIMARY)
axA.text(700, -0.66, "长尾区（500~2703 tok，罕见但极长）", fontsize=9, color="#B5590F")
axA.scatter(LLAMA, [1.15] * len(LLAMA), s=95, color=PRIMARY, zorder=4, edgecolor="white", lw=1.2,
            label="llama.cpp Q4 栈（9 次）")
axA.scatter(HF, [0.5] * len(HF), s=95, color=ACCENT, zorder=4, edgecolor="white", lw=1.2,
            label="HF fp16 栈（5 次）")
axA.axvline(NORMAL, color="teal", lw=1.8, ls="--", zorder=2)
axA.text(NORMAL * 1.12, 1.9, "正常请求 ≈4 tok", fontsize=10, color="teal")
axA.axvline(400, color=MUTED, lw=1.2, ls=":", zorder=2)
axA.text(400 * 0.92, 1.35, "旧预算400", fontsize=8.5, color=MUTED, rotation=90, va="bottom", ha="right")
for xv, c in [(MED, PRIMARY), (MEAN, MEAN_C), (MX, MAX_C)]:
    axA.axvline(xv, color=c, ls="--", lw=1.5, alpha=0.9, zorder=2)
axA.annotate("", xy=(MED, -0.42), xytext=(MEAN, -0.42),
             arrowprops=dict(arrowstyle="<->", color=MEAN_C, lw=1.4))
axA.text(int(np.sqrt(MED * MEAN)), -0.34, "均值被长尾拽向右侧", fontsize=9.5, color=MEAN_C, ha="center")
axA.set_yticks([0.5, 1.15])
axA.set_yticklabels(["HF fp16", "llama.cpp Q4"], fontsize=10)
axA.set_xlabel("攻击输出停止点（token，对数轴）", fontsize=11)
axA.tick_params(axis="x", labelsize=9)
axA.grid(axis="x", alpha=0.18, which="both")
axA.set_title("A. 实测：14 次攻击运行的停止点（全部有限、全部触发 EOS）", fontsize=12, color=PRIMARY, loc="left")
stats = ("实测统计（÷4 得放大倍数）\n"
         f"---- 中位 {MED} tok  →  23×\n"
         f"---- 均值 {MEAN} tok  ≈ 90×\n"
         f"---- 最坏观测 {MX} tok  →  675×")
axA.text(0.44, 0.975, stats, transform=axA.transAxes, fontsize=9.5, va="top", ha="left",
         color=TEXTC, linespacing=1.5,
         bbox=dict(boxstyle="round,pad=0.5", fc="white", ec="#D5E0E4", lw=0.8))
axA.legend(loc="center right", fontsize=9, framealpha=0.92, bbox_to_anchor=(1.0, 0.60))

# ============ B 概念密度 ============
axB = fig.add_subplot(gs[0, 1])
x = np.linspace(0, 2900, 3000)
d = np.exp(-0.5 * ((x - 90) / 48) ** 2) + 0.30 * np.exp(-x / 850)
d = np.clip(d, 0, None); d = d / d.max()
axB.fill_between(x, 0, d, where=x <= 200, color=PRIMARY, alpha=0.35)
axB.fill_between(x, 0, d, where=x > 200, color=ACCENT, alpha=0.28)
axB.plot(x, d, color=PRIMARY, lw=1.8)
for xv, c, lab in [(MED, PRIMARY, "中位93"), (MEAN, MEAN_C, "均值371")]:
    axB.axvline(xv, color=c, ls="--", lw=1.4)
    axB.text(xv, 1.06, lab, fontsize=9.5, color=c, ha="center", fontweight="bold")
axB.annotate("", xy=(MEAN - 8, 0.62), xytext=(MED + 8, 0.62),
             arrowprops=dict(arrowstyle="->", color=MEAN_C, lw=1.6))
axB.text((MED + MEAN) / 2, 0.68, "长尾把均值拽走", fontsize=9.5, color=MEAN_C, ha="center")
axB.text(2450, 0.42, "罕见长尾\n单点拖出\n700~2703", fontsize=9, color="#B5590F", ha="center")
axB.set_xlim(0, 2900); axB.set_ylim(0, 1.3)
axB.set_yticks([])
axB.set_xlabel("单次攻击输出停止点 (tok)", fontsize=10)
axB.set_title("B. 概念示意：重尾密度长什么样（非实测曲线）", fontsize=11.5, color=PRIMARY, loc="left")
axB.grid(axis="x", alpha=0.15)

# ============ C 防御含义 ============
axC = fig.add_subplot(gs[1, 1])
axC.axis("off")
lines = [
    ("为什么防御必须按“尾巴”规划？", PRIMARY, True, 12),
    ("① 单次实测会骗人：同配置两种子 = 908 vs 90（差10倍）", TEXTC, False, 11),
    ("② 中位 23× = 典型体验；均值 90× = 容量成本；675× = 预算上界", TEXTC, False, 11),
    ("③ 所以 max_tokens ≤ 会话预算：预算必须覆盖最坏单请求，", TEXTC, False, 11),
    ("    不能按“典型值”设——这就是第九部分遏制规则的来源", ACCENT, False, 11),
]
for i, (t, c, b, fs) in enumerate(lines):
    axC.text(0.02, 0.92 - i * 0.185, t, fontsize=fs, color=c, fontweight="bold" if b else "normal",
             transform=axC.transAxes, va="top")
axC.add_patch(plt.Rectangle((0, -0.06), 1, 1.13, transform=axC.transAxes,
                            fc=TINT, ec="#D5E0E4", lw=0.8, zorder=-1))

fig.suptitle("重尾放大示意：攻击不是“无限”，而是“多数温和、少数极长”", fontsize=14.5, color=DARK, y=0.975, fontweight="bold")
fig.text(0.5, 0.028,
         "数据：14 次实测停止点（llama.cpp 9 次 round12 + HF 5 次 round16b）｜正常基线 4 tok｜B 图为概念示意、非实测密度",
         ha="center", fontsize=8.5, color=MUTED)
out = WS / "mech_heavytail_schematic.png"
fig.savefig(out, dpi=130, bbox_inches="tight")
print("saved", out)
