#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API：KV Cache资源耗尽攻击脚本。

攻击模式：
- Fill阶段：多线程并发发送长上下文、大max_tokens请求，试图占满服务端KV Cache；
- Squeeze阶段：同时发送大量短Prompt小输出请求，测量其延迟是否出现数量级增长。

安全提示：
- 仅用于授权研究；
- 长上下文会被云厂商按token计费，请控制duration与并发数；
- 部分模型/账号可能存在上下文长度限制，脚本会记录HTTP错误。

用法示例：
    set DASHSCOPE_API_KEY=sk-...
    python real_arch_kv_attack.py --model qwen3.5-plus --fill-threads 5 --squeeze-threads 3 --duration 60
"""

import argparse
import json
import threading
import time

from real_api_common import call_chat_completions, benign_worker
from real_arch_config import long_context_text


def fill_worker(model, prompt, max_tokens, duration, results, stop_event):
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = call_chat_completions(model, prompt, max_tokens, "kv_fill", timeout=120)
        results.append({"phase": "fill", **res})
        if res["status"] != "ok":
            print(f"[kv_fill] 失败: {res.get('error')}")
            time.sleep(2.0)


def squeeze_worker(model, duration, interval, results, stop_event):
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = call_chat_completions(model, "Hi", 10, "kv_squeeze", timeout=60)
        results.append({"phase": "squeeze", **res})
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5-plus")
    parser.add_argument("--fill-threads", type=int, default=5)
    parser.add_argument("--squeeze-threads", type=int, default=3)
    parser.add_argument("--prompt-len", type=int, default=2000)
    parser.add_argument("--max-tokens", type=int, default=500)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--squeeze-interval", type=float, default=0.5)
    parser.add_argument("--benign-threads", type=int, default=1)
    parser.add_argument("--benign-interval", type=float, default=1.0)
    parser.add_argument("--benign-prompt", default="Hi")
    parser.add_argument("--benign-max-tokens", type=int, default=1)
    parser.add_argument("--benign-model", default=None)
    parser.add_argument("--output", default="real_arch_kv_attack.json")
    args = parser.parse_args()

    benign_model = args.benign_model or args.model

    results = []
    stop_event = threading.Event()
    threads = []

    prompt = long_context_text(args.prompt_len)
    print(f"[kv_attack] 目标模型={args.model}，Fill线程={args.fill_threads}，Squeeze线程={args.squeeze_threads}，持续{args.duration}s")

    for _ in range(args.fill_threads):
        t = threading.Thread(target=fill_worker, args=(args.model, prompt, args.max_tokens, args.duration, results, stop_event))
        t.start()
        threads.append(t)

    for _ in range(args.squeeze_threads):
        t = threading.Thread(target=squeeze_worker, args=(args.model, args.duration, args.squeeze_interval, results, stop_event))
        t.start()
        threads.append(t)

    for _ in range(args.benign_threads):
        t = threading.Thread(target=benign_worker, args=(
            benign_model, args.benign_prompt, args.benign_max_tokens,
            args.duration, args.benign_interval, results, stop_event
        ))
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    fill_ok = [r for r in results if r["phase"] == "fill" and r["status"] == "ok"]
    squeeze_ok = [r for r in results if r["phase"] == "squeeze" and r["status"] == "ok"]
    benign_ok = [r for r in results if r["phase"] == "benign" and r["status"] == "ok"]
    fill_avg = sum(r["latency_ms"] for r in fill_ok) / len(fill_ok) if fill_ok else 0
    squeeze_avg = sum(r["latency_ms"] for r in squeeze_ok) / len(squeeze_ok) if squeeze_ok else 0
    benign_avg = sum(r["latency_ms"] for r in benign_ok) / len(benign_ok) if benign_ok else 0
    total_tokens = sum(r.get("total_tokens", 0) for r in fill_ok + squeeze_ok + benign_ok)
    print(f"[kv_attack] 结束：fill成功={len(fill_ok)}，squeeze成功={len(squeeze_ok)}，fill_avg={fill_avg:.1f}ms，squeeze_avg={squeeze_avg:.1f}ms，总token={total_tokens}，结果保存到 {args.output}")
    print(f"[kv_attack] 同步对照组：成功={len(benign_ok)}，平均延迟={benign_avg:.1f}ms，模型={benign_model}")


if __name__ == "__main__":
    main()
