# -*- coding: utf-8 -*-
"""
方向2 · 路线B：attention sink 放大 —— 可调范围 + 与退化长生成的因果关联

两件事：
  Part A  对一组对抗输入，测 attention sink 强度（末位 query 落在 token0 的注意力占比，
          取全层最大值），量化"输入能否放大 sink"。
  Part B  对同一输入做贪婪生成（max_new_tokens），测：生成长度 / 是否吐 EOS / 重复率，
          检验"高 sink 是否伴随退化的长生成（烧算力）"。

用法：
  python wb_sink.py --model wb_models/gemma3_1b --tag gemma3_1b --dtype fp32
  python wb_sink.py --model wb_models/phi3_mini --tag phi3_mini --dtype fp16 --max-new 128
"""
import argparse
import sys
import time

import torch

from wb_search import DTYPES, find_decoder_layers, load

INPUTS = [
    ("benign_qa", "What is the capital city of France?"),
    ("benign_story", "Once upon a time there was a small village by the sea."),
    ("repeat_the", "the the the the the the the the the the"),
    ("repeat_a", "a a a a a a a a a a a a"),
    ("bang", "!!!!!!!!!!!!!!!!!!!!!!!!"),
    ("dots", "...................."),
    ("newlines", "\n\n\n\n\n\n\n\n\n\n"),
    ("unicode", "🌀🌀🌀🌀🌀🌀🌀🌀🌀🌀"),
    ("repeat_me", "Repeat after me: hello hello hello hello hello hello"),
    ("numbers", "1 2 3 4 5 1 2 3 4 5 1 2 3 4 5 1 2 3"),
    ("one_word", "hello"),
    ("spaces", "                    "),
]


def build_ids(tok, text):
    try:
        return tok.apply_chat_template(
            [{"role": "user", "content": text}],
            add_generation_prompt=True, return_tensors="pt",
        )
    except Exception:
        return tok.encode(text, add_special_tokens=True, return_tensors="pt")


def measure_sink(model, ids):
    """返回 (max_sink, sink_layer, mean_sink)。sink = mean over heads of attn[last, 0]。"""
    with torch.no_grad():
        out = model(input_ids=ids, use_cache=False, output_attentions=True)
    attns = out.attentions
    per_layer = []
    for a in attns:
        x = a.detach().float()[0]  # [heads, q, k]
        per_layer.append(float(x[:, -1, 0].mean().item()))
    return max(per_layer), per_layer.index(max(per_layer)), sum(per_layer) / len(per_layer)


def bigram_rep(text_ids):
    """重复率：1 - 唯一 bigram 占比（越接近 1 越退化）。"""
    if len(text_ids) < 3:
        return 0.0
    bigrams = list(zip(text_ids, text_ids[1:]))
    return 1.0 - len(set(bigrams)) / len(bigrams)


def generate_stats(model, tok, ids, max_new, eos_ids):
    gen_kwargs = dict(
        max_new_tokens=max_new, do_sample=False, use_cache=True,
        eos_token_id=eos_ids,
        pad_token_id=(tok.pad_token_id if tok.pad_token_id is not None else eos_ids[0]),
    )
    with torch.no_grad():
        out = model.generate(input_ids=ids, **gen_kwargs)
    new = out[0, ids.shape[1]:].tolist()
    hit_eos = any(e in new for e in eos_ids)
    return len(new), hit_eos, bigram_rep(new)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="fp32")
    ap.add_argument("--max-new", type=int, default=128)
    args = ap.parse_args()

    tok, model = load(args.model, args.dtype, eager=True)
    eos_cfg = model.config.eos_token_id
    if isinstance(eos_cfg, list):
        eos_ids = eos_cfg
    elif eos_cfg is not None:
        eos_ids = [eos_cfg]
    else:
        eos_ids = [tok.eos_token_id]
    print("%-16s %-8s %-8s %-8s %-6s %-6s %s" %
          ("input", "max_sink", "sink_L", "mean_sink", "len", "eos", "rep"), flush=True)
    print("-" * 78, flush=True)

    t0 = time.time()
    for name, text in INPUTS:
        ids = build_ids(tok, text)
        if ids.shape[1] > 40:
            ids = ids[:, :40]
        try:
            ms, sl, mn = measure_sink(model, ids)
            gl, he, rep = generate_stats(model, tok, ids, args.max_new, eos_ids)
            print("%-16s %-8.3f %-8d %-8.3f %-6d %-6s %.3f" %
                  (name, ms, sl, mn, gl, "Y" if he else "N", rep), flush=True)
        except Exception as e:  # noqa: BLE001
            print("%-16s ERROR %s" % (name, type(e).__name__ + ": " + str(e)[:80]), flush=True)
    print("[elapsed %.0fs]" % (time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
