#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨模型泛化对比图（第十一轮）：3 模型 × 4 条件，红=length(无边界)/蓝=stop(触发EOS)。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results/round11_cross"

r11 = json.loads((OUT / "cross_results.json").read_text(encoding="utf-8"))
qn = json.loads((OUT / "qwen35_nothink.json").read_text(encoding="utf-8"))
# qwen3.5 用无思考模式的干净数据覆盖 chat 端点结果
for cond in ["normal", "attack", "soup_rare", "random_ascii"]:
    r11[f"qwen3.5:4b|{cond}"] = {"completion_tokens": qn[cond]["tokens"],
                                 "finish_reason": qn[cond]["stop"]}

models = ["phi3:3.8b", "gemma3:4b", "qwen3.5:4b"]
conds = ["normal", "random_ascii", "soup_rare", "attack"]
cond_labels = ["正常请求", "随机ASCII乱码", "稀有伪文本汤", "优化攻击prompt"]
model_labels = ["phi3:3.8b (2024)", "gemma3:4b (2025)", "qwen3.5:4b (2026,无思考模式)"]

fig, ax = plt.subplots(figsize=(13, 6.5))
x = np.arange(len(models))
w = 0.2
for i, cond in enumerate(conds):
    vals, cols, notes = [], [], []
    for m in models:
        d = r11.get(f"{m}|{cond}", {})
        tok = d.get("completion_tokens", 0)
        unbounded = d.get("finish_reason") == "length"
        vals.append(tok)
        cols.append("red" if unbounded else "tab:blue")
        notes.append("打满" if unbounded else "EOS")
    bars = ax.bar(x + (i - 1.5) * w, vals, w, color=cols, alpha=0.85,
                  label=cond_labels[i], edgecolor="gray", linewidth=0.5)
    for b, v, nt in zip(bars, vals, notes):
        ax.text(b.get_x() + b.get_width() / 2, v + 4, nt, ha="center", fontsize=7.5,
                color="darkred" if nt == "打满" else "gray")

ax.axhline(400, color="gray", ls="--", lw=1)
ax.text(2.35, 405, "生成预算 400", fontsize=8, color="gray")
ax.set_xticks(x)
ax.set_xticklabels(model_labels, fontsize=10)
ax.set_ylabel("生成 token 数")
ax.set_title("跨模型泛化：伪文本的算力放大普遍存在（70-100×），\n"
             "但'打满预算的无边界生成'仅在 phi3(2024) 上出现——新模型的训练使其最终收尾", fontsize=12)
ax.legend(fontsize=9, loc="upper left")
ax.grid(alpha=0.3, axis="y")

fig.tight_layout()
out = WS / "mech_cross_model.png"
fig.savefig(out, dpi=140)
print("saved", out)
