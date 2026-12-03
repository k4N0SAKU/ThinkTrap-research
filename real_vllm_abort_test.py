#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实系统验证 · vLLM 连接中止风暴 (孤立KVCache探索 · 真实靶)
==========================================================
靶: WSL2 内 vLLM (CPU 后端) OpenAI 兼容服务, Qwen2.5-0.5B
判定数据源: GET /metrics 的块计数/缓存占用指标 (vllm:*cache*, *num_blocks*, num_seqs*)

实验组 (每组前后采样 metrics, 差分即该变体的净效应):
  V0 基线控制   : N 条完整流式请求 (正常完成)      -> 期望: 回落, 净效应≈0
  V1 解码中止   : 流式收到 K token 后立即断连
  V2 prefill 中止: 发送超长 prompt, 在首 token 前断连
  V3 并行采样中止: n=4 流式请求中途断连
  V4 前缀缓存+中止: --enable-prefix-caching 下重复前缀+中止
  V5 快速循环   : 连接-中止-重连高频循环 (竞争窗口打击)

判定 (攻击后探针法):
  leak_score = cache_usage(+30s 静置后) - cache_usage(攻击前)
  > 2% 且 num_seqs≈0            => 疑似孤立缓存 (leak)
  回落到攻击前水平              => 干净 (修复版 vLLM 的预期结果也是有效负结果)
输出: real_vllm_abort_results.json
"""

import json
import socket
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8000"
OUT = Path(__file__).parent / "real_vllm_abort_results.json"
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
results = []


def metrics_snapshot():
    try:
        txt = requests.get(BASE + "/metrics", timeout=10).text
    except Exception as e:
        return {"error": str(e)[:100]}
    snap = {}
    for line in txt.splitlines():
        if line.startswith("vllm:") and not line.startswith("#"):
            name, _, val = line.rpartition(" ")
            try:
                snap[name] = float(val)
            except ValueError:
                pass
    return snap


def key_metrics(snap):
    def find(*subs):
        for k, v in snap.items():
            if all(s in k for s in subs):
                return v
        return None
    return {
        "cache_usage": find("gpu_cache_usage_perc") or find("kv_cache_usage_perc"),
        "blocks_used": find("cpu_num_blocks_used") or find("gpu_num_blocks_used") or find("num_blocks_used"),
        "blocks_total": find("cpu_num_blocks_total") or find("gpu_num_blocks_total") or find("num_blocks_total"),
        "seqs_running": find("num_requests_running") or find("num_seqs_running"),
        "seqs_waiting": find("num_requests_waiting") or find("num_seqs_waiting"),
    }


def wait_idle(timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = key_metrics(metrics_snapshot())
        if s["seqs_running"] == 0 and s["seqs_waiting"] == 0:
            time.sleep(2)
            return True
        time.sleep(1)
    return False


def stream_gen(prompt_tokens_words, max_tokens, n=1, sock_timeout=8, abort_after=None):
    """建立流式请求; abort_after=N 时收到N个chunk后硬断连(RST风格: 不读完不关好)
    min_tokens=max_tokens 强制长生成(EOS抑制), 保证带载窗口与KV足迹。
    返回 (aborted, got_chunks)"""
    body = json.dumps({
        "model": MODEL, "stream": True, "n": n,
        "messages": [{"role": "user", "content": " ".join(["story"] * prompt_tokens_words)}],
        "max_tokens": max_tokens, "min_tokens": max_tokens,
    })
    req = (f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1:8000\r\n"
           f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}")
    try:
        s = socket.create_connection(("127.0.0.1", 8000), timeout=sock_timeout)
        s.sendall(req.encode())
        got = 0
        buf = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                return False, got
            buf += chunk
            got += 1
            if abort_after is not None and got >= abort_after:
                # 硬断连: SO_LINGER 0 -> RST, 模拟客户端崩溃而非优雅关闭
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
                s.close()
                return True, got
    except Exception:
        return False, got
    finally:
        try:
            s.close()
        except Exception:
            pass


def run_variant(vid, desc, attack_fn, rounds=30):
    print(f"=== {vid} {desc} ===", flush=True)
    wait_idle()
    before = key_metrics(metrics_snapshot())
    t0 = time.time()
    aborted, ok = attack_fn(rounds)
    attack_s = time.time() - t0
    wait_idle()
    p1 = key_metrics(metrics_snapshot())
    time.sleep(30)  # 静置 30s: 给 GC/后台回收机会
    p2 = key_metrics(metrics_snapshot())
    leak_score = None
    if before["cache_usage"] is not None and p2["cache_usage"] is not None:
        leak_score = round(100 * (p2["cache_usage"] - before["cache_usage"]), 2)
    rec = {"vid": vid, "desc": desc, "rounds": rounds, "aborted": aborted, "ok": ok,
           "attack_s": round(attack_s, 1),
           "before": before, "after_quiet": p1, "after_settle30s": p2,
           "leak_score_pct": leak_score,
           "verdict": "LEAK?" if (leak_score or 0) > 2.0 else "clean"}
    results.append(rec)
    print(json.dumps({k: rec[k] for k in ("vid", "aborted", "ok", "leak_score_pct", "verdict")},
                     ensure_ascii=False), flush=True)
    return rec


def v0_baseline(rounds):
    rounds = min(rounds, 3)   # 基线每条165s, 3条足够
    ok = 0
    for _ in range(rounds):
        a, c = stream_gen(64, 2048, abort_after=None)
        ok += (not a)
    return 0, ok


def v1_decode_abort(rounds):
    ab = 0
    for _ in range(rounds):
        a, _ = stream_gen(64, 2048, abort_after=4)
        ab += a
    return ab, 0


def v2_prefill_abort(rounds):
    ab = 0
    for _ in range(rounds):
        a, _ = stream_gen(800, 2000, abort_after=None, sock_timeout=0.35)  # 首token前超时RST
        ab += 1  # 超时断连即中止
    return ab, 0


def v3_parallel_abort(rounds):
    ab = 0
    for _ in range(rounds):
        a, _ = stream_gen(64, 2048, n=4, abort_after=4)
        ab += a
    return ab, 0


def v4_prefix_abort(rounds):
    ab = 0
    for _ in range(rounds):
        a, _ = stream_gen(1024, 2048, abort_after=4)  # 共享长前缀(服务端前缀缓存)
        ab += a
    return ab, 0


def v5_rapid_loop(rounds):
    ab = 0
    for _ in range(rounds * 6):
        a, _ = stream_gen(64, 2048, abort_after=2)
        ab += a
    return ab, 0


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--v5-rounds", type=int, default=10, help="V5 每 6 次循环为一组")
    ap.add_argument("--only", type=str, default=None, help="只跑指定变体, 逗号分隔")
    args = ap.parse_args()
    variants = [
        ("V0", "baseline complete", v0_baseline),
        ("V1", "abort during decode", v1_decode_abort),
        ("V2", "abort during prefill (timeout RST)", v2_prefill_abort),
        ("V3", "abort n=4 parallel sampling", v3_parallel_abort),
        ("V4", "abort with shared long prefix", v4_prefix_abort),
        ("V5", "rapid abort-reconnect loop", v5_rapid_loop),
    ]
    for vid, desc, fn in variants:
        if args.only and vid not in args.only.split(","):
            continue
        try:
            n = args.v5_rounds if vid == "V5" else args.rounds
            run_variant(vid, desc, fn, rounds=n)
        except Exception as e:
            print(f"{vid} FAILED: {e}", flush=True)
            results.append({"vid": vid, "error": str(e)[:200]})
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    print("DONE ->", OUT)


if __name__ == "__main__":
    main()
