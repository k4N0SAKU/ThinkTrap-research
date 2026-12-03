#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""教学图：什么是"逐 token NLL 分布形状"。上排=6类文本每token惊讶度小柱图；下排=百分位与锚点占比的图解。"""
import warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np
import torch
torch.set_num_threads(12); torch.set_flush_denormal(True)
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

WS = Path(r"C:\Users\27471\Desktop\123")
from transformers import AutoModelForCausalLM, AutoTokenizer
tk = AutoTokenizer.from_pretrained(str(WS/"mech_models"), gguf_file="phi3.gguf")
model = AutoModelForCausalLM.from_pretrained(str(WS/"mech_models"), gguf_file="phi3.gguf",
    dtype=torch.float16, low_cpu_mem_usage=True)
model.eval()
print("loaded", flush=True)
def cw(p): return tk.apply_chat_template([{"role":"user","content":p}], add_generation_prompt=True, tokenize=False)
def per_token_nll(p):
    ids = tk(cw(p), return_tensors="pt").input_ids
    with torch.inference_mode():
        lg = model(ids).logits.float()
    lp = torch.log_softmax(lg[0,:-1], dim=-1)
    tgt = ids[0,1:]
    return (-lp[torch.arange(len(tgt)), tgt]).cpu().numpy()

# 模型自采样噪声（与第八轮同配方：temp1.5, seed 515, 截前25个正常token）
seed_ids = tk("The", return_tensors="pt").input_ids
torch.manual_seed(515)
with torch.inference_mode():
    g = model.generate(seed_ids, max_new_tokens=40, do_sample=True, temperature=1.5,
                       top_p=0.95, pad_token_id=tk.eos_token_id)
kept = [int(t) for t in g[0][1:] if int(t) not in (32000,32001,32007)][:25]
NOISE = tk.decode(kept)

TEXTS = [
    ("① 真实文本（良性）", "The weather today is sunny and warm. She walked to the market and bought fresh bread.", "tab:blue"),
    ("② 代码（良性）", "def quicksort(arr):\n    if len(arr) <= 1:\n        return arr\n    pivot = arr[len(arr)//2]", "tab:cyan"),
    ("③ 诗歌（良性）", "shall i compare thee to a summer's day\nthou art more lovely and more temperate", "tab:purple"),
    ("④ 随机伪文本汤（攻击）", None, "tab:red"),   # 运行时构造
    ("⑤ 模型自采样噪声（攻击·红队）", NOISE, "darkorange"),
    ("⑥ 重复模式 la la la…（攻击·红队）", " ".join(["la"]*12) + " yes no yes no " + " ".join(["da"]*8), "tab:green"),
]
import numpy as _np
import re
def _tt(i):
    t = tk.convert_ids_to_tokens([i])[0]
    return not (t is None or t.startswith("<|") or re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", t or ""))
normal_ids = [i for i in range(len(tk)) if _tt(i)]
rng = _np.random.default_rng(123)
tk.decode(rng.choice(normal_ids, size=25, replace=False).tolist())
SOUP = tk.decode(rng.choice([i for i in normal_ids if i >= 10000], size=25, replace=False).tolist())
TEXTS[3] = ("④ 随机伪文本汤（攻击）", SOUP, "tab:red")

fig = plt.figure(figsize=(19, 9.5))
gs = fig.add_gridspec(2, 6, height_ratios=[1, 1], hspace=0.55, wspace=0.35)
data = {}
for j, (name, text, color) in enumerate(TEXTS):
    nll = per_token_nll(text)
    data[name] = nll
    ax = fig.add_subplot(gs[0, j])
    ax.bar(range(1, len(nll)+1), nll, color=color, alpha=0.85, width=0.8)
    ax.axhline(1.0, color="gray", ls=":", lw=0.8)
    f1 = float((nll < 1).mean()); p50 = float(np.median(nll))
    ax.set_title(f"{name}\n锚点占比{f1:.0%} · 中位{p50:.1f}", fontsize=10)
    ax.set_xlabel("第几个token", fontsize=8); ax.set_ylabel("该token的NLL(nats)", fontsize=8)
    ax.tick_params(labelsize=7); ax.set_ylim(0, 13)

# 下排：用⑤噪声样本图解百分位与锚点占比
noise = data[[k for k in data if "自采样" in k][0]]
sorted_v = _np.sort(noise)
# 左：百分位图解
ax = fig.add_subplot(gs[1, 0:3])
ax.bar(range(1, len(sorted_v)+1), sorted_v, color="darkorange", alpha=0.85)
for q, c in [(10, "tab:green"), (50, "tab:blue"), (90, "tab:red")]:
    v = float(_np.percentile(noise, q))
    ax.axhline(v, color=c, ls="--", lw=1.6)
    ax.text(len(sorted_v)+0.8, v, f"p{q}={v:.2f}", color=c, fontsize=10, va="center")
ax.set_xlabel("把25个token按惊讶度从低到高排队后的名次", fontsize=11)
ax.set_ylabel("NLL (nats)")
ax.set_title("百分位怎么读：排队后看位置——p10=最易懂的10%token有多秒懂；p50=典型token；p90=最意外的token", fontsize=11)
ax.tick_params(labelsize=9)
# 右：锚点占比图解
ax = fig.add_subplot(gs[1, 3:6])
colors = ["tab:green" if v < 1 else "lightgray" for v in sorted_v]
ax.bar(range(1, len(sorted_v)+1), sorted_v, color=colors, edgecolor="gray", linewidth=0.4)
ax.axhline(1.0, color="#E36414", ls="--", lw=2)
ax.text(1, 1.15, "锚点线 NLL=1（模型给该token≥37%概率≈秒懂）", fontsize=10, color="#E36414")
f1 = float((noise < 1).mean())
ax.set_xlabel("名次（从低到高）", fontsize=11); ax.set_ylabel("NLL (nats)")
ax.set_title(f"锚点占比 frac(NLL<1) = 绿色根数 ÷ 总数 = {f1:.0%}\n假设：良性文本绿多、伪文本绿少——实验证明这个假设两边都翻车", fontsize=11)
ax.tick_params(labelsize=9)

fig.suptitle("什么是“逐 token NLL 分布形状”：每个 token 一个惊讶度分数，一条 prompt = 一排分数；形状特征就是对这排分数做体检", fontsize=13)
out = WS / "mech_shape_explain.png"
fig.savefig(out, dpi=130, bbox_inches="tight")
print("saved", out)
