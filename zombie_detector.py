#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中止健康探测器 (abort-health probe) · 防御工件原型
==================================================
主动验证推理服务的"中止是否被尊重":
  每 PROBE_INTERVAL 秒: 发送一条 min_tokens 长生成流式请求 → 收到首块后 RST 断连
  → 监控 num_requests_running 回落到基线的时间 = release_time
判定:
  release_time <= ABORT_OK_S   -> PASS  (中止被尊重)
  release_time >  ABORT_OK_S   -> ALERT "abort not honored" (中止逃逸/幽灵生成)
用法:
  python zombie_detector.py --base http://127.0.0.1:8000 --model Qwen/Qwen2.5-0.5B-Instruct
输出: 控制台告警 + zombie_detector_log.jsonl (每轮一行)
"""

import argparse
import json
import socket
import time

import requests


def metrics_running(base):
    txt = requests.get(base + "/metrics", timeout=15).text
    for line in txt.splitlines():
        if line.startswith("vllm:num_requests_running") and not line.startswith("#"):
            return float(line.rpartition(" ")[2])
    return None


def probe_once(base, model, min_tokens=2048, wait_chunks=4):
    """发送+RST。返回 True=成功发出。"""
    body = json.dumps({"model": model, "stream": True,
                       "messages": [{"role": "user", "content": " ".join(["story"] * 64)}],
                       "max_tokens": min_tokens, "min_tokens": min_tokens})
    req = (f"POST /v1/chat/completions HTTP/1.1\r\nHost: probe\r\n"
           f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}")
    s = socket.create_connection(("127.0.0.1", 8000 if ":" not in base.split("//")[1] else 8000),
                                 timeout=30)
    s.sendall(req.encode())
    got = 0
    while got < wait_chunks:
        if not s.recv(4096):
            break
        got += 1
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
    s.close()
    return True


def wait_release(base, baseline_running, timeout_s):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        r = metrics_running(base)
        if r is not None and r <= baseline_running:
            return time.time() - t0
        time.sleep(2)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--abort-ok-s", type=float, default=20.0,
                    help="释放超过该秒数判为中止逃逸")
    ap.add_argument("--probe-interval", type=float, default=60.0)
    ap.add_argument("--log", default="zombie_detector_log.jsonl")
    args = ap.parse_args()

    print(f"[probe] target={args.base} abort_ok_s={args.abort_ok_s}")
    while True:
        rec = {"ts": time.strftime("%H:%M:%S")}
        base_running = metrics_running(args.base)
        if base_running is None:
            rec.update({"verdict": "UNREACHABLE"})
        else:
            rec["baseline_running"] = base_running
            # 僵尸检测: 服务空闲期仍有请求 Running = 前次中止未释放
            try:
                probe_ok = probe_once(args.base, args.model)
            except Exception as e:
                probe_ok = False
                rec.update({"probe_err": str(e)[:80]})
            if not probe_ok:
                rec["verdict"] = "PROBE_FAIL"
            else:
                # 等待峰值出现, 然后等回落到基线
                time.sleep(3)
                rel = wait_release(args.base, base_running, timeout_s=300)
                rec["release_s"] = round(rel, 1) if rel is not None else None
                after = metrics_running(args.base)
                rec["running_after"] = after
                if after is not None and after > base_running:
                    rec["verdict"] = f"ALERT: {after - base_running:.0f} zombie(s) persist above baseline"
                elif rel is None:
                    rec["verdict"] = "ALERT: abort not honored (never released in 300s)"
                elif rel > args.abort_ok_s:
                    rec["verdict"] = f"ALERT: abort not honored (release {rel:.0f}s > {args.abort_ok_s}s)"
                else:
                    rec["verdict"] = f"PASS (release {rel:.1f}s)"
        print(f"[probe] {rec['ts']} {rec['verdict']}", flush=True)
        with open(args.log, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        time.sleep(args.probe_interval)


if __name__ == "__main__":
    main()
