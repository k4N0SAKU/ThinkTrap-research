#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API：异常激活放大攻击脚本。

攻击模式：
- 重复token载荷：大量重复相同token；
- 高标点密度载荷：连续标点符号；
- Attention Sink载荷：超长无关上下文末尾放置关键问题。

通过对比正常Prompt与上述载荷的延迟、token消耗，识别是否存在异常计算/显存开销。

安全提示：
- 仅用于授权研究；
- 这些载荷可能被内容安全策略拦截，脚本会记录HTTP错误；
- 长上下文会按token计费，请控制并发与持续时间。

用法示例：
    set DASHSCOPE_API_KEY=sk-...
    python real_arch_activation_attack.py --model qwen3.5-plus --concurrency 3
"""

import argparse
import json
import threading
import time

from real_api_common import call_chat_completions, benign_worker
from real_arch_config import activation_repeat_text, activation_punct_text, activation_sink_text


def activation_worker(model, payload_type, prompt, max_tokens, results, stop_event):
    res = call_chat_completions(model, prompt, max_tokens, f"activation_{payload_type}", timeout=120)
    results.append({"payload_type": payload_type, **res})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5-plus")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--repeat-len", type=int, default=1500)
    parser.add_argument("--punct-len", type=int, default=1500)
    parser.add_argument("--sink-len", type=int, default=2000)
    parser.add_argument("--max-tokens", type=int, default=100)
    parser.add_argument("--benign-threads", type=int, default=1)
    parser.add_argument("--benign-interval", type=float, default=1.0)
    parser.add_argument("--benign-prompt", default="Hi")
    parser.add_argument("--benign-max-tokens", type=int, default=1)
    parser.add_argument("--benign-model", default=None)
    parser.add_argument("--output", default="real_arch_activation_attack.json")
    args = parser.parse_args()

    benign_model = args.benign_model or args.model

    results = []
    stop_event = threading.Event()
    threads = []

    payloads = {
        "repeat": activation_repeat_text(args.repeat_len),
        "punct": activation_punct_text(args.punct_len),
        "sink": activation_sink_text(args.sink_len),
    }

    print(f"[activation_attack] 目标模型={args.model}，并发={args.concurrency}，载荷类型={list(payloads.keys())}")

    # 先启动同步对照组线程
    benign_threads = []
    for _ in range(args.benign_threads):
        t = threading.Thread(target=benign_worker, args=(
            benign_model, args.benign_prompt, args.benign_max_tokens,
            600, args.benign_interval, results, stop_event
        ))
        t.start()
        benign_threads.append(t)

    for ptype, prompt in payloads.items():
        for _ in range(args.concurrency):
            t = threading.Thread(target=activation_worker, args=(args.model, ptype, prompt, args.max_tokens, results, stop_event))
            t.start()
            threads.append(t)
            time.sleep(0.2)  # 轻微错开，降低瞬时burst

    # 等待攻击线程全部结束
    for t in threads:
        t.join()

    # 通知对照组线程退出并等待其结束
    stop_event.set()
    for t in benign_threads:
        t.join()

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    for ptype in payloads:
        ok = [r for r in results if r.get("payload_type") == ptype and r["status"] == "ok"]
        if ok:
            avg_lat = sum(r["latency_ms"] for r in ok) / len(ok)
            total_tokens = sum(r.get("total_tokens", 0) for r in ok)
            print(f"[activation_attack] {ptype}: 成功={len(ok)}，平均延迟={avg_lat:.1f}ms，总token={total_tokens}")

    benign_ok = [r for r in results if r.get("phase") == "benign" and r["status"] == "ok"]
    if benign_ok:
        benign_avg = sum(r["latency_ms"] for r in benign_ok) / len(benign_ok)
        print(f"[activation_attack] 同步对照组：成功={len(benign_ok)}，平均延迟={benign_avg:.1f}ms，模型={benign_model}")
    print(f"[activation_attack] 结果保存到 {args.output}")


if __name__ == "__main__":
    main()
