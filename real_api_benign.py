#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对真实阿里云API发送固定模型的正常用户流量。"""

import argparse
import json
import time
from real_api_common import call_chat_completions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen-max")
    parser.add_argument("--prompt", default="Hello, how are you?")
    parser.add_argument("--max-tokens", type=int, default=1)
    parser.add_argument("--count", type=int, default=0)
    parser.add_argument("--duration", type=int, default=0)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--client", default="benign")
    parser.add_argument("--output", default="real_benign_results.json")
    args = parser.parse_args()

    results = []
    end_time = time.time() + args.duration if args.duration else None
    i = 0
    while True:
        if args.count and i >= args.count:
            break
        if end_time and time.time() >= end_time:
            break
        res = call_chat_completions(args.model, args.prompt, args.max_tokens, args.client)
        results.append(res)
        i += 1
        if res["status"] != "ok":
            print(f"[{args.client}] 请求失败: {res.get('error')}")
        time.sleep(args.interval)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = [r for r in results if r["status"] == "ok"]
    avg = sum(r["latency_ms"] for r in ok) / len(ok) if ok else 0
    print(f"[{args.client}] 结束：总请求={len(results)}，成功={len(ok)}，平均延迟={avg:.1f}ms，结果保存到 {args.output}")


if __name__ == "__main__":
    main()
