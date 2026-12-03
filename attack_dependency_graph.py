#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
攻击向量二：依赖图攻击（Dependency Graph Attack）。

攻击原理：
- 针对多模型编排/Agent 工作流服务，构造循环依赖或触发无限重试的任务链。
- 循环依赖会导致工作流引擎进入死锁检测循环；
- 易失败节点会导致重试风暴，耗尽线程池。

观测指标：
- 死锁检测次数、重试次数
- 正常（benign）工作流的完成延迟与失败率
- 线程池利用率
"""

import argparse
import json
import threading
import time

from next_gen_dos_simulator import LLMServiceSimulator


def benign_workflow_worker(sim, duration, interval, results, stop_event):
    """同步对照组：持续提交简单 DAG 工作流。"""
    deadline = time.time() + duration
    counter = 0
    while time.time() < deadline and not stop_event.is_set():
        counter += 1
        wf_id = f"benign_{counter}"
        nodes = {
            "parse": {"type": "tool", "delay_ms": 5},
            "summarize": {"type": "model", "prompt": "Summarize this.", "max_tokens": 10,
                          "depends_on": ["parse"], "priority": "normal"},
            "respond": {"type": "model", "prompt": "Generate response.", "max_tokens": 10,
                        "depends_on": ["summarize"], "priority": "normal"},
        }
        result = sim.run_workflow(wf_id, nodes)
        results.append({"phase": "benign", "workflow_id": wf_id, **result})
        time.sleep(interval)


def cycle_attack_worker(sim, count, results):
    """构造循环依赖工作流。"""
    for i in range(count):
        wf_id = f"cycle_{i}"
        nodes = {
            "A": {"type": "model", "prompt": "Step A", "max_tokens": 5, "depends_on": ["B"]},
            "B": {"type": "model", "prompt": "Step B", "max_tokens": 5, "depends_on": ["A"]},
        }
        result = sim.run_workflow(wf_id, nodes)
        results.append({"phase": "attack", "type": "cycle", "workflow_id": wf_id, **result})


def retry_storm_worker(sim, count, results):
    """构造总是失败并触发重试的工作流节点。"""
    for i in range(count):
        wf_id = f"retry_{i}"
        # 使用 FRAGILE 标记触发工作流节点失败与重试
        nodes = {
            "fragile": {"type": "model", "prompt": "FRAGILE: this node will fail", "max_tokens": 50, "priority": "normal"},
            "fallback": {"type": "model", "prompt": "Retry fallback.", "max_tokens": 10,
                         "depends_on": ["fragile"], "priority": "normal"},
        }
        result = sim.run_workflow(wf_id, nodes)
        results.append({"phase": "attack", "type": "retry_storm", "workflow_id": wf_id, **result})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--benign-interval", type=float, default=0.5)
    parser.add_argument("--cycle-count", type=int, default=10)
    parser.add_argument("--retry-count", type=int, default=10)
    parser.add_argument("--output", default="attack_dependency_graph.json")
    args = parser.parse_args()

    sim = LLMServiceSimulator(kv_total_blocks=512, vram_total_gb=16.0, workflow_workers=4)
    results = []
    stop_event = threading.Event()

    print(f"[dependency_attack] cycle={args.cycle_count}, retry_storm={args.retry_count}, benign运行{args.duration}s")

    benign_thread = threading.Thread(target=benign_workflow_worker,
                                     args=(sim, args.duration, args.benign_interval, results, stop_event))
    benign_thread.start()

    attack_threads = []
    attack_threads.append(threading.Thread(target=cycle_attack_worker, args=(sim, args.cycle_count, results)))
    attack_threads.append(threading.Thread(target=retry_storm_worker, args=(sim, args.retry_count, results)))
    for t in attack_threads:
        t.start()

    for t in attack_threads:
        t.join()
    stop_event.set()
    benign_thread.join()

    metrics = sim.metrics()["workflow"]
    output_data = {"records": results, "metrics": metrics}
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    benign_ok = [r for r in results if r.get("phase") == "benign" and r.get("status") == "ok"]
    benign_durations = [r["duration_ms"] for r in benign_ok]
    cycle_errors = [r for r in results if r.get("type") == "cycle" and r.get("status") == "error"]

    avg_benign = sum(benign_durations) / len(benign_durations) if benign_durations else 0
    print(f"[dependency_attack] benign 工作流成功={len(benign_ok)}/{len([r for r in results if r.get('phase')=='benign'])}, "
          f"平均完成时间={avg_benign:.1f}ms")
    print(f"[dependency_attack] 循环依赖检测={len(cycle_errors)}, 死锁计数={metrics['deadlock_count']}, "
          f"重试计数={metrics['retry_count']}")
    print(f"[dependency_attack] 结果保存到 {args.output}")


if __name__ == "__main__":
    main()
