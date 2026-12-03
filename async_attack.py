#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""异步高并发模型切换攻击脚本。"""

import argparse
import asyncio
import json
import time

import aiohttp

from async_api_common import chat_completions


async def attacker_worker(session, worker_id, models, duration, max_tokens, results, lock, stop_event):
    idx = worker_id  # 错开初始模型，增加切换频率
    deadline = time.time() + duration
    consecutive_errors = 0
    while time.time() < deadline and not stop_event.is_set():
        model = models[idx % len(models)]
        idx += 1
        res = await chat_completions(session, model, "Hi", max_tokens, "attacker")
        async with lock:
            results.append(res)
        if res["status"] != "ok":
            consecutive_errors += 1
            # 遇到429等错误时指数退避，避免被完全封禁
            backoff = min(2 ** consecutive_errors, 8.0)
            if res.get("http_code") == 429:
                print(f"[attacker worker {worker_id}] {model} 429，退避{backoff}s")
            await asyncio.sleep(backoff)
        else:
            consecutive_errors = max(consecutive_errors - 1, 0)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    stop_event = asyncio.Event()
    connector = aiohttp.TCPConnector(limit=max(args.concurrency + 20, 100),
                                     limit_per_host=max(args.concurrency + 20, 100))
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [
            asyncio.create_task(
                attacker_worker(session, i, args.models, args.duration, args.max_tokens, results, lock, stop_event)
            )
            for i in range(args.concurrency)
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    errors = len(results) - len(ok)
    avg = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    total_tokens = sum(r.get("total_tokens", 0) for r in ok)
    print(f"[attack] 结束：并发={args.concurrency}，总请求={len(results)}，成功={len(ok)}，失败={errors}，"
          f"平均延迟={avg:.1f}ms，总token={total_tokens}，结果保存到 {args.output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=[
        "qwen3.5-35b-a3b",
        "qwen3.5-flash-2026-02-23",
        "qwen3.5-plus-2026-04-20",
        "qwen3.5-122b-a10b",
        "qwen3.5-397b-a17b",
    ])
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--max-tokens", type=int, default=1)
    parser.add_argument("--output", default="async_attack_results.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
