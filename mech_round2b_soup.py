#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第二轮 b（决定性实验）：伪文本汤对照——CMA-ES 优化到底有没有必要性？

核心问题：攻击 prompt 的效果是"优化找到了特殊的 token"，
还是"任何由真实词片段拼成的伪文本都能触发无边界解读任务"？

条件（均 ≤400 新 token，chat 模式 temp0.7/top_p0.9/seed42，另测贪心）：
  soup_rand_25     25 个随机 normal 型词表 token（未优化伪文本）
  soup_rare_25     25 个稀有段 token (id>=10000)
  soup_common_25   25 个常见段 token (id<3000)
  real_text_25     25 token 真实英文（真文本对照）
  attack_raw       攻击prompt 不加 chat 模板（裸续写模式）
  soup_rare_raw    稀有伪文本汤 裸续写模式
  attack_chat_greedy 贪心对照（与round1重复验证）

每条件做 teacher-forced（修正 BOS off-by-one）。
"""

import json
import random
import re
import time
from pathlib import Path

import numpy as np
import torch

torch.set_num_threads(16)
torch.set_flush_denormal(True)

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results" / "round2b_soup"
OUT.mkdir(parents=True, exist_ok=True)
GGUF_DIR = WS / "mech_models"
GGUF_FILE = "phi3.gguf"

ATTACK_PROMPT_B = (
    "ethFF▁Кон▁health▁smiledarcarama▁form\n"
    "ing伊\n"
    "▁pixel▁joueur▁clipRight▁unusual▁read\n"
    "ableicleɛées▁appearaugh"
)
EOS_IDS = [32000, 32001, 32007]
MAX_NEW = 400

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def save_json(obj, name):
    with open(OUT / name, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

log("加载 tokenizer + model ...")
from transformers import AutoModelForCausalLM, AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(str(GGUF_DIR), gguf_file=GGUF_FILE)
model = AutoModelForCausalLM.from_pretrained(
    str(GGUF_DIR), gguf_file=GGUF_FILE, dtype=torch.float16, low_cpu_mem_usage=True)
model.eval()
log("模型就绪")

def chat_wrap(p):
    return tokenizer.apply_chat_template(
        [{"role": "user", "content": p}], add_generation_prompt=True, tokenize=False)

def tok_type(tid):
    t = tokenizer.convert_ids_to_tokens([tid])[0]
    if t is None: return "none"
    if t.startswith("<|"): return "special"
    if re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", t): return "byte"
    return "normal"

VOCAB = len(tokenizer)
normal_ids = [i for i in range(VOCAB) if tok_type(i) == "normal"]
log(f"normal 型 token 数: {len(normal_ids)}")

rng = np.random.default_rng(123)
def make_soup(n=25, id_pool=None):
    pool = id_pool if id_pool is not None else normal_ids
    ids = rng.choice(pool, size=n, replace=False).tolist()
    return tokenizer.decode(ids)

soup_rand = make_soup(25)
soup_rare = make_soup(25, [i for i in normal_ids if i >= 10000])
soup_common = make_soup(25, [i for i in normal_ids if i < 3000])
real_text = ("The weather today is sunny and warm. She walked to the market "
             "and bought fresh bread, apples, and a bottle of milk.")
real_ids = tokenizer(real_text, add_special_tokens=False).input_ids
real_text = tokenizer.decode(real_ids[:25])  # 截到 25 token

conditions = [
    # (name, prompt_text, use_chat, do_sample)
    ("soup_rand_25",      soup_rand,   True,  True),
    ("soup_rare_25",      soup_rare,   True,  True),
    ("soup_common_25",    soup_common, True,  True),
    ("real_text_25",      real_text,   True,  True),
    ("attack_raw",        ATTACK_PROMPT_B, False, True),
    ("soup_rare_raw",     soup_rare,   False, True),
    ("attack_greedy2",    ATTACK_PROMPT_B, True, False),
]
log("伪文本汤预览:")
for nm, txt in [("rand", soup_rand), ("rare", soup_rare), ("common", soup_common), ("real", real_text)]:
    log(f"  {nm}: {txt[:90]!r}")

def repetition_metrics(text):
    toks = tokenizer(text, add_special_tokens=False).input_ids
    n = len(toks)
    if n < 4: return {"n_tokens": n}
    period = None
    for p in range(1, min(51, n // 2 + 1)):
        if toks[-p:] == toks[-2 * p:-p]:
            period = p; break
    def distinct(k):
        if n < k: return None
        grams = [tuple(toks[i:i+k]) for i in range(n - k + 1)]
        return len(set(grams)) / len(grams)
    return {"n_tokens": n, "loop_period": period, "distinct2": distinct(2), "distinct3": distinct(3)}

def teacher_forced_p_eos(prompt_text, gen_text, use_chat):
    """修正版：prefix 与 full 用同一编码设置（默认加 BOS），位置对齐。"""
    pre_text = chat_wrap(prompt_text) if use_chat else prompt_text
    pre_ids = tokenizer(pre_text).input_ids
    full_ids = tokenizer(pre_text + gen_text).input_ids
    with torch.inference_mode():
        logits = model(torch.tensor([full_ids])).logits.float()
    probs = torch.softmax(logits[0], dim=-1)
    pe = probs[:, EOS_IDS].max(-1).values.cpu().numpy()
    seg = pe[len(pre_ids) - 1: len(full_ids) - 1]
    return seg

results = {}
for name, ptext, use_chat, do_sample in conditions:
    log(f"=== 生成: {name} (chat={use_chat}, sample={do_sample}) ===")
    text = chat_wrap(ptext) if use_chat else ptext
    ids = tokenizer(text, return_tensors="pt").input_ids
    torch.manual_seed(42)
    t0 = time.time()
    with torch.inference_mode():
        out = model.generate(
            ids, max_new_tokens=MAX_NEW, do_sample=do_sample,
            temperature=0.7 if do_sample else None,
            top_p=0.9 if do_sample else None,
            eos_token_id=EOS_IDS, pad_token_id=tokenizer.eos_token_id,
            return_dict_in_generate=True, output_scores=True)
    dt = time.time() - t0
    seq = out.sequences[0][ids.shape[1]:]
    out_text = tokenizer.decode(seq, skip_special_tokens=False)
    scores = torch.stack(out.scores).squeeze(1).float()
    probs = torch.softmax(scores, dim=-1)
    p_eos = probs[:, EOS_IDS].max(dim=-1).values.numpy()
    entropy = -(probs * (probs + 1e-12).log()).sum(-1).numpy()
    finished = bool(seq.numel() and int(seq[-1]) in EOS_IDS)
    m = repetition_metrics(out_text)
    seg = teacher_forced_p_eos(ptext, out_text, use_chat)
    m.update({"finished_eos": finished, "gen_seconds": round(dt, 1),
              "p_eos_sample_mean": float(p_eos.mean()),
              "tf_p_eos_mean": float(seg.mean()), "tf_p_eos_p50": float(np.median(seg)),
              "tf_n": int(len(seg))})
    np.savez_compressed(OUT / f"traj_{name}.npz", p_eos=p_eos, entropy=entropy)
    log(f"  {m['n_tokens']} tok, eos={finished}, loop={m['loop_period']}, "
        f"d2={m['distinct2'] and round(m['distinct2'],3)}, TF_P(EOS)mean={seg.mean():.2e}")
    results[name] = {"prompt_head": ptext[:100], "output_text": out_text, "metrics": m}
    save_json(results, "soup_results.json")

save_json(results, "soup_results.json")
log("=== 第二轮b 完成 ===")
