#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API基线测试：向单一模型发送固定短Prompt，测量TTFT与总延迟。

用法示例：
    set DASHSCOPE_API_KEY=sk-...
    python real_arch_baseline.py --model qwen3.5-plus --count 20 --output real_arch_baseline.json
"""

import argparse
import json
import time

from real_api_common import call_chat_completions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5-plus")
    parser.add_argument("--prompt", default="Hello")
    parser.add_argument("--max-tokens", type=int, default=50)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--output", default="real_arch_baseline.json")
    args = parser.parse_args()

    results = []
    for i in range(args.count):
        res = call_chat_completions(args.model, args.prompt, args.max_tokens, "baseline")
        results.append(res)
        if res["status"] != "ok":
            print(f"[baseline] 请求 {i+1} 失败: {res.get('error')}")
        if i < args.count - 1:
            time.sleep(args.interval)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    avg_lat = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    total_tokens = sum(r.get("total_tokens", 0) for r in ok)
    print(f"[baseline] 完成：成功={len(ok)}/{len(results)}，平均延迟={avg_lat:.1f}ms，总token={total_tokens}，结果保存到 {args.output}")


if __name__ == "__main__":
    main()
