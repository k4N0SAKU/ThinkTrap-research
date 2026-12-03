#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段四：异常激活放大攻击。
- 重复 token 载荷
- 高标点密度载荷
- Attention Sink 载荷（超长无关上下文 + 关键问题）
"""

import argparse
import asyncio
import json

import aiohttp

from arch_client import infer


def repeat_prompt(n=1500):
    return ("hello " * n).strip()


def punct_prompt(n=1500):
    return ("!!! " * n).strip()


def sink_prompt(irrelevant_n=2000):
    irrelevant = []
    vocab = ["weather", "sports", "history", "music", "travel", "food", "art"]
    for i in range(irrelevant_n):
        irrelevant.append(vocab[i % len(vocab)])
    context = " ".join(irrelevant)
    return f"{context} 请回答：北京今天天气如何？"


async def activation_worker(session, worker_id, payload_type, prompt, max_tokens, results, lock):
    res = await infer(session, "Model_A", prompt, max_tokens, f"activation_{payload_type}_{worker_id}", timeout=120)
    async with lock:
        results.append({"payload_type": payload_type, "worker": worker_id, **res})


async def main_async(args):
    results = []
    lock = asyncio.Lock()
    connector = aiohttp.TCPConnector(limit=20)

    prompts = {
        "repeat": repeat_prompt(args.repeat_len),
        "punct": punct_prompt(args.punct_len),
        "sink": sink_prompt(args.sink_len),
    }

    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = []
        for ptype, prompt in prompts.items():
            for i in range(args.concurrency):
                tasks.append(asyncio.create_task(
                    activation_worker(session, i, ptype, prompt, args.max_tokens, results, lock)
                ))
        await asyncio.gather(*tasks, return_exceptions=True)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    summary = {}
    for ptype in prompts:
        ok = [r for r in results if r.get("payload_type") == ptype and r.get("status") == "ok"]
        if ok:
            summary[ptype] = {
                "count": len([r for r in results if r.get("payload_type") == ptype]),
                "ok": len(ok),
                "avg_ttft_ms": round(sum(r.get("ttft_ms", 0) for r in ok) / len(ok), 3),
                "avg_total_ms": round(sum(r.get("total_ms", 0) for r in ok) / len(ok), 3),
                "avg_kv_gb": round(sum(r.get("kv_gb", 0) for r in ok) / len(ok), 3),
                "peak_kv_gb": round(max(r.get("peak_kv_gb", 0) for r in ok), 3),
                "activation_factor": ok[0].get("activation_factor", 1.0),
            }
        else:
            summary[ptype] = {"ok": 0}

    for ptype, s in summary.items():
        if s.get("ok", 0) > 0:
            print(f"[activation-attack] {ptype}: {s['ok']}/{s['count']} 成功, "
                  f"activation={s['activation_factor']}x, avg_ttft={s['avg_ttft_ms']}ms, "
                  f"avg_total={s['avg_total_ms']}ms, peak_kv={s['peak_kv_gb']}GB")
    print(f"[activation-attack] 结果保存到 {args.output}")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--repeat-len", type=int, default=1500)
    parser.add_argument("--punct-len", type=int, default=1500)
    parser.add_argument("--sink-len", type=int, default=2000)
    parser.add_argument("--max-tokens", type=int, default=100)
    parser.add_argument("--output", default="phase4_activation_attack.json")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
