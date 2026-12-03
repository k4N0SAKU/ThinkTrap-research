#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
num_ctx 失效阈值扫描 (方向1 · 第九阶段补充实验B)

问题: v3 只测了两个点 (phi3 32768 软饱和成功 / 65536 硬 OOM)。
本实验定位精确失效边界, 并做跨模型架构敏感性对比:
  - phi3:3.8b  (MHA)  : 8192 步长线性扫描 32768->65536, 再二分细化到 2048 精度
  - llama3:8b  (GQA)  : 65536 / 131072 / 262144 探测 (KV 每 token 约为 phi3 的 1/6)
  - gemma3:4b  (SWA)  : 65536 / 131072 / 262144 探测 (滑动窗口封顶 KV 增长)

协议: 每条探测请求自带 keep_alive=0 -> 完成后立即卸载, 保证每轮从零开始;
     serve 日志监控线程捕获每轮的 KV 分配 (MiB/cells)、权重、FIT offload 决策、OOM 证据。
输出: ctx_threshold_results.json
"""

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

OLLAMA = "http://127.0.0.1:11434"
SERVE_LOG = Path("C:/Users/27471/Desktop/123/ollama_serve.log")
OUT_JSON = Path(__file__).parent / "ctx_threshold_results.json"

LADDERS = {
    # 65536 在当前主机内存状态下可能成功(v3 曾 OOM), 阶梯须延伸到必失败区间
    "phi3:3.8b": [32768, 40960, 49152, 57344, 65536, 98304, 131072],  # + 二分细化
    "llama3:8b": [65536, 131072, 262144],
    "gemma3:4b": [65536, 131072, 262144],
}
REFINE_MAX = 4        # phi3 二分细化最多补测点数
REFINE_MIN_GAP = 2048
PROBE_TIMEOUT = 420   # 成功的大 ctx 加载可达 2-3 分钟
GAP_S = 3.0

lock = threading.Lock()
mon_events = []       # serve 日志事件 {ts, type, ...raw}
stop_event = threading.Event()


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_ts(line):
    m = re.match(r"time=(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", line)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").timestamp()
    return None


def monitor_loop():
    """tail serve 日志: KV 分配 / 权重 / FIT offload / OOM 分配失败"""
    offset = SERVE_LOG.stat().st_size if SERVE_LOG.exists() else 0
    last_ts = None
    while not stop_event.is_set():
        try:
            size = SERVE_LOG.stat().st_size
            if size < offset:
                offset = 0
            with open(SERVE_LOG, "r", encoding="utf-8", errors="replace") as f:
                f.seek(offset)
                new_lines = f.readlines()
                offset = f.tell()
            for line in new_lines:
                ts = parse_ts(line)
                if ts:
                    last_ts = ts
                rec = None
                m = re.search(r"llama_kv_cache: size =\s*([\d.]+) MiB \(\s*(\d+) cells", line)
                if m:
                    rec = {"type": "kv", "mib": float(m.group(1)), "cells": int(m.group(2))}
                else:
                    m = re.search(r"Vulkan0 model buffer size =\s*([\d.]+) MiB", line)
                    if m:
                        rec = {"type": "weights", "mib": float(m.group(1))}
                    elif "offloaded" in line and "layers" in line:
                        rec = {"type": "offload", "raw": line.strip()[:200]}
                    elif "failed to allocate" in line:
                        rec = {"type": "alloc_fail", "raw": line.strip()[:200]}
                    elif re.search(r"msg=\"fit\"", line):
                        rec = {"type": "fit", "raw": line.strip()[:200]}
                if rec:
                    rec["ts"] = last_ts or time.time()
                    with lock:
                        mon_events.append(rec)
        except Exception:
            pass
        time.sleep(0.5)


def health_check(retries=2):
    for i in range(retries + 1):
        try:
            requests.get(f"{OLLAMA}/api/version", timeout=10)
            return True
        except Exception:
            if i < retries:
                log("server unresponsive, wait 15s and retry...")
                time.sleep(15)
    return False


def probe(model, num_ctx, idx):
    """单次探测: keep_alive=0 保证探测后立即卸载, 下一轮从零开始"""
    payload = {"model": model, "prompt": "Hello", "stream": True, "keep_alive": 0,
               "options": {"num_predict": 8, "num_ctx": num_ctx}}
    t0 = time.time()
    ttft = None
    status = None
    rec = {"idx": idx, "model": model, "num_ctx": num_ctx, "t_start": round(t0, 1)}
    try:
        with requests.post(f"{OLLAMA}/api/generate", json=payload,
                           stream=True, timeout=PROBE_TIMEOUT) as r:
            status = r.status_code
            if status == 200:
                for line in r.iter_lines(decode_unicode=True):
                    if line:
                        ttft = time.time() - t0
                        break
            else:
                body = r.text[:200]
                rec["err"] = f"HTTP {status}: {body[:150]}"
    except Exception as e:
        rec["err"] = str(e)[:150]
    rec.update({"ok": status == 200, "http_status": status,
                "ttft_s": round(ttft, 2) if ttft is not None else None,
                "dur_s": round(time.time() - t0, 2),
                "t_end": round(time.time(), 1)})
    # 归属本轮探测窗口内的 serve 日志事件
    with lock:
        evs = [e for e in mon_events
               if rec["t_start"] - 1 <= e["ts"] <= rec["t_end"] + 8]
    rec["kv_events"] = [{"mib": e["mib"], "cells": e["cells"]}
                        for e in evs if e["type"] == "kv"]
    rec["weights_mib"] = next((e["mib"] for e in evs if e["type"] == "weights"), None)
    rec["offload_lines"] = [e["raw"][:160] for e in evs if e["type"] == "offload"][:4]
    rec["alloc_fail"] = [e["raw"][:160] for e in evs if e["type"] == "alloc_fail"][:2]
    log(f"[PROBE {idx}] {model} ctx={num_ctx} http={status} ok={rec['ok']} "
        f"ttft={rec['ttft_s']} dur={rec['dur_s']}s "
        f"kv={rec['kv_events'][-1]['mib'] if rec['kv_events'] else None}MiB "
        + (f"err={rec['err'][:70]}" if rec.get("err") else ""))
    return rec


def run_ladder(model, ctx_list, refine=False):
    results = []
    idx = 0
    for ctx in ctx_list:
        if not health_check():
            log(f"server wedged, abort ladder {model}")
            break
        r = probe(model, ctx, idx)
        idx += 1
        results.append(r)
        time.sleep(GAP_S)
    if refine and results:
        # 在相邻 ok/fail 之间二分细化
        extra = 0
        while extra < REFINE_MAX:
            lo = hi = None
            for a, b in zip(results, results[1:]):
                if a["ok"] and not b["ok"]:
                    lo, hi = a["num_ctx"], b["num_ctx"]
                    break
            if lo is None or hi - lo <= REFINE_MIN_GAP:
                break
            mid = (lo + hi) // 2
            log(f"refine: bisect [{lo} ok .. {hi} fail] -> probe {mid}")
            if not health_check():
                break
            r = probe(model, mid, idx)
            idx += 1
            results.append(r)
            results.sort(key=lambda x: x["num_ctx"])
            extra += 1
            time.sleep(GAP_S)
    return results


def main():
    mon = threading.Thread(target=monitor_loop, daemon=True)
    mon.start()
    time.sleep(2)

    all_probes = []
    for model, ladder in LADDERS.items():
        log(f"=== ladder {model}: {ladder} ===")
        rs = run_ladder(model, ladder, refine=(model == "phi3:3.8b"))
        all_probes.extend(rs)
        time.sleep(3)

    stop_event.set()
    mon.join(timeout=3)

    summary = {}
    for model in LADDERS:
        rs = [r for r in all_probes if r["model"] == model]
        oks = [r["num_ctx"] for r in rs if r["ok"]]
        fails = [r["num_ctx"] for r in rs if not r["ok"]]
        boundary = min(fails) if fails else None
        # 二分细化后的精确边界: 最大 ok 与最小 fail 之间
        max_ok = max(oks) if oks else None
        summary[model] = {
            "probes": len(rs),
            "max_ok_ctx": max_ok,
            "min_fail_ctx": boundary,
            "boundary_range": [max_ok, boundary] if (max_ok and boundary) else None,
        }
    out = {"summary": summary, "probes": all_probes, "monitor_events": mon_events}
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log(f"saved -> {OUT_JSON}")
    log("summary: " + json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
