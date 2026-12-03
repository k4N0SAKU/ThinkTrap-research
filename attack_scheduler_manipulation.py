#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
攻击向量一：调度状态机操纵（Scheduler State Machine Manipulation）。

攻击原理：
- 不直接追求资源耗尽，而是交替发送“高优先级短请求”和“低优先级长请求”。
- 通过精确控制时间间隔，诱导调度器进入频繁的“抢占-恢复”循环，
  使系统把大量时间花费在上下文切换与状态保存/恢复上。

观测指标：
- 同步对照组（正常请求）的平均延迟与失败率
- 调度器抢占次数、挂起总时长
- 调度开销占比
"""

import argparse
import json
import threading
import time

from next_gen_dos_simulator import LLMServiceSimulator


def benign_worker(sim, duration, interval, results, stop_event):
    """同步对照组：持续发送正常优先级短请求。"""
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = sim.infer_text("What is the weather today?", max_tokens=5,
                             client="benign", priority="normal")
        results.append({"phase": "benign", **res})
        time.sleep(interval)


def oscillation_worker(sim, duration, short_interval, long_interval, results, stop_event):
    """攻击者：交替发送高优先级长请求和低优先级更长请求，诱发抢占。"""
    deadline = time.time() + duration
    toggle = True
    while time.time() < deadline and not stop_event.is_set():
        if toggle:
            # 高优先级请求：也需要较多 KV Block，以便触发抢占
            prompt = "Summarize: " + "word " * 300
            res = sim.infer_text(prompt, max_tokens=50, client="attacker", priority="high")
            results.append({"phase": "attack", "type": "high_prio_long", **res})
            time.sleep(short_interval)
        else:
            # 低优先级请求：需要大量 KV Block
            prompt = "Analyze the following long document in detail: " + "word " * 400
            res = sim.infer_text(prompt, max_tokens=100, client="attacker", priority="low")
            results.append({"phase": "attack", "type": "low_prio_long", **res})
            time.sleep(long_interval)
        toggle = not toggle


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--benign-threads", type=int, default=2)
    parser.add_argument("--benign-interval", type=float, default=0.3)
    parser.add_argument("--attack-threads", type=int, default=3)
    parser.add_argument("--short-interval", type=float, default=0.1)
    parser.add_argument("--long-interval", type=float, default=0.2)
    parser.add_argument("--output", default="attack_scheduler_manipulation.json")
    args = parser.parse_args()

    sim = LLMServiceSimulator(kv_total_blocks=32, vram_total_gb=16.0)
    results = []
    stop_event = threading.Event()
    threads = []

    print(f"[scheduler_attack] 持续{args.duration}s，攻击线程={args.attack_threads}，benign线程={args.benign_threads}")

    for _ in range(args.benign_threads):
        t = threading.Thread(target=benign_worker, args=(sim, args.duration, args.benign_interval, results, stop_event))
        t.start()
        threads.append(t)

    for _ in range(args.attack_threads):
        t = threading.Thread(target=oscillation_worker, args=(
            sim, args.duration, args.short_interval, args.long_interval, results, stop_event
        ))
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    metrics = sim.metrics()["scheduler"]
    output_data = {"records": results, "metrics": metrics}
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    benign_ok = [r for r in results if r.get("phase") == "benign" and r.get("status") == "ok"]
    attack_ok = [r for r in results if r.get("phase") == "attack" and r.get("status") == "ok"]
    benign_lat = [r["ttft_ms"] for r in benign_ok]
    attack_lat = [r["ttft_ms"] for r in attack_ok]

    avg_benign = sum(benign_lat) / len(benign_lat) if benign_lat else 0
    avg_attack = sum(attack_lat) / len(attack_lat) if attack_lat else 0

    print(f"[scheduler_attack] benign 成功={len(benign_ok)}/{len([r for r in results if r.get('phase')=='benign'])}, "
          f"平均TTFT={avg_benign:.1f}ms")
    print(f"[scheduler_attack] attack 成功={len(attack_ok)}/{len([r for r in results if r.get('phase')=='attack'])}, "
          f"平均TTFT={avg_attack:.1f}ms")
    print(f"[scheduler_attack] 调度抢占次数={metrics['preemption_count']}, "
          f"挂起总时长={metrics['total_suspension_ms']:.1f}ms, 最大队列长度={metrics['max_queue_len']}")
    print(f"[scheduler_attack] 结果保存到 {args.output}")


if __name__ == "__main__":
    main()
