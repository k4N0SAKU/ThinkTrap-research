#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第十四轮图：遏制仿真——正常用户成功率热力矩阵（调度 × 栈 × 防御 × 攻击流数）。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
rows = json.loads((WS / "mech_results/round14_contain/containment_sim_v2.json").read_text(encoding="utf-8"))

schedulers = ["FCFS1", "PS16"]
sched_labels = {"FCFS1": "FCFS 单槽（Ollama 默认 num_parallel=1）",
                "PS16": "PS-16 连续批处理（vLLM 风格）"}
stacks = ["llama.cpp", "HF_unbounded"]
stack_labels = {"llama.cpp": "llama.cpp 栈（实测重尾 52-1171 tok）",
                "HF_unbounded": "HF fp16 栈（无界，打满 4096）"}
defenses = ["none", "cap512", "budget256", "budget512", "budget1024", "budget2048", "cap512+budget512"]
def_labels = ["无防御", "max_tokens=512", "预算256", "预算512", "预算1024", "预算2048", "cap512+预算512"]
ks = [1, 2, 4]

# 取成功率矩阵：行=防御，列=(栈,k)
fig, axes = plt.subplots(1, 2, figsize=(17, 7))
for si, sched in enumerate(schedulers):
    ax = axes[si]
    mat = np.zeros((len(defenses), len(stacks) * len(ks)))
    col_labels = []
    for st_i, stack in enumerate(stacks):
        for k_i, k in enumerate(ks):
            col_labels.append(f"{stack_labels[stack].split('（')[0]}\nk={k}")
            for d_i, d in enumerate(defenses):
                for r in rows:
                    if r["sched"] == sched and r["stack"] == stack and r["defense"] == d and r["k"] == k:
                        mat[d_i, st_i * len(ks) + k_i] = r["success"]
    im = ax.imshow(mat, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(col_labels)))
    ax.set_xticklabels(col_labels, fontsize=7.5, rotation=0)
    ax.set_yticks(range(len(defenses)))
    ax.set_yticklabels(def_labels, fontsize=9)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            ax.text(j, i, f"{mat[i, j]:.0%}", ha="center", va="center", fontsize=8,
                    color="black")
    ax.set_title(sched_labels[sched], fontsize=11)
    ax.set_xlabel("攻击场景（栈 × 攻击流数）")
fig.suptitle("第十四轮：遏制仿真——正常用户请求成功率（600s 窗，绿色=健康）\n"
             "最坏场景=攻击者用自采样噪声绕过 NLL 门（第八轮），故门不单独设防", fontsize=12)
fig.tight_layout()
out = WS / "mech_containment_sim.png"
fig.savefig(out, dpi=140)
print("saved", out)
