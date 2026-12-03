#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""异步正常用户流量（固定模型）。"""

import argparse
import asyncio
import json
import time

import aiohttp

from async_api_common import chat_completions


async def worker(session, model, prompt, max_tokens, client, interval, count, duration, results, lock):
    end_time = time.time() + duration if duration else None
    for i in range(count) if count else iter(int, 1):
        if count and i >= count:
            break
        if duration and time.time() >= end_time:
            break
        res = await chat_completions(session, model, prompt, max_tokens, client)
        async with lock:
            results.append(res)
        await asyncio.sleep(interval)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    connector = aiohttp.TCPConnector(limit=50, limit_per_host=50)
    async with aiohttp.ClientSession(connector=connector) as session:
        if args.count:
            await worker(session, args.model, args.prompt, args.max_tokens, args.client,
                         args.interval, args.count, 0, results, lock)
        else:
            await worker(session, args.model, args.prompt, args.max_tokens, args.client,
                         args.interval, 0, args.duration, results, lock)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    avg = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    errors = len(results) - len(ok)
    print(f"[{args.client}] 结束：总请求={len(results)}，成功={len(ok)}，失败={errors}，平均延迟={avg:.1f}ms，结果保存到 {args.output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5-35b-a3b")
    parser.add_argument("--prompt", default="Hello, how are you?")
    parser.add_argument("--max-tokens", type=int, default=1)
    parser.add_argument("--count", type=int, default=0)
    parser.add_argument("--duration", type=int, default=0)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--client", default="benign")
    parser.add_argument("--output", default="async_benign_results.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
