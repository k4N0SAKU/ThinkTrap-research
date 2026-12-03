#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模拟正常用户流量：固定模型、固定间隔，记录每次请求延迟。
"""

import argparse
import json
import time
import urllib.request


def do_request(host: str, model: str, client: str):
    url = f"{host}/infer"
    payload = json.dumps({
        "model": model,
        "prompt": "Hello, how are you?",
        "max_tokens": 1,
        "client": client
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        latency = time.perf_counter() - start
        return {"status": "ok", "latency_ms": round(latency * 1000, 3)}
    except Exception as e:
        latency = time.perf_counter() - start
        return {"status": "error", "error": str(e), "latency_ms": round(latency * 1000, 3)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://127.0.0.1:8080")
    parser.add_argument("--model", default="Model_C")
    parser.add_argument("--count", type=int, default=0, help="请求次数（与 duration 二选一）")
    parser.add_argument("--duration", type=int, default=0, help="持续秒数（与 count 二选一）")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--client", default="benign")
    parser.add_argument("--output", default="benign_results.json")
    args = parser.parse_args()

    results = []
    end_time = time.time() + args.duration if args.duration else None
    i = 0
    while True:
        if args.count and i >= args.count:
            break
        if end_time and time.time() >= end_time:
            break
        res = do_request(args.host, args.model, args.client)
        res["model"] = args.model
        res["ts"] = time.time()
        results.append(res)
        i += 1
        time.sleep(args.interval)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    ok = sum(1 for r in results if r["status"] == "ok")
    latencies = [r["latency_ms"] for r in results if r["status"] == "ok"]
    avg = sum(latencies) / len(latencies) if latencies else 0
    print(f"[{args.client}] 结束：总请求={len(results)}，成功={ok}，平均延迟={avg:.1f}ms，结果保存到 {args.output}")


if __name__ == "__main__":
    main()
