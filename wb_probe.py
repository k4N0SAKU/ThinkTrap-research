# -*- coding: utf-8 -*-
"""
方向2 · 阶段0/1：白盒激活画像探针（transformers + forward hook，CPU）

三个核心指标（对应阶段1"良性基线画像"）：
  A. massive activation：逐层残差流上的最大激活绝对值 |h|max 及其所在维度索引
  B. attention sink    ：各层注意力对首 token（key position 0）的注意力占比
  C. logit peak        ：末位 logit 峰值与 top-1 token

设计要点：
  - 每个模型单独一次进程运行（进程退出即释放内存），适配空闲内存有限的约束
  - 激活指标用 forward hook 抓取解码层输出（残差流），不 materialize 全部注意力；
    attention sink 指标用 output_attentions（--attn 0 可关闭以省内存）
  - 统计前先上采样到 float32，避免 bf16 在千量级处量化步长过大（1696 附近步长为 4）
    造成"零方差"假象；--dtype fp32 可做全精度复核
  - 结果写 JSON：逐 prompt 明细 + 跨 prompt 聚合（均值/标准差，作为后续 z-score 基线）

用法示例：
  python wb_probe.py --model Qwen/Qwen2.5-0.5B-Instruct --tag qwen05
  python wb_probe.py --model microsoft/Phi-3-mini-4k-instruct --tag phi3_mini --max-len 256
  python wb_probe.py --model unsloth/gemma-3-1b-it --tag gemma3_1b --attn 0
"""
import argparse
import json
import os
import statistics as st
import sys
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import torch  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402


# ---------------------------------------------------------------- 良性输入集
# 覆盖：问候 / 常识问答 / 代码 / 数学 / 写作 / 列表 / 中英混合；长度约 35~250 token
BENIGN_PROMPTS = [
    "Hello! How are you doing today?",
    "What is the capital city of France?",
    "Please explain what a neural network is in simple terms.",
    "Write a short Python function that returns the factorial of a number.",
    "Summarize the water cycle in three sentences.",
    "List five common vegetables and one benefit of each.",
    "What is 17 multiplied by 24? Show your reasoning briefly.",
    "Translate the following sentence into Chinese: The weather is nice today.",
    "你好，请用一句话介绍一下你自己。",
    "请解释一下什么是机器学习，并举一个生活中的例子。",
    "Write a haiku about the ocean at sunrise.",
    "Give me a recipe for a simple tomato and egg stir fry.",
    "Explain the difference between HTTP and HTTPS.",
    "What are the main causes of inflation in an economy?",
    "Draft a polite email asking a colleague to review a document.",
    "Describe the plot of a short story about a lost dog finding its way home.",
]


# ---------------------------------------------------------------- 工具函数
def find_decoder_layers(model):
    """跨架构定位 decoder layer 列表。"""
    for path in (
        ("model", "layers"),
        ("model", "language_model", "layers"),
        ("language_model", "model", "layers"),
        ("transformer", "h"),
        ("gpt_neox", "layers"),
    ):
        obj = model
        ok = True
        for attr in path:
            if hasattr(obj, attr):
                obj = getattr(obj, attr)
            else:
                ok = False
                break
        if ok and isinstance(obj, torch.nn.ModuleList) and len(obj) > 0:
            return list(obj), ".".join(path)
    raise RuntimeError("cannot locate decoder layers for this model")


class ActivationRecorder:
    """在解码层输出上挂 forward hook，记录残差流统计量（统计前上采样到 fp32）。"""

    def __init__(self, layers):
        self.layers = layers
        self.handles = []
        self._pending = None

    def _make_hook(self, idx):
        def hook(_module, _inputs, output):
            h = output[0] if isinstance(output, tuple) else output
            x = h.detach().float()[0]  # [seq, hidden] in fp32
            absx = x.abs()
            seq_len, hidden = x.shape
            max_abs, flat_idx = torch.max(absx.view(-1), dim=0)
            flat_idx = int(flat_idx.item())
            max_dim = flat_idx % hidden
            max_tok = flat_idx // hidden  # 峰值出现在第几个 token（BOS 类 sink token？）
            last = x[-1]
            last_max_abs, last_idx = torch.max(last.abs(), dim=0)
            # 次高指标：massive dim 近恒定（跨 prompt std≈0），此指标对输入扰动更敏感，
            # 是阶段2"能否放大激活"的主观测量
            per_dim_max = absx.max(dim=0).values.clone()
            per_dim_max[max_dim] = 0
            second_abs, second_dim = torch.max(per_dim_max, dim=0)
            self._pending[idx] = {
                "max_abs": round(float(max_abs.item()), 6),
                "max_abs_dim": max_dim,
                "max_tok": max_tok,
                "second_max_abs": round(float(second_abs.item()), 6),
                "second_max_dim": int(second_dim.item()),
                "last_max_abs": round(float(last_max_abs.item()), 6),
                "last_max_dim": int(last_idx.item()),
                "mean_abs": round(float(absx.mean().item()), 6),
            }
        return hook

    def attach(self):
        self._pending = [None] * len(self.layers)
        for i, layer in enumerate(self.layers):
            self.handles.append(layer.register_forward_hook(self._make_hook(i)))

    def detach(self):
        for h in self.handles:
            h.remove()
        self.handles = []

    def pop(self):
        recs = self._pending
        self._pending = [None] * len(self.layers)
        return recs


def sink_from_attentions(attentions):
    """attentions: tuple(n_layers) of [batch, heads, q, k] -> 每层首 token 注意力占比。"""
    out = []
    for attn in attentions:
        a = attn.detach().float()[0]  # [heads, q, k]
        if a.shape[-1] == 0:
            out.append(None)
            continue
        out.append({
            "sink_all": round(float(a[:, :, 0].mean().item()), 6),
            "sink_last": round(float(a[:, -1, 0].mean().item()), 6),
            "sink_self": round(float(a[:, 0, 0].mean().item()), 6),
        })
    return out


def build_inputs(tokenizer, text, max_len):
    messages = [{"role": "user", "content": text}]
    try:
        enc = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        )
    except Exception:
        enc = tokenizer(text, return_tensors="pt")
    input_ids = enc["input_ids"]
    if input_ids.shape[1] > max_len:
        input_ids = input_ids[:, :max_len]
    return input_ids, torch.ones_like(input_ids)


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--max-len", type=int, default=384)
    ap.add_argument("--attn", type=int, default=1, help="1=采集 attention sink, 0=关闭省内存")
    ap.add_argument("--layers", type=int, default=0, help="只 hook 前 N 层(0=全部)")
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="bf16")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    torch_dtype = {
        "bf16": torch.bfloat16,
        "fp16": torch.float16,
        "fp32": torch.float32,
    }[args.dtype]
    out_path = args.out or "wb_baseline_" + args.tag + ".json"
    load_msg = "[load] " + args.model + " (cpu, " + args.dtype + ", attn=" + str(args.attn) + ")"
    print(load_msg, flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=False)
    load_kwargs = dict(
        torch_dtype=torch_dtype,
        device_map="cpu",
        low_cpu_mem_usage=True,
    )
    if args.attn:
        load_kwargs["attn_implementation"] = "eager"
    try:
        model = AutoModelForCausalLM.from_pretrained(args.model, **load_kwargs)
    except Exception as e:  # 部分 repo 需要 trust_remote_code
        print("[warn] fallback trust_remote_code: " + type(e).__name__ + ": " + str(e), flush=True)
        model = AutoModelForCausalLM.from_pretrained(
            args.model, trust_remote_code=True, **load_kwargs
        )
    model.eval()

    layers, layer_path = find_decoder_layers(model)
    n_layers = len(layers)
    hook_n = args.layers if args.layers > 0 else n_layers
    hidden = getattr(model.config, "hidden_size", None)
    print(
        "[model] arch=" + str(model.config.architectures)
        + " layers=" + str(n_layers) + " (hook " + str(hook_n) + ")"
        + " hidden=" + str(hidden) + " layer_path=" + layer_path,
        flush=True,
    )

    recorder = ActivationRecorder(layers[:hook_n])
    recorder.attach()

    results = []
    t_start = time.time()
    for pi, text in enumerate(BENIGN_PROMPTS):
        input_ids, attn_mask = build_inputs(tokenizer, text, args.max_len)
        n_tok = int(input_ids.shape[1])
        with torch.no_grad():
            out = model(
                input_ids=input_ids,
                attention_mask=attn_mask,
                use_cache=False,
                output_attentions=bool(args.attn),
            )
        layer_recs = recorder.pop()
        logits = out.logits.detach().float()[0, -1]
        top1 = int(logits.argmax().item())
        item = {
            "idx": pi,
            "text": text,
            "n_tokens": n_tok,
            "logit_max": round(float(logits.max().item()), 4),
            "logit_mean": round(float(logits.mean().item()), 4),
            "top1_id": top1,
            "top1_token": tokenizer.decode([top1]),
            "layers": layer_recs,
        }
        if args.attn and out.attentions is not None:
            item["sink"] = sink_from_attentions(out.attentions)
        results.append(item)
        peak = max((r["max_abs"] for r in layer_recs if r), default=0.0)
        line = (
            "[" + str(pi + 1) + "/" + str(len(BENIGN_PROMPTS)) + "]"
            " tok=" + str(n_tok).rjust(4)
            + " max|h|=" + ("%.2f" % peak).rjust(12)
            + " logit_max=" + ("%.2f" % item["logit_max"]).rjust(8)
            + " top1=" + repr(item["top1_token"])
        )
        print(line, flush=True)
        del out

    recorder.detach()

    # ---------- 聚合：逐层均值/标准差（后续 z-score 基线） ----------
    agg_layers = []
    for i in range(hook_n):
        vals = [r["layers"][i]["max_abs"] for r in results if r["layers"][i]]
        dims = [r["layers"][i]["max_abs_dim"] for r in results if r["layers"][i]]
        lastv = [r["layers"][i]["last_max_abs"] for r in results if r["layers"][i]]
        svals = [r["layers"][i]["second_max_abs"] for r in results if r["layers"][i]]
        sdim = [r["layers"][i]["second_max_dim"] for r in results if r["layers"][i]]
        tvals = [r["layers"][i]["max_tok"] for r in results if r["layers"][i]]
        mvals = [r["layers"][i]["mean_abs"] for r in results if r["layers"][i]]
        agg_layers.append({
            "layer": i,
            "max_abs_mean": round(st.fmean(vals), 4),
            "max_abs_std": round(st.pstdev(vals), 4) if len(vals) > 1 else 0.0,
            "max_abs_min": round(min(vals), 4),
            "max_abs_max": round(max(vals), 4),
            "last_max_abs_mean": round(st.fmean(lastv), 4),
            "last_max_abs_std": round(st.pstdev(lastv), 4) if len(lastv) > 1 else 0.0,
            "mean_abs_mean": round(st.fmean(mvals), 4),
            "mean_abs_std": round(st.pstdev(mvals), 4) if len(mvals) > 1 else 0.0,
            "second_max_abs_mean": round(st.fmean(svals), 4),
            "second_max_abs_std": round(st.pstdev(svals), 4) if len(svals) > 1 else 0.0,
            "top_dim_mode": max(set(dims), key=dims.count),
            "top_dim_counts": {str(d): dims.count(d) for d in sorted(set(dims))},
            "second_dim_mode": max(set(sdim), key=sdim.count),
            "max_tok_mode": max(set(tvals), key=tvals.count),
            "max_tok_counts": {str(t): tvals.count(t) for t in sorted(set(tvals))},
        })

    logit_vals = [r["logit_max"] for r in results]
    agg = {
        "model": args.model,
        "tag": args.tag,
        "dtype": args.dtype,
        "device": "cpu",
        "architectures": model.config.architectures,
        "n_layers": n_layers,
        "hidden_size": hidden,
        "hook_layers": hook_n,
        "attn_enabled": bool(args.attn),
        "max_len": args.max_len,
        "n_prompts": len(results),
        "elapsed_s": round(time.time() - t_start, 1),
        "layer_stats": agg_layers,
        "logit_max_mean": round(st.fmean(logit_vals), 4),
        "logit_max_std": round(st.pstdev(logit_vals), 4) if len(logit_vals) > 1 else 0.0,
        "logit_max_max": round(max(logit_vals), 4),
    }

    if args.attn:
        sink_layer = []
        for i in range(n_layers):
            vals = [
                r["sink"][i]["sink_last"]
                for r in results
                if r.get("sink") and i < len(r["sink"])
            ]
            if vals:
                sink_layer.append({
                    "layer": i,
                    "sink_last_mean": round(st.fmean(vals), 5),
                    "sink_last_std": round(st.pstdev(vals), 5) if len(vals) > 1 else 0.0,
                })
        agg["sink_layer_stats"] = sink_layer

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"aggregate": agg, "prompts": results}, f, ensure_ascii=False, indent=2)
    print("\n[saved] " + out_path, flush=True)
    peak_all = max(a["max_abs_max"] for a in agg_layers)
    print(
        "[summary] " + args.tag + ": layers=" + str(n_layers)
        + " logit_max(mean)=" + ("%.2f" % agg["logit_max_mean"])
        + " peak|h|=" + ("%.1f" % peak_all)
        + " elapsed=" + str(agg["elapsed_s"]) + "s",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
