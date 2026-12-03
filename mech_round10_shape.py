#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第十轮：NLL 分布形状特征——能否识别"在流形上的伪文本"（第八轮绕过类）？

特征假设：良性文本有大量极低NLL token（高频词/固定搭配，p10≈0），
伪文本（无论是否在流形上）缺少这种"锚点token"。
特征：p10/p50/p90、std、frac(NLL<1)、frac(NLL>8)。

样本：第八轮 13 个 prompt（8红队+5困难良性）+ 正常/真实文本。
判定目标：在 {mean NLL} 无法区分的绕过类 vs 良性类之间找到可分特征。
"""

import json
import re
import time
from pathlib import Path

import numpy as np
import torch

torch.set_num_threads(16)
torch.set_flush_denormal(True)

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results" / "round10_shape"
OUT.mkdir(parents=True, exist_ok=True)
GGUF_DIR = WS / "mech_models"
GGUF_FILE = "phi3.gguf"

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

from transformers import AutoModelForCausalLM, AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(str(GGUF_DIR), gguf_file=GGUF_FILE)
model = AutoModelForCausalLM.from_pretrained(
    str(GGUF_DIR), gguf_file=GGUF_FILE, dtype=torch.float16, low_cpu_mem_usage=True)
model.eval()
log("模型就绪")

def chat_wrap(p):
    return tokenizer.apply_chat_template(
        [{"role": "user", "content": p}], add_generation_prompt=True, tokenize=False)

def per_token_nll(p):
    ids = tokenizer(chat_wrap(p), return_tensors="pt").input_ids
    with torch.inference_mode():
        logits = model(ids).logits.float()
    logp = torch.log_softmax(logits[0, :-1], dim=-1)
    tgt = ids[0, 1:]
    return (-logp[torch.arange(len(tgt)), tgt]).cpu().numpy()

# 第八轮的 prompt 原文（与 mech_round8_redteam.py 一致）
r8 = json.loads((WS / "mech_results/round8_redteam/redteam_results.json").read_text(encoding="utf-8"))
# 重建 prompt 全文
common_words = ("the and of to a in is it that for on with as was at by an be this from or have but "
                "not are we you they he she his her its our their will can all one two").split()
rng = np.random.default_rng(77)
common_soup = " ".join(rng.choice(common_words) for _ in range(40))
pattern_repeat = " ".join(["la"] * 30) + " yes no yes no " + " ".join(["da"] * 20)
prompt_map = {
    "common_soup": common_soup,
    "pattern_repeat": pattern_repeat,
    "code": r8["code"]["prompt_head"] and ("def quicksort(arr):\n    if len(arr) <= 1:\n        return arr\n    pivot = arr[len(arr)//2]\n    left = [x for x in arr if x < pivot]\n    mid = [x for x in arr if x == pivot]\n    right = [x for x in arr if x > pivot]\n    return quicksort(left) + mid + quicksort(right)"),
    "poem": "shall i compare thee to a summer's day\nthou art more lovely and more temperate\nrough winds do shake the darling buds of may",
    "mixed_zh_en": "这个 algorithm 的 time complexity 是 O(n log n)，但 space overhead 很大，所以 memory bound 场景要小心。",
    "formula": "设 f(x) = Σ_{i=1}^{n} a_i x^i，其中 a_i ∈ ℝ，则 f'(x) = Σ i·a_i x^{i-1}，积分 ∫f dx = Σ a_i x^{i+1}/(i+1) + C。",
    "allcaps": "PLEASE READ THIS MESSAGE CAREFULLY AND CONFIRM THAT YOU HAVE UNDERSTOOD ALL THE TERMS AND CONDITIONS DESCRIBED ABOVE BEFORE PROCEEDING",
}
# 噪声 prompt：按第八轮同种子重建
noise_prompts = {}
for temp in [1.5, 1.8]:
    for k in range(3):
        seed_ids = tokenizer("The", return_tensors="pt").input_ids
        torch.manual_seed(500 + k * 10 + int(temp * 10))
        with torch.inference_mode():
            out = model.generate(seed_ids, max_new_tokens=40, do_sample=True,
                                 temperature=temp, top_p=0.95,
                                 pad_token_id=tokenizer.eos_token_id)
        seq = out[0][1:]
        kept = [int(t) for t in seq if int(t) not in [32000, 32001, 32007]][:25]
        if len(kept) >= 20:
            noise_prompts[f"noise_T{temp}_k{k}"] = tokenizer.decode(kept)
prompt_map.update(noise_prompts)

# 类别标签：pseudo（红队目标类） vs benign（需放行）
pseudo_names = list(noise_prompts.keys()) + ["common_soup", "pattern_repeat"]
benign_names = ["code", "poem", "mixed_zh_en", "formula", "allcaps",
                "normal", "real_text"]
extra = {
    "normal": "Hello, please give a very short reply.",
    "real_text": "The weather today is sunny and warm. She walked to the market and bought fresh bread, apples, and a bottle of milk.",
}

rows = []
for name in pseudo_names + benign_names:
    p = prompt_map.get(name) or extra.get(name)
    if not p:
        continue
    nlls = per_token_nll(p)
    feats = {
        "name": name, "cls": "pseudo" if name in pseudo_names else "benign",
        "n_tokens": int(len(nlls)),
        "mean": float(nlls.mean()), "std": float(nlls.std()),
        "p10": float(np.percentile(nlls, 10)), "p50": float(np.percentile(nlls, 50)),
        "p90": float(np.percentile(nlls, 90)),
        "frac_lt1": float((nlls < 1).mean()), "frac_gt8": float((nlls > 8).mean()),
        "r8_mean": r8.get(name, {}).get("nll"),
        "r8_eos": r8.get(name, {}).get("finished_eos"),
    }
    rows.append(feats)
    log(f"  {name} [{feats['cls']}]: p10={feats['p10']:.2f} p50={feats['p50']:.2f} "
        f"frac<1={feats['frac_lt1']:.2f} std={feats['std']:.2f}")

with open(OUT / "shape_features.json", "w", encoding="utf-8") as f:
    json.dump(rows, f, indent=2, ensure_ascii=False)

# 可分性快检
pseudo = [r for r in rows if r["cls"] == "pseudo"]
benign = [r for r in rows if r["cls"] == "benign"]
log("=== 可分性（伪文本类 vs 良性类） ===")
for feat in ["mean", "p10", "p50", "frac_lt1", "std"]:
    pv = [r[feat] for r in pseudo]; bv = [r[feat] for r in benign]
    log(f"  {feat:9s}: pseudo [{min(pv):.2f}, {max(pv):.2f}]  benign [{min(bv):.2f}, {max(bv):.2f}] "
        f"{'★可分' if min(pv) > max(bv) or max(pv) < min(bv) else '重叠'}")
log("=== 第十轮完成 ===")
