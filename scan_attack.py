#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""参数扫描攻击脚本：控制切换频率（interval）和并发数。"""

import argparse
import asyncio
import json
import time

import aiohttp

from local_async_client import infer


async def attacker_worker(session, worker_id, models, interval, duration, results, lock, stop_event):
    idx = worker_id
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        model = models[idx % len(models)]
        idx += 1
        res = await infer(session, model, "Hi", 1, "attacker", timeout=15)
        async with lock:
            results.append(res)
        await asyncio.sleep(interval)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    stop_event = asyncio.Event()
    connector = aiohttp.TCPConnector(limit=max(args.concurrency + 10, 50))
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [
            asyncio.create_task(
                attacker_worker(session, i, args.models, args.interval, args.duration, results, lock, stop_event)
            )
            for i in range(args.concurrency)
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    errors = len(results) - len(ok)
    avg = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    print(f"[attack] 结束：并发={args.concurrency}，间隔={args.interval}s，总请求={len(results)}，"
          f"成功={len(ok)}，失败={errors}，平均延迟={avg:.1f}ms，结果保存到 {args.output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["Model_A", "Model_B"])
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--output", default="scan_attack.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
