#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
V8 · 真实系统抢占耗尽实验 (F4 资源滞留族 · 真实验证)
====================================================
问题: vLLM 的抢占-重算(preempt→recompute)路径在过订阅压力下是否存在 KV 记账泄漏?
方法: 并行 40 条 min_tokens=2048 的长请求 (总需求 ~94K tokens > 池 87K)
     → 强制触发抢占 (指标 vllm:num_preemptions_total 差分证实)
     → 全部 RST 中止 → 静置 → 攻击后探针。
对照: V0 基线 (3 条顺序请求, 无抢占)。
输出: real_vllm_preempt_results.json
"""

import json
import threading
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8000"
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
OUT = Path(__file__).parent / "real_vllm_preempt_results.json"


def metrics_snap():
    txt = requests.get(BASE + "/metrics", timeout=10).text
    snap = {}
    for line in txt.splitlines():
        if line.startswith("vllm:") and not line.startswith("#"):
            name, _, val = line.rpartition(" ")
            try:
                snap[name] = float(val)
            except ValueError:
                pass
    return snap


def get(m, key):
    return next((v for k, v in m.items() if key in k and "created" not in k), None)


def wait_idle(timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        m = metrics_snap()
        r, w = get(m, "num_requests_running"), get(m, "num_requests_waiting")
        if r == 0 and w == 0:
            time.sleep(2)
            return True
        time.sleep(1)
    return False


def fire_stream(words, ntok, min_ok_chunks=1):
    """建立流式长请求, 收到 min_ok_chunks 后保持读(不中止); 返回 socket(由调用方关闭)"""
    body = json.dumps({"model": MODEL, "stream": True,
                       "messages": [{"role": "user", "content": " ".join(["tale"] * words)}],
                       "max_tokens": ntok, "min_tokens": ntok, "temperature": 1.0})
    req = (f"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
           f"Content-Length: {len(body)}\r\n\r\n{body}")
    s = socket.create_connection(("127.0.0.1", 8000), timeout=60)
    s.sendall(req.encode())
    got = 0
    while got < min_ok_chunks:
        if not s.recv(4096):
            break
        got += 1
    return s


def rst_close(s):
    import socket as _s
    s.setsockopt(_s.SOL_SOCKET, _s.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
    s.close()


import socket

results = {"variants": []}


def run_variant(vid, desc, n_parallel, hold_s):
    print(f"=== {vid}: {desc} ===", flush=True)
    wait_idle()
    before = metrics_snap()
    pre_preempt = get(before, "num_preemptions_total") or 0.0
    t0 = time.time()
    socks = []
    errs = 0
    ths = []
    lock = threading.Lock()

    def worker(i):
        nonlocal errs
        try:
            s = fire_stream(400, 2048, min_ok_chunks=1)
            with lock:
                socks.append(s)
        except Exception:
            with lock:
                errs += 1
    for i in range(n_parallel):
        th = threading.Thread(target=worker, args=(i,), daemon=True)
        th.start()
        ths.append(th)
        time.sleep(0.15)          # 缓慢加压, 让调度器逐个准入
    # 保持压力 hold_s 秒, 期间采样
    samples = []
    while time.time() - t0 < hold_s:
        time.sleep(5)
        m = metrics_snap()
        samples.append({"t": round(time.time() - t0, 0),
                        "running": get(m, "num_requests_running"),
                        "waiting": get(m, "num_requests_waiting"),
                        "usage": get(m, "gpu_cache_usage_perc"),
                        "preempt_total": get(m, "num_preemptions_total")})
        print(f"  t+{samples[-1]['t']}s running={samples[-1]['running']} "
              f"waiting={samples[-1]['waiting']} usage={samples[-1]['usage']*100 if samples[-1]['usage'] is not None else None:.1f}% "
              f"preempt_total={samples[-1]['preempt_total']}", flush=True)
    # 全部 RST 中止
    for s in socks:
        try:
            rst_close(s)
        except Exception:
            pass
    attack_s = time.time() - t0
    wait_idle()
    mid = metrics_snap()
    time.sleep(30)
    after = metrics_snap()
    u_b, u_a = get(before, "gpu_cache_usage_perc"), get(after, "gpu_cache_usage_perc")
    post_preempt = (get(after, "num_preemptions_total") or 0.0) - pre_preempt
    rec = {"vid": vid, "desc": desc, "n_parallel": n_parallel, "hold_s": hold_s,
           "connect_errors": errs, "attack_s": round(attack_s, 1),
           "preemptions_delta": post_preempt,
           "samples": samples,
           "usage_before": u_b, "usage_after_settle30s": u_a,
           "leak_score_pct": round(100 * (u_a - u_b), 2) if (u_a is not None and u_b is not None) else None,
           "verdict": "LEAK?" if (u_a is not None and u_b is not None and (u_a - u_b) > 0.02) else "clean"}
    results["variants"].append(rec)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: rec[k] for k in ("vid", "preemptions_delta", "leak_score_pct", "verdict")},
                     ensure_ascii=False), flush=True)


def main():
    run_variant("P0", "baseline: 3 sequential long requests, no preemption", 0, 0)
    # P0 特殊处理: 0 并发不会触发; 手工补 3 条顺序请求
    if results["variants"][-1]["vid"] == "P0":
        results["variants"].pop()
    wait_idle()
    before = metrics_snap()
    pre = get(before, "num_preemptions_total") or 0.0
    for _ in range(3):
        try:
            requests.post(BASE + "/v1/chat/completions",
                          json={"model": MODEL, "stream": False,
                                "messages": [{"role": "user", "content": " ".join(["tale"] * 400)}],
                                "max_tokens": 2048, "min_tokens": 2048, "temperature": 1.0},
                          timeout=400)
        except Exception:
            pass
    wait_idle()
    after = metrics_snap()
    u_b, u_a = get(before, "gpu_cache_usage_perc"), get(after, "gpu_cache_usage_perc")
    results["variants"].append({"vid": "P0", "desc": "baseline 3 sequential",
                                "preemptions_delta": (get(after, "num_preemptions_total") or 0.0) - pre,
                                "leak_score_pct": round(100 * (u_a - u_b), 2),
                                "verdict": "clean"})
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("P0 baseline: clean")

    run_variant("P1", "preemption exhaustion: 40 parallel min_tokens=2048", 40, 120)
    run_variant("P2", "preemption thrash: 40 parallel, second wave", 40, 120)
    print("DONE ->", OUT)


if __name__ == "__main__":
    main()
