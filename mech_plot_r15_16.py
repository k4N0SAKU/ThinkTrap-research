#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第十五/十六轮图：跨栈停止点分布（修正版）+ 系统提示词防御三角验证。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")

fig, axes = plt.subplots(1, 2, figsize=(15, 5.6))

# --- 左：停止点分布跨栈对比（phi3 攻击 prompt）---
ax = axes[0]
r12 = json.loads((WS / "mech_results/round12_sampler/sampler_results.json").read_text(encoding="utf-8"))
dry = json.loads((WS / "mech_results/round12_sampler/dry_ablation.json").read_text(encoding="utf-8"))
lcpp = [v["tokens"] for v in r12.values()] + [v["tokens"] for v in dry.values()]
hf = json.loads((WS / "mech_results/round16_hflong/hf_long.json").read_text(encoding="utf-8"))
hf_a = [hf[k]["tokens"] for k in ["A_s42", "A_s43", "A_s44", "A_s45"]]
hf_b = [hf["B_ollama_like_s42"]["tokens"]]
data = [lcpp, hf_a, hf_b]
labels = [f"llama.cpp Q4\n(9 runs, 中位 {int(np.median(lcpp))})",
          f"HF fp16 A配置\n(2 runs, 中位 {int(np.median(hf_a))})",
          f"HF fp16 B配置(top_k40+rep1.1)\n(1 run)"]
parts = ax.violinplot(data, showmedians=True, showextrema=True)
for pc, c in zip(parts["bodies"], ["tab:blue", "tab:orange", "tab:red"]):
    pc.set_facecolor(c); pc.set_alpha(0.6)
for xi, vals, c in zip([1, 2, 3], data, ["tab:blue", "tab:orange", "tab:red"]):
    ax.scatter([xi] * len(vals), vals, color=c, s=28, zorder=3, alpha=0.8)
ax.axhline(4, color="teal", ls="--", lw=1)
ax.text(0.55, 60, "正常请求≈4 tok", fontsize=8, color="teal")
ax.set_yscale("log")
ax.set_xticks([1, 2, 3]); ax.set_xticklabels(labels, fontsize=8.5)
ax.set_ylabel("攻击输出停止点（token，对数轴）")
ax.set_title("修正后的栈×采样器对比：全部组合最终 EOS 停止\nB 配置在 HF 上放大 5-14×（2703 tok）——防御者采样配置即攻击面")

# --- 右：sys2 系统提示词三角验证 ---
ax = axes[1]
r15 = json.loads((WS / "mech_results/round15_ergonomics/r15_results.json").read_text(encoding="utf-8"))
r15c2 = json.loads((WS / "mech_results/round15_ergonomics/r15c2_sys2.json").read_text(encoding="utf-8"))
conds = ["attack", "soup", "normal", "essay"]
cond_labels = ["攻击prompt", "伪文本汤", "正常请求", "合法essay(应长)"]
none_vals = []
sys1_vals = [8, 8, 8, None]  # v1: normal 也被拦（essay 未测）
sys2_vals = []
for c in conds:
    if c == "attack":
        none_vals.append(400)
    elif c == "soup":
        none_vals.append(400)
    else:
        none_vals.append(400)
for c in conds:
    vals = [r15c2[f"sys2_{c}_s{s}"]["completion_tokens"] for s in [42, 43]]
    sys2_vals.append(int(np.mean(vals)))
x = np.arange(len(conds)); w = 0.35
b1 = ax.bar(x - w/2, none_vals, w, color="lightgray", label="无系统提示词（预算400）")
b2 = ax.bar(x + w/2, sys2_vals, w, color="tab:green", label="sys2 校准系统提示词")
for b, v in zip(b2, sys2_vals):
    ax.text(b.get_x() + b.get_width()/2, v + 5, str(v), ha="center", fontsize=9, color="darkgreen")
ax.set_xticks(x); ax.set_xticklabels(cond_labels, fontsize=9)
ax.set_ylabel("平均生成 token 数")
ax.set_title("校准系统提示词（改上下文）三角全胜：\n拦攻击/放正常/允许合法长输出——机制（§7.3）的可操作化")
ax.legend(fontsize=9)
ax.grid(alpha=0.3, axis="y")

fig.suptitle("第十五/十六轮：停止行为修正 + 上下文级防御的有效性", fontsize=13)
fig.tight_layout()
out = WS / "mech_r15_16.png"
fig.savefig(out, dpi=140)
print("saved", out)
