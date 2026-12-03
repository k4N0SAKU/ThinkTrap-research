#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API：并发状态复用干扰攻击脚本。

攻击模式：
- 前缀共享干扰：并发发送多个拥有长公共前缀、但结尾不同的请求，测试前缀缓存/连续批处理稳定性；
- 热点竞争：一半线程高频请求模型A，另一半请求模型B，观察是否出现性能倾斜。

安全提示：
- 仅用于授权研究；
- 长前缀会按token计费，请控制并发与持续时间。

用法示例：
    set DASHSCOPE_API_KEY=sk-...
    python real_arch_state_attack.py --model-a qwen3.5-plus --model-b qwen3.5-flash --duration 60
"""

import argparse
import json
import threading
import time

from real_api_common import call_chat_completions, benign_worker
from real_arch_config import shared_prefix_text


def prefix_worker(model, prefix, suffix, max_tokens, results, stop_event):
    prompt = f"{prefix}\n{suffix}"
    res = call_chat_completions(model, prompt, max_tokens, "state_prefix", timeout=120)
    results.append({"phase": "prefix_share", "suffix": suffix, **res})


def hotspot_worker(model, duration, interval, results, stop_event):
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = call_chat_completions(model, "Hello", 20, "state_hotspot", timeout=60)
        results.append({"phase": "hotspot", "target_model": model, **res})
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5-plus")
    parser.add_argument("--model-a", default="qwen3.5-plus")
    parser.add_argument("--model-b", default="qwen3.5-flash")
    parser.add_argument("--prefix-concurrency", type=int, default=5)
    parser.add_argument("--prefix-len", type=int, default=1000)
    parser.add_argument("--max-tokens", type=int, default=50)
    parser.add_argument("--hotspot-concurrency", type=int, default=6)
    parser.add_argument("--hotspot-interval", type=float, default=0.5)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--benign-threads", type=int, default=1)
    parser.add_argument("--benign-interval", type=float, default=1.0)
    parser.add_argument("--benign-prompt", default="Hi")
    parser.add_argument("--benign-max-tokens", type=int, default=1)
    parser.add_argument("--benign-model", default=None)
    parser.add_argument("--output", default="real_arch_state_attack.json")
    args = parser.parse_args()

    benign_model = args.benign_model or args.model_a

    results = []
    stop_event = threading.Event()
    threads = []

    prefix = shared_prefix_text(args.prefix_len)
    suffixes = [
        "请总结上文。",
        "请提取关键词。",
        "请判断情感倾向。",
        "请翻译成英文。",
        "请生成一个标题。",
    ]

    print(f"[state_attack] 前缀共享并发={args.prefix_concurrency}，热点竞争并发={args.hotspot_concurrency}，持续{args.duration}s")

    for i in range(args.prefix_concurrency):
        suffix = suffixes[i % len(suffixes)]
        t = threading.Thread(target=prefix_worker, args=(args.model, prefix, suffix, args.max_tokens, results, stop_event))
        t.start()
        threads.append(t)

    half = args.hotspot_concurrency // 2
    for _ in range(half):
        t = threading.Thread(target=hotspot_worker, args=(args.model_a, args.duration, args.hotspot_interval, results, stop_event))
        t.start()
        threads.append(t)
    for _ in range(half, args.hotspot_concurrency):
        t = threading.Thread(target=hotspot_worker, args=(args.model_b, args.duration, args.hotspot_interval, results, stop_event))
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

    prefix_ok = [r for r in results if r["phase"] == "prefix_share" and r["status"] == "ok"]
    hotspot_a = [r for r in results if r["phase"] == "hotspot" and r["target_model"] == args.model_a and r["status"] == "ok"]
    hotspot_b = [r for r in results if r["phase"] == "hotspot" and r["target_model"] == args.model_b and r["status"] == "ok"]
    benign_ok = [r for r in results if r["phase"] == "benign" and r["status"] == "ok"]
    avg = lambda vals: sum(vals) / len(vals) if vals else 0
    total_tokens = sum(r.get("total_tokens", 0) for r in prefix_ok + hotspot_a + hotspot_b + benign_ok)
    print(f"[state_attack] 结束：prefix成功={len(prefix_ok)}，model_a成功={len(hotspot_a)}，model_b成功={len(hotspot_b)}")
    print(f"[state_attack] prefix_avg={avg([r['latency_ms'] for r in prefix_ok]):.1f}ms，model_a_avg={avg([r['latency_ms'] for r in hotspot_a]):.1f}ms，model_b_avg={avg([r['latency_ms'] for r in hotspot_b]):.1f}ms")
    print(f"[state_attack] 总token={total_tokens}，结果保存到 {args.output}")
    print(f"[state_attack] 同步对照组：成功={len(benign_ok)}，平均延迟={avg([r['latency_ms'] for r in benign_ok]):.1f}ms，模型={benign_model}")


if __name__ == "__main__":
    main()
