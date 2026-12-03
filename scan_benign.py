#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""参数扫描正常用户流量脚本：固定模型、固定频率。"""

import argparse
import asyncio
import json
import time

import aiohttp

from local_async_client import infer


async def worker(session, model, interval, count, duration, results, lock):
    end_time = time.time() + duration if duration else None
    for i in range(count) if count else iter(int, 1):
        if count and i >= count:
            break
        if duration and time.time() >= end_time:
            break
        res = await infer(session, model, "Hello", 1, "benign", timeout=15)
        async with lock:
            results.append(res)
        await asyncio.sleep(interval)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    connector = aiohttp.TCPConnector(limit=20)
    async with aiohttp.ClientSession(connector=connector) as session:
        if args.count:
            await worker(session, args.model, args.interval, args.count, 0, results, lock)
        else:
            await worker(session, args.model, args.interval, 0, args.duration, results, lock)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    avg = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    errors = len(results) - len(ok)
    print(f"[benign] 结束：总请求={len(results)}，成功={len(ok)}，失败={errors}，平均延迟={avg:.1f}ms，结果保存到 {args.output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Model_A")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--count", type=int, default=0)
    parser.add_argument("--duration", type=int, default=0)
    parser.add_argument("--output", default="scan_benign.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
