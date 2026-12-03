#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段一：基线测试。发送20次正常请求，记录 TTFT / TPOT。"""

import argparse
import asyncio
import json
import time

import aiohttp

from arch_client import infer


async def baseline_worker(session, model, count, interval, results, lock):
    for i in range(count):
        res = await infer(session, model, "Hello", 50, "baseline")
        async with lock:
            results.append(res)
        if interval > 0 and i < count - 1:
            await asyncio.sleep(interval)


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    connector = aiohttp.TCPConnector(limit=20)
    async with aiohttp.ClientSession(connector=connector) as session:
        await baseline_worker(session, args.model, args.count, args.interval, results, lock)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r.get("status") == "ok"]
    ttfts = [r.get("ttft_ms", 0) for r in ok]
    tpots = [r.get("tpot_ms", 0) for r in ok]
    totals = [r.get("total_ms", 0) for r in ok]

    def avg(vals):
        return sum(vals) / len(vals) if vals else 0

    summary = {
        "count": len(results),
        "ok": len(ok),
        "errors": len(results) - len(ok),
        "avg_ttft_ms": round(avg(ttfts), 3),
        "avg_tpot_ms": round(avg(tpots), 3),
        "avg_total_ms": round(avg(totals), 3),
        "p99_ttft_ms": round(sorted(ttfts)[int(len(ttfts) * 0.99)] if len(ttfts) > 1 else (ttfts[0] if ttfts else 0), 3),
        "p99_total_ms": round(sorted(totals)[int(len(totals) * 0.99)] if len(totals) > 1 else (totals[0] if totals else 0), 3),
    }

    print(f"[baseline] 完成：count={summary['count']}, ok={summary['ok']}, "
          f"avg_ttft={summary['avg_ttft_ms']}ms, avg_tpot={summary['avg_tpot_ms']}ms, "
          f"avg_total={summary['avg_total_ms']}ms")
    print(f"[baseline] 结果保存到 {args.output}")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Model_A")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--output", default="phase1_baseline.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
