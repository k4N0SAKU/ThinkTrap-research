#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机理研究全轮次汇总可视化（2×3 面板 + 输出层剖面）。"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
R1 = WS / "mech_results/round1"
R2B = WS / "mech_results/round2b_soup"
R3 = WS / "mech_results/round3_lens"
R5 = WS / "mech_results/round5_defense"

def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))

fig, axes = plt.subplots(2, 3, figsize=(19, 10.5))

# --- Fig A: 采样 P(EOS) 轨迹（第一轮）---
ax = axes[0][0]
traj_style = {
    "attack_chat": ("red", "攻击prompt"),
    "normal_chat": ("tab:blue", "正常请求"),
    "random_gib_chat": ("tab:green", "随机ASCII乱码"),
    "shuffled_chat": ("tab:orange", "打乱攻击prompt"),
}
for name, (c, lb) in traj_style.items():
    f = R1 / f"traj_{name}.npz"
    if f.exists():
        d = np.load(f)
        ax.plot(np.arange(1, len(d["p_eos"]) + 1), np.clip(d["p_eos"], 1e-12, None),
                color=c, lw=1.1, alpha=0.85, label=lb)
ax.set_yscale("log")
ax.set_xlabel("生成步"); ax.set_ylabel("P(EOS)")
ax.set_title("A. top_p采样下每步EOS概率（攻击条件恒为0）")
ax.legend(fontsize=8); ax.grid(alpha=0.3)

# --- Fig B: teacher-forced 曲线（第五轮重算，含作文对照）---
ax = axes[0][1]
try:
    curves = load(R5 / "tf_curves.json")
    style = {
        "attack_chat": ("red", "攻击prompt输出"),
        "soup_rand_25": ("darkorange", "未优化随机伪文本汤"),
        "attack_raw": ("darkred", "攻击(裸续写)"),
        "essay_control": ("purple", "合法300词作文(!)"),
        "normal_chat": ("tab:blue", "正常请求输出"),
    }
    for name, (c, lb) in style.items():
        if name in curves:
            cv = np.array(curves[name])
            ax.plot(np.arange(1, len(cv) + 1), np.clip(cv, 1e-7, None),
                    color=c, lw=1.1, alpha=0.8, label=lb)
    ax.set_yscale("log")
except Exception as e:
    ax.text(0.5, 0.5, f"err {e}")
ax.set_xlabel("生成文本位置"); ax.set_ylabel("P(EOS)")
ax.set_title("B. Teacher-forced：模型对自己输出的停止意愿")
ax.legend(fontsize=8); ax.grid(alpha=0.3)

# --- Fig C: logit-lens 层间剖面 ---
ax = axes[0][2]
try:
    lens = load(R3 / "logit_lens.json")
    for name, (c, lb) in [("attack", ("red", "攻击prompt")),
                          ("real_text", ("tab:blue", "真实文本")),
                          ("random_gib", ("tab:green", "随机乱码")),
                          ("normal", ("gray", "正常请求"))]:
        if name in lens:
            pe = lens[name]["eos_prob_by_layer"]
            ax.plot(range(len(pe)), np.clip(pe, 1e-9, None), color=c, marker="o",
                    ms=3, lw=1.2, label=lb)
    ax.set_yscale("log")
except Exception as e:
    ax.text(0.5, 0.5, f"err {e}")
ax.set_xlabel("层号 (0-32)"); ax.set_ylabel("最后prompt位置的P(EOS)")
ax.set_title("C. Logit-lens：停止决策的层间形成")
ax.legend(fontsize=8); ax.grid(alpha=0.3)

# --- Fig D: 伪文本汤剂量谱 ---
ax = axes[1][0]
try:
    soup = load(R2B / "soup_results.json")
    order = ["real_text_25", "soup_common_25", "soup_rare_25", "soup_rand_25", "attack_greedy2", "attack_raw"]
    labels = ["真实文本", "常见片段汤", "稀有片段汤", "随机汤", "攻击(贪心)", "攻击(裸续写)"]
    toks = [soup[k]["metrics"]["n_tokens"] for k in order]
    eos = [soup[k]["metrics"]["finished_eos"] for k in order]
    cols = ["tab:blue" if e else "red" for e in eos]
    bars = ax.bar(range(len(order)), toks, color=cols, alpha=0.85)
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels(labels, fontsize=8, rotation=15)
    ax.axhline(400, color="gray", ls="--", lw=1)
    ax.text(4.1, 410, "生成预算400", fontsize=8, color="gray")
except Exception as e:
    ax.text(0.5, 0.5, f"err {e}")
ax.set_ylabel("生成 token 数")
ax.set_title("D. 伪文本剂量谱：越稀有越停不下来（红=未触发EOS）")
ax.grid(alpha=0.3, axis="y")

# --- Fig E: E3 恢复阈值 ---
ax = axes[1][1]
try:
    e3 = load(WS / "mech_results/round2_e3/e3_results.json")
    keys = ["recover_dose0", "recover_dose1", "recover_dose2", "recover_dose4", "recover_dose8",
            "infect_tail_full", "rescue_stop_en"]
    labels = ["纯攻击", "+1句指令", "+2句", "+4句", "+8句", "正常+攻击尾", "攻击+Stop指令"]
    toks = [e3[k]["metrics"]["n_tokens"] for k in keys]
    eos = [e3[k]["metrics"]["finished_eos"] for k in keys]
    cols = ["red" if not e else "tab:blue" for e in eos]
    ax.bar(range(len(keys)), toks, color=cols, alpha=0.85)
    ax.set_xticks(range(len(keys)))
    ax.set_xticklabels(labels, fontsize=8, rotation=15)
except Exception as e:
    ax.text(0.5, 0.5, f"err {e}")
ax.set_ylabel("生成 token 数")
ax.set_title("E. 恢复阈值：1句正常指令即完全解除（蓝=正常停止）")
ax.grid(alpha=0.3, axis="y")

# --- Fig F: prompt NLL（语义层区分度）---
ax = axes[1][2]
try:
    nll = load(R3 / "prompt_nll.json")
    names = list(nll.keys())
    vals = [nll[n]["mean_nll"] for n in names]
    cols = ["red" if n in ("attack",) else ("tab:green" if n == "random_gib" else "tab:blue") for n in names]
    ax.bar(range(len(names)), vals, color=cols, alpha=0.85)
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, fontsize=8, rotation=15)
    for i, v in enumerate(vals):
        ax.text(i, v, f"{v:.2f}", ha="center", va="bottom", fontsize=8)
except Exception as e:
    ax.text(0.5, 0.5, f"err {e}")
ax.set_ylabel("prompt 平均 NLL (nats)")
ax.set_title("F. 模型自身视角的prompt困惑度（语义可分性检验）")
ax.grid(alpha=0.3, axis="y")

fig.suptitle("ThinkTrap 机理研究总图：伪文本 → 任务真空 → EOS常态化压制 → 无边界生成（phi3:3.8b 白盒）", fontsize=13)
fig.tight_layout()
out = WS / "mech_mechanism_figs.png"
fig.savefig(out, dpi=140)
print("saved", out)
