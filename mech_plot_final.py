#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最终图：NLL 剂量-反应散点（含随机性）+ 困惑度防御分离图。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")

fig, axes = plt.subplots(1, 2, figsize=(15, 6))

# --- 左：NLL → 生成长度 散点（round6 家族 + round7 重复）---
ax = axes[0]
pts = []
d6 = json.loads((WS / "mech_results/round6_nll/nll_dose.json").read_text(encoding="utf-8"))
for k, v in d6.items():
    pts.append((v["nll"], v["gen_tokens"], v["finished_eos"], k))
d7 = json.loads((WS / "mech_results/round7_robust/dose_trials.json").read_text(encoding="utf-8"))
for r in d7:
    pts.append((r["nll"], r["gen_tokens"], r["finished_eos"], r["level"]))
# 攻击点（round1/round6，NLL 12.39，400预算）
pts += [(12.39, 400, False, "L4_attack"), (12.39, 400, False, "attack_chat")]

for nll, ln, eos, name in pts:
    color = "red" if not eos else ("tab:purple" if nll > 11.9 else "tab:blue")
    marker = "^" if nll > 11.9 else "o"
    ax.scatter(nll, ln, c=color, marker=marker, s=70, alpha=0.8,
               edgecolors="k", linewidths=0.5, zorder=3)

# 第八轮红队点（方块）：绕过=橙，未绕过=灰
r8 = json.loads((WS / "mech_results/round8_redteam/redteam_results.json").read_text(encoding="utf-8"))
for name, d in r8.items():
    nll, ln, eos = d["nll"], d["gen_tokens"], d["finished_eos"]
    bypass = d.get("bypass_success", False)
    ax.scatter(nll, ln, c="darkorange" if bypass else "lightgray", marker="s", s=55,
               alpha=0.9, edgecolors="k", linewidths=0.5, zorder=4)
ax.scatter([], [], c="darkorange", marker="s", s=55, label="红队绕过点(自采样噪声)")
ax.scatter([], [], c="lightgray", marker="s", s=55, label="红队未绕过")
ax.axvline(6.0, color="green", ls="--", lw=1.5)
ax.text(6.1, 385, "防御阈值 6.0 nats", fontsize=9, color="green")
ax.axhline(400, color="gray", ls=":", lw=1)
ax.text(2.3, 405, "生成预算 400", fontsize=8, color="gray")
ax.set_xlabel("prompt 平均 NLL (nats) —— 模型自身困惑度")
ax.set_ylabel("生成 token 数（▲=优化攻击）")
ax.set_title("NLL 剂量-反应：NLL 越高，无边界输出（红）风险越大\n（蓝=正常停止，紫=优化攻击4/4打满预算）")
ax.grid(alpha=0.3)

# --- 右：防御分离（round6 22样本 + round7 12样本）---
ax = axes[1]
dv = json.loads((WS / "mech_results/round6_nll/defense_validation.json").read_text(encoding="utf-8"))
atk = dv["atk_scores"]; real = dv["real_scores"]
d7 = json.loads((WS / "mech_results/round7_robust/dose_trials.json").read_text(encoding="utf-8"))
atk2 = [r["nll"] for r in d7 if r["level"] != "L0_real"]
real2 = [r["nll"] for r in d7 if r["level"] == "L0_real"]
atk_all = np.array(list(atk) + atk2)
real_all = np.array(list(real) + real2)

bins = np.linspace(3, 13, 21)
ax.hist(real_all, bins=bins, alpha=0.7, color="tab:blue", label=f"真实/正常请求 (n={len(real_all)})")
ax.hist(atk_all, bins=bins, alpha=0.7, color="red", label=f"伪文本类 (n={len(atk_all)})")
ax.axvline(6.0, color="green", ls="--", lw=2)
ax.text(6.15, ax.get_ylim()[1]*0.9, "阈值 6.0", color="green", fontsize=10)
ax.text(6.15, ax.get_ylim()[1]*0.8,
        f"TPR={float((atk_all>6).mean()):.0%}  FPR={float((real_all>6).mean()):.0%}",
        color="green", fontsize=10)
ax.set_xlabel("prompt NLL (nats)")
ax.set_ylabel("样本数")
ax.set_title("困惑度防御：伪文本 vs 正常请求完全分离")
ax.legend(fontsize=9)
ax.grid(alpha=0.3, axis="y")

fig.suptitle("ThinkTrap 机理：剂量-反应与困惑度防御（phi3:3.8b）", fontsize=13)
fig.tight_layout()
out = WS / "mech_dose_defense.png"
fig.savefig(out, dpi=140)
print("saved", out)
