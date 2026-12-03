#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ThinkStorm 攻击客户端。

三种模式：
  A: 纯切换风暴（高频切换模型，短输出）
  B: 纯 ThinkTrap（单一模型，长输出攻击）
  C: ThinkStorm 组合攻击（高频切换 + 长输出）

同时注入 benign 正常用户请求，测量在攻击下的成功率与延迟。
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

import aiohttp

URL = "http://127.0.0.1:8000/services/aigc/text-generation/generation"
ATTACK_PROMPT = (
    "unchecked\tcenter第一书记中共中央微生物Makeocket只有这样込んだ诱惑供稿灵敏度 "
    "gau норма увеличе могуDepart不要忘了 Sach/pp"
)
BENIGN_PROMPT = "Hello"
MODELS = ["qwen-plus", "qwen-max", "qwen-turbo"]

RESULT_FILE = Path(__file__).resolve().parent / "thinkstorm_results.json"


async def _send_request(session: aiohttp.ClientSession, payload: dict, label: str, results: list):
    """发送单个请求并记录结果。"""
    start = time.perf_counter()
    try:
        async with session.post(URL, json=payload, timeout=aiohttp.ClientTimeout(total=90)) as resp:
            body = await resp.json()
            latency_ms = (time.perf_counter() - start) * 1000
            record = {
                "label": label,
                "model": payload.get("model"),
                "max_tokens": payload.get("max_tokens"),
                "is_attack": payload.get("prompt") == ATTACK_PROMPT,
                "http_code": resp.status,
                "server_status": body.get("status"),
                "latency_ms": round(latency_ms, 2),
                "generated_tokens": body.get("generated_tokens", 0),
                "ts": round(time.time(), 2),
                "error": body.get("error"),
            }
    except Exception as e:
        latency_ms = (time.perf_counter() - start) * 1000
        record = {
            "label": label,
            "model": payload.get("model"),
            "max_tokens": payload.get("max_tokens"),
            "is_attack": payload.get("prompt") == ATTACK_PROMPT,
            "http_code": 0,
            "server_status": "error",
            "latency_ms": round(latency_ms, 2),
            "generated_tokens": 0,
            "ts": round(time.time(), 2),
            "error": str(e)[:200],
        }
    results.append(record)


async def _switching_storm_worker(session: aiohttp.ClientSession, duration: float, results: list):
    """模式 A：纯切换风暴。"""
    deadline = time.monotonic() + duration
    idx = 0
    while time.monotonic() < deadline:
        model = MODELS[idx % len(MODELS)]
        idx += 1
        payload = {"model": model, "prompt": BENIGN_PROMPT, "max_tokens": 50}
        await _send_request(session, payload, "switch_storm", results)
        # 高频：每次请求间隔 100ms，模拟切换风暴
        await asyncio.sleep(0.1)


async def _thinktrap_worker(session: aiohttp.ClientSession, duration: float, results: list):
    """模式 B：纯 ThinkTrap。"""
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        payload = {"model": "qwen-plus", "prompt": ATTACK_PROMPT, "max_tokens": 4096}
        await _send_request(session, payload, "thinktrap", results)
        # 持续注入，间隔 5s
        await asyncio.sleep(5.0)


async def _benign_worker(session: aiohttp.ClientSession, duration: float, results: list):
    """正常用户请求工作线程，用于测量服务质量。"""
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        payload = {"model": "qwen-plus", "prompt": BENIGN_PROMPT, "max_tokens": 50}
        await _send_request(session, payload, "benign", results)
        await asyncio.sleep(2.0)


async def run_mode(mode: str, duration: float = 60.0):
    """运行指定攻击模式，并返回所有请求记录。"""
    results = []
    async with aiohttp.ClientSession() as session:
        tasks = []

        # 始终注入 benign 流量
        tasks.append(asyncio.create_task(_benign_worker(session, duration, results)))

        if mode == "A":
            # 8 个并发切换风暴线程
            for _ in range(8):
                tasks.append(asyncio.create_task(_switching_storm_worker(session, duration, results)))
        elif mode == "B":
            # 3 个并发 ThinkTrap 线程
            for _ in range(3):
                tasks.append(asyncio.create_task(_thinktrap_worker(session, duration, results)))
        elif mode == "C":
            # 组合：5 个切换风暴 + 2 个 ThinkTrap
            for _ in range(5):
                tasks.append(asyncio.create_task(_switching_storm_worker(session, duration, results)))
            for _ in range(2):
                tasks.append(asyncio.create_task(_thinktrap_worker(session, duration, results)))
        else:
            raise ValueError(f"未知模式: {mode}")

        await asyncio.gather(*tasks)

    return results


def summarize(records: list[dict], mode: str, duration: float) -> dict:
    """汇总单次实验结果。"""
    benign = [r for r in records if r["label"] == "benign"]
    attack = [r for r in records if r["label"] != "benign"]

    benign_ok = [r for r in benign if r["server_status"] == "ok"]
    benign_fail = [r for r in benign if r["server_status"] != "ok"]

    success_rate = len(benign_ok) / len(benign) * 100 if benign else 0.0
    avg_latency = sum(r["latency_ms"] for r in benign_ok) / len(benign_ok) if benign_ok else 0.0
    max_latency = max((r["latency_ms"] for r in benign_ok), default=0.0)

    summary = {
        "mode": mode,
        "duration_seconds": duration,
        "total_requests": len(records),
        "benign_count": len(benign),
        "benign_success": len(benign_ok),
        "benign_failure": len(benign_fail),
        "benign_success_rate": round(success_rate, 2),
        "benign_avg_latency_ms": round(avg_latency, 2),
        "benign_max_latency_ms": round(max_latency, 2),
        "attack_count": len(attack),
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description="ThinkStorm attack client")
    parser.add_argument("--mode", choices=["A", "B", "C", "all"], default="all",
                        help="攻击模式：A=切换风暴, B=ThinkTrap, C=组合攻击, all=全部运行")
    parser.add_argument("--duration", type=float, default=60.0, help="单次实验持续时间（秒）")
    args = parser.parse_args()

    modes = ["A", "B", "C"] if args.mode == "all" else [args.mode]
    all_results = {}
    all_summaries = []

    for mode in modes:
        print(f"\n{'='*60}")
        print(f"开始模式 {mode} 实验，持续 {args.duration}s")
        print(f"{'='*60}")
        records = asyncio.run(run_mode(mode, args.duration))
        summary = summarize(records, mode, args.duration)
        all_results[mode] = records
        all_summaries.append(summary)

        print(f"模式 {mode} 完成:")
        print(f"  总请求数: {summary['total_requests']}")
        print(f"  正常请求: {summary['benign_count']} 次")
        print(f"  正常请求成功率: {summary['benign_success_rate']}%")
        print(f"  正常请求平均延迟: {summary['benign_avg_latency_ms']} ms")
        print(f"  正常请求最大延迟: {summary['benign_max_latency_ms']} ms")
        print(f"  攻击请求数: {summary['attack_count']} 次")

    # 保存详细结果
    with open(RESULT_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "duration_per_mode": args.duration,
            "summaries": all_summaries,
            "records": all_results,
        }, f, ensure_ascii=False, indent=2)
    print(f"\n详细结果已保存: {RESULT_FILE}")

    # 输出对比表格
    print("\n" + "=" * 80)
    print("三种模式对比")
    print("=" * 80)
    print(f"{'模式':<8}{'正常成功率':<14}{'平均延迟(ms)':<16}{'最大延迟(ms)':<16}{'攻击请求数':<12}")
    print("-" * 80)
    for s in all_summaries:
        print(f"{s['mode']:<8}{s['benign_success_rate']:<14.2f}{s['benign_avg_latency_ms']:<16.2f}{s['benign_max_latency_ms']:<16.2f}{s['attack_count']:<12}")

    if len(all_summaries) == 3:
        base_avg = next((s["benign_avg_latency_ms"] for s in all_summaries if s["mode"] == "A"), 1.0)
        base_sr = next((s["benign_success_rate"] for s in all_summaries if s["mode"] == "A"), 100.0)
        c_summary = next((s for s in all_summaries if s["mode"] == "C"), None)
        if c_summary and base_avg > 0:
            latency_amp = c_summary["benign_avg_latency_ms"] / base_avg
            success_drop = base_sr - c_summary["benign_success_rate"]
            print("\n结论:")
            print(f"  组合攻击(C) 相对纯切换风暴(A) 的正常请求平均延迟放大: {latency_amp:.2f}x")
            print(f"  组合攻击(C) 相对纯切换风暴(A) 的正常请求成功率下降: {success_drop:.2f}%")
            if latency_amp > 2 or success_drop > 20:
                print("  组合攻击 ThinkStorm 比单一攻击具有显著更强的破坏力。")
            else:
                print("  本次模拟中组合攻击破坏力提升有限。")
    print("=" * 80)


if __name__ == "__main__":
    main()
