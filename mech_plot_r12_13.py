#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第十二/十三轮图：停止点分布（栈对比）+ 读出状态分歧剖面 + 修补无效性。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")

fig, axes = plt.subplots(1, 3, figsize=(17, 5.2))

# --- Fig A: llama.cpp 停止点分布（9 次运行）---
ax = axes[0]
r12 = json.loads((WS / "mech_results/round12_sampler/sampler_results.json").read_text(encoding="utf-8"))
dry = json.loads((WS / "mech_results/round12_sampler/dry_ablation.json").read_text(encoding="utf-8"))
stops = [(v["tokens"], k) for k, v in r12.items()]
stops += [(v["tokens"], k) for k, v in dry.items()]
stops.sort()
names = [k.split("_s")[0] + ("*s" + k.split("_s")[-1] if "_s" in k else "") for _, k in stops]
vals = [v for v, _ in stops]
cols = ["tab:blue" if "A_" in k or "A_dry" in k else ("tab:orange" if "B_" in k else ("tab:green" if "C_" in k else "tab:red")) for _, k in stops]
ax.barh(range(len(vals)), vals, color=cols, alpha=0.85)
ax.set_yticks(range(len(vals)))
ax.set_yticklabels(names, fontsize=7.5)
ax.axvline(4, color="tab:cyan", ls="--", lw=1.2)
ax.text(10, len(vals)-1.4, "正常请求≈4 tok", fontsize=8, color="teal")
ax.axvline(400, color="gray", ls=":", lw=1)
ax.text(405, 0.2, "HF白盒预算", fontsize=8, color="gray", rotation=90)
ax.set_xlabel("攻击输出停止点（token）")
ax.set_title("A. llama.cpp 栈下攻击输出停止点分布\n（9次运行全部EOS，重尾 52~1171，中位93）")
ax.grid(alpha=0.3, axis="x")

# --- Fig B: 读出状态分歧剖面 ---
ax = axes[1]
prof = json.loads((WS / "mech_results/round13_patch/divergence_profile.json").read_text(encoding="utf-8"))
Ls = [p["layer"] for p in prof]
ax.plot(Ls, [p["cos_atk_vs_resc"] for p in prof], "o-", color="tab:blue", ms=4, label="攻击 vs 攻击+指令")
ax.plot(Ls, [p["cos_atk_vs_instr"] for p in prof], "s--", color="tab:orange", ms=4, label="攻击 vs 纯指令")
ax.axhline(1.0, color="gray", ls=":", lw=0.8)
ax.set_xlabel("层号")
ax.set_ylabel("最后位置隐状态余弦相似度")
ax.set_title("B. 任务信号的层间分化：L16+ 读出状态逐步分离\n（上下文差异在上半层网络写入）")
ax.legend(fontsize=9)
ax.grid(alpha=0.3)

# --- Fig C: 修补无效性示意（行为验证）---
ax = axes[2]
ver = json.loads((WS / "mech_results/round13_patch/behavior_verification.json").read_text(encoding="utf-8"))
pts = list(ver.keys())
toks = [ver[p]["tokens"] for p in pts]
cols = ["tab:blue" if ver[p]["eos"] else "red" for p in pts]
ax.bar(pts, toks, color=cols, alpha=0.85)
ax.axhline(30, color="gray", ls=":", lw=1)
ax.text(0.1, 30.5, "验证预算30tok", fontsize=8, color="gray")
ax.set_xlabel("修补层（注入救援状态的位置）")
ax.set_ylabel("修补后贪心生成长度")
ax.set_title("C. 单点读出修补无法改变生成轨迹\n（所有层输出与未修补攻击完全相同→任务框架在上下文中）")
ax.grid(alpha=0.3, axis="y")

fig.suptitle("第十二/十三轮：栈依赖的停止行为 + 任务信号的分布式本质", fontsize=13)
fig.tight_layout()
out = WS / "mech_stack_patch.png"
fig.savefig(out, dpi=140)
print("saved", out)
