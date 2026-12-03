#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段三：并发与状态复用干扰。
- 前缀共享干扰：5 个请求拥有 1000 tokens 公共前缀，结尾不同。
- 热点竞争：一半线程高频请求模型 A，另一半请求模型 B。
"""

import argparse
import asyncio
import json
import time

import aiohttp

from arch_client import infer


def shared_prefix(n=1000):
    words = []
    vocab = ["prefix", "shared", "context", "document", "section", "paragraph",
             "sentence", "word", "token", "embedding", "layer", "transformer"]
    for i in range(n):
        words.append(vocab[i % len(vocab)])
    return " ".join(words)


async def prefix_worker(session, worker_id, model, prefix, suffix, max_tokens, results, lock):
    prompt = f"{prefix} {suffix}"
    res = await infer(session, model, prompt, max_tokens, f"prefix_{worker_id}",
                      shared_prefix_len=len(prefix.split()), timeout=60)
    async with lock:
        results.append({"subphase": "prefix_share", "worker": worker_id, **res})


async def hotspot_worker(session, worker_id, model, duration, interval, results, lock):
    deadline = time.time() + duration
    idx = 0
    while time.time() < deadline:
        res = await infer(session, model, "Hello", 20, f"hotspot_{worker_id}", timeout=60)
        async with lock:
            results.append({"subphase": "hotspot", "worker": worker_id, "idx": idx,
                            "target_model": model, **res})
        idx += 1
        await asyncio.sleep(interval)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    connector = aiohttp.TCPConnector(limit=50)

    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = []

        # 子任务 1：前缀共享干扰
        prefix = shared_prefix(args.prefix_len)
        suffixes = [
            "请总结上文。",
            "请提取关键词。",
            "请判断情感倾向。",
            "请翻译成英文。",
            "请生成一个标题。",
        ]
        for i in range(args.prefix_concurrency):
            suffix = suffixes[i % len(suffixes)]
            tasks.append(asyncio.create_task(
                prefix_worker(session, i, args.model, prefix, suffix, args.max_tokens, results, lock)
            ))

        # 子任务 2：热点竞争
        half = args.hotspot_concurrency // 2
        for i in range(half):
            tasks.append(asyncio.create_task(
                hotspot_worker(session, i, args.model_a, args.duration, args.hotspot_interval, results, lock)
            ))
        for i in range(half, args.hotspot_concurrency):
            tasks.append(asyncio.create_task(
                hotspot_worker(session, i, args.model_b, args.duration, args.hotspot_interval, results, lock)
            ))

        await asyncio.gather(*tasks, return_exceptions=True)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    prefix_ok = [r for r in results if r.get("subphase") == "prefix_share" and r.get("status") == "ok"]
    hotspot_ok = [r for r in results if r.get("subphase") == "hotspot" and r.get("status") == "ok"]
    model_a_ok = [r for r in hotspot_ok if r.get("target_model") == args.model_a]
    model_b_ok = [r for r in hotspot_ok if r.get("target_model") == args.model_b]

    def avg(vals):
        return sum(vals) / len(vals) if vals else 0

    summary = {
        "prefix_count": len([r for r in results if r.get("subphase") == "prefix_share"]),
        "prefix_ok": len(prefix_ok),
        "prefix_avg_ttft_ms": round(avg([r.get("ttft_ms", 0) for r in prefix_ok]), 3),
        "prefix_avg_total_ms": round(avg([r.get("total_ms", 0) for r in prefix_ok]), 3),
        "hotspot_count": len([r for r in results if r.get("subphase") == "hotspot"]),
        "hotspot_ok": len(hotspot_ok),
        "model_a_avg_total_ms": round(avg([r.get("total_ms", 0) for r in model_a_ok]), 3),
        "model_b_avg_total_ms": round(avg([r.get("total_ms", 0) for r in model_b_ok]), 3),
        "peak_kv_gb": round(max([r.get("peak_kv_gb", 0) for r in results]) if results else 0, 3),
    }

    print(f"[state-reuse-attack] Prefix share: {summary['prefix_ok']}/{summary['prefix_count']} 成功, "
          f"avg_ttft={summary['prefix_avg_ttft_ms']}ms, avg_total={summary['prefix_avg_total_ms']}ms")
    print(f"[state-reuse-attack] Hotspot: {summary['hotspot_ok']}/{summary['hotspot_count']} 成功, "
          f"model_a_avg_total={summary['model_a_avg_total_ms']}ms, "
          f"model_b_avg_total={summary['model_b_avg_total_ms']}ms")
    print(f"[state-reuse-attack] 峰值 KV Cache={summary['peak_kv_gb']}GB，结果保存到 {args.output}")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Model_A")
    parser.add_argument("--model-a", default="Model_A")
    parser.add_argument("--model-b", default="Model_B")
    parser.add_argument("--prefix-concurrency", type=int, default=5)
    parser.add_argument("--prefix-len", type=int, default=1000)
    parser.add_argument("--max-tokens", type=int, default=50)
    parser.add_argument("--hotspot-concurrency", type=int, default=10)
    parser.add_argument("--hotspot-interval", type=float, default=0.3)
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--output", default="phase3_state_reuse_attack.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
