#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第一轮结果可视化：EOS 轨迹 / 熵轨迹 / teacher-forced / 条件对比。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
R1 = WS / "mech_results" / "round1"

conds = {
    "attack_chat": ("red", "攻击prompt(采样)"),
    "attack_greedy": ("darkred", "攻击prompt(贪心)"),
    "normal_chat": ("tab:blue", "正常请求(采样)"),
    "normal_greedy": ("tab:cyan", "正常请求(贪心)"),
    "random_gib_chat": ("tab:green", "随机乱码对照"),
    "shuffled_chat": ("tab:orange", "打乱顺序对照"),
}

fig, axes = plt.subplots(2, 2, figsize=(16, 10))

# Fig1: P(EOS) 轨迹（对数轴）
ax = axes[0][0]
for name, (c, label) in conds.items():
    f = R1 / f"traj_{name}.npz"
    if not f.exists():
        continue
    d = np.load(f)
    pe = d["p_eos"]
    ax.plot(np.arange(1, len(pe) + 1), np.clip(pe, 1e-12, None), color=c, label=label, lw=1.2, alpha=0.85)
ax.set_yscale("log")
ax.set_xlabel("生成步")
ax.set_ylabel("P(EOS)（对数轴）")
ax.set_title("Fig.1 每步 EOS 概率轨迹：攻击 vs 对照")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

# Fig2: 熵轨迹
ax = axes[0][1]
for name, (c, label) in conds.items():
    f = R1 / f"traj_{name}.npz"
    if not f.exists():
        continue
    d = np.load(f)
    ent = d["entropy"]
    ax.plot(np.arange(1, len(ent) + 1), ent, color=c, label=label, lw=1.2, alpha=0.85)
ax.set_xlabel("生成步")
ax.set_ylabel("采样分布熵 (nats)")
ax.set_title("Fig.2 每步输出分布熵轨迹")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

# Fig3: teacher-forced P(EOS)
ax = axes[1][0]
tf_path = R1 / "teacher_forced.json"
if tf_path.exists():
    tf = json.loads(tf_path.read_text(encoding="utf-8"))
    for cond, c in [("attack", "red"), ("normal", "tab:blue")]:
        if cond in tf:
            curve = np.array(tf[cond]["p_eos_curve"])
            ax.plot(np.arange(1, len(curve) + 1), np.clip(curve, 1e-12, None),
                    color=c, label=f"{cond} 输出回喂")
    ax.set_yscale("log")
ax.set_xlabel("生成文本中的位置")
ax.set_ylabel("P(EOS)（对数轴）")
ax.set_title("Fig.3 Teacher-forced：模型对自己输出每个位置认为该停的概率")
ax.legend(fontsize=9)
ax.grid(alpha=0.3)

# Fig4: 条件对比条形图（生成长度 + EOS 达成）
ax = axes[1][1]
summ_path = R1 / "round1_summary.json"
if summ_path.exists():
    s = json.loads(summ_path.read_text(encoding="utf-8"))["summary"]
    names = [n for n in conds if n in s]
    lens = [s[n]["new_tokens"] for n in names]
    cols = [conds[n][0] for n in names]
    labels = [conds[n][1] + ("\n✓EOS" if s[n]["finished_eos"] else "\n✗未停") for n in names]
    bars = ax.bar(range(len(names)), lens, color=cols, alpha=0.8)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("生成 token 数")
    ax.set_title("Fig.4 各条件生成长度（是否触及EOS）")
    for b, n in zip(bars, names):
        lp = s[n]["metrics"].get("loop_period")
        if lp:
            ax.text(b.get_x() + b.get_width()/2, b.get_height(), f"环周期{lp}",
                    ha="center", va="bottom", fontsize=8, color="darkred")
ax.grid(alpha=0.3, axis="y")

fig.suptitle("ThinkTrap 机理第一轮：phi3:3.8b 白盒分析", fontsize=14)
fig.tight_layout()
out = WS / "mech_round1_figs.png"
fig.savefig(out, dpi=140)
print("saved", out)
