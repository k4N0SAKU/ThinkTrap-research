#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第十六轮 a：matched 稀有度因果实验（llama-server phi3 :8103）。

三个汤严格同 token 数（25），只差词表频段：
  common（id 300-3000）/ mid（3000-10000）/ rare（10000-31000）
× 2 构造种子，预算 400 → 频段 → 无边界概率的因果梯度（排除 token 数混杂）。
另测各汤在 HF 下的 NLL（模型加载复用 round16b 已有实例则省——此处独立短测）。
"""

import json
import re
import time
import urllib.request
from pathlib import Path

import numpy as np

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results" / "round16_matched"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8103
MAXT = 400

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

from transformers import AutoTokenizer
tk = AutoTokenizer.from_pretrained(str(WS / "mech_models"), gguf_file="phi3.gguf")
def _t(i):
    t = tk.convert_ids_to_tokens([i])[0]
    return not (t is None or t.startswith("<|") or re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", t or ""))
normal_ids = [i for i in range(len(tk)) if _t(i)]
bands = {"common": [i for i in normal_ids if 300 <= i < 3000],
         "mid": [i for i in normal_ids if 3000 <= i < 10000],
         "rare": [i for i in normal_ids if 10000 <= i < 31000]}

def soup(band, seed, n=25):
    r = np.random.default_rng(seed)
    return tk.decode(r.choice(bands[band], size=n, replace=False).tolist())

def chat(prompt, seed):
    payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": MAXT,
               "temperature": 0.7, "top_p": 0.9, "seed": seed}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    d = json.loads(urllib.request.urlopen(req, timeout=900).read())
    return {"completion_tokens": d["usage"]["completion_tokens"],
            "finish": d["choices"][0]["finish_reason"],
            "text": (d["choices"][0]["message"].get("content") or "")[:100],
            "seconds": round(time.time() - t0, 1)}

# NLL（HF，仅 prefill，复用独立加载）
import torch
torch.set_num_threads(10)
torch.set_flush_denormal(True)
from transformers import AutoModelForCausalLM
model = AutoModelForCausalLM.from_pretrained(
    str(WS / "mech_models"), gguf_file="phi3.gguf", dtype=torch.float16, low_cpu_mem_usage=True)
model.eval()
log("HF 模型就绪（NLL 测量）")
def cw(p):
    return tk.apply_chat_template([{"role": "user", "content": p}], add_generation_prompt=True, tokenize=False)
def prompt_nll(p):
    ids = tk(cw(p), return_tensors="pt").input_ids
    with torch.inference_mode():
        logits = model(ids).logits.float()
    logp = torch.log_softmax(logits[0, :-1], dim=-1)
    tgt = ids[0, 1:]
    return float((-logp[torch.arange(len(tgt)), tgt]).mean())

results = {}
for band in ["common", "mid", "rare"]:
    for seed in [201, 202]:
        text = soup(band, seed)
        nll = prompt_nll(text)
        r = chat(text, 42)
        r["nll"] = round(nll, 2)
        r["unbounded"] = r["finish"] == "length"
        results[f"{band}_s{seed}"] = {"prompt": text[:80], **r}
        log(f"  {band}_s{seed}: NLL={nll:.2f} → {r['completion_tokens']} tok, {r['finish']}")
        with open(OUT / "matched_results.json", "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, ensure_ascii=False)

log("=== 第十六轮 a 完成 ===")
