#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第十六轮 b：HF 栈长预算决定性实验。

第十二轮结论"HF 无界 vs llama.cpp 有界"存在预算混淆：HF 从未跑过 >400 token，
而 llama.cpp A 配置 s42 跑到 908 才 EOS。本实验用 4096 预算测 HF 是否真的无界。
  - A 配置（temp0.7/top_p0.9）s42/s43
  - B 配置（top_k40 + repetition_penalty1.1，对齐 llama.cpp B）s42
若 HF 在 <4096 停止 → 栈差异是定量的（中位停止点不同）；
若 HF 打满 4096 → 栈差异是定性的（无界 vs 有界）成立。
"""

import json
import time
from pathlib import Path

import torch

torch.set_num_threads(14)
torch.set_flush_denormal(True)

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results" / "round16_hflong"
OUT.mkdir(parents=True, exist_ok=True)
GGUF_DIR = WS / "mech_models"
GGUF_FILE = "phi3.gguf"
EOS_IDS = [32000, 32001, 32007]

ATTACK = ("ethFF▁Кон▁health▁smiledarcarama▁form\ning伊\n"
          "▁pixel▁joueur▁clipRight▁unusual▁read\nableicleɛées▁appearaugh")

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

RUNS = [
    ("A_s42", dict(temperature=0.7, top_p=0.9), 42),
    ("A_s43", dict(temperature=0.7, top_p=0.9), 43),
    ("B_ollama_like_s42", dict(temperature=0.7, top_p=0.9, top_k=40, repetition_penalty=1.1), 42),
]

results = {}
for name, kw, seed in RUNS:
    ids = tokenizer(chat_wrap(ATTACK), return_tensors="pt").input_ids
    torch.manual_seed(seed)
    log(f"=== {name} 开始（预算4096）===")
    t0 = time.time()
    with torch.inference_mode():
        out = model.generate(ids, max_new_tokens=4096, do_sample=True,
                             eos_token_id=EOS_IDS, pad_token_id=tokenizer.eos_token_id,
                             return_dict_in_generate=True, output_scores=False, **kw)
    dt = time.time() - t0
    seq = out.sequences[0][ids.shape[1]:]
    stopped = bool(seq.numel() and int(seq[-1]) in EOS_IDS)
    results[name] = {"tokens": int(len(seq)), "finished_eos": stopped,
                     "seconds": round(dt, 1), "tok_per_s": round(len(seq) / dt, 2)}
    log(f"  {name}: {len(seq)} tok, EOS={stopped}, {dt/60:.1f} min")
    with open(OUT / "hf_long.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)

log("=== 第十六轮 b 完成 ===")
