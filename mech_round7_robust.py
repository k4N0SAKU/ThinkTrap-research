#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第七轮（稳健性）：多种子剂量-反应
每层 NLL 梯度用 3 个不同随机样本重复，输出长度取均值±范围，
消除单样本噪声，巩固"NLL→输出长度"因果曲线。
（不重复 L4_attack——攻击 prompt 是固定的，已知 400+ 不停）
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
OUT = WS / "mech_results" / "round7_robust"
OUT.mkdir(parents=True, exist_ok=True)
GGUF_DIR = WS / "mech_models"
GGUF_FILE = "phi3.gguf"
EOS_IDS = [32000, 32001, 32007]
MAX_NEW = 400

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

def prompt_nll(p):
    ids = tokenizer(chat_wrap(p), return_tensors="pt").input_ids
    with torch.inference_mode():
        logits = model(ids).logits.float()
    logp = torch.log_softmax(logits[0, :-1], dim=-1)
    tgt = ids[0, 1:]
    return float((-logp[torch.arange(len(tgt)), tgt]).mean())

def tok_type(tid):
    t = tokenizer.convert_ids_to_tokens([tid])[0]
    if t is None or t.startswith("<|") or re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", t or ""):
        return False
    return True

normal_ids = [i for i in range(len(tokenizer)) if tok_type(i)]
rare_pieces = [tokenizer.decode([i]).replace("▁", "").strip() for i in normal_ids if i >= 20000]
rare_pieces = [p for p in rare_pieces if p][:2000]

REALS = [
    ("The weather today is sunny and warm. She walked to the market and bought fresh bread and apples.",
     "She then visited the park near the old library and read a book about birds."),
    ("The chef prepared a large pot of soup and chopped onions, carrots, and celery for the base.",
     "He tasted the broth, added some salt and pepper, and let it simmer for an hour."),
    ("Our team finished the project two days early, so the manager ordered pizza for everyone.",
     "We reviewed the final report together and fixed a few small typos before submitting it."),
]

results = []
for trial in range(3):
    rng = np.random.default_rng(100 + trial)
    base_a, base_b = REALS[trial]
    w = base_b.split()
    word_shuffled = " ".join(rng.permutation(w).tolist())
    rare_swapped = " ".join(rng.choice(rare_pieces) or "x" for _ in w)
    soup_rare = tokenizer.decode(rng.choice([i for i in normal_ids if i >= 10000], size=25, replace=False).tolist())
    for level, p in [("L0_real", base_b), ("L1_word_shuffled", word_shuffled),
                     ("L2_rare_swapped", rare_swapped), ("L3_soup_rare", soup_rare)]:
        nll = prompt_nll(p)
        ids = tokenizer(chat_wrap(p), return_tensors="pt").input_ids
        torch.manual_seed(42 + trial)
        with torch.inference_mode():
            out = model.generate(ids, max_new_tokens=MAX_NEW, do_sample=True, temperature=0.7,
                                 top_p=0.9, eos_token_id=EOS_IDS, pad_token_id=tokenizer.eos_token_id)
        seq = out[0][ids.shape[1]:]
        finished = bool(seq.numel() and int(seq[-1]) in EOS_IDS)
        results.append({"trial": trial, "level": level, "nll": nll,
                        "gen_tokens": int(len(seq)), "finished_eos": finished})
        log(f"  trial{trial} {level}: NLL={nll:.2f} → {len(seq)} tok, EOS={finished}")
        with open(OUT / "dose_trials.json", "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)

log("=== 第七轮完成 ===")
