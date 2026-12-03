# -*- coding: utf-8 -*-
"""
KV Cache 可视化追踪实验 v2 (方向1)

数据源: 实时 tail Ollama serve 日志 (llama.cpp), 提取:
  - updated VRAM available (GPU 显存可用量)
  - llama_kv_cache size (KV cache 分配)
  - load_tensors weights (模型权重占用)
配合客户端请求记录 (TTFT/耗时/成功与否)。

实验阶段 (目标: 打满显存, 观测服务不足):
  S0 基线      : llama3 小 context 短请求
  S1 大context : phi3 16384/32768 ctx, KV cache 膨胀逼近显存上限
  S2 切换风暴  : 三模型交替 + 大 num_ctx, 观测驱逐/排队/失败
  S3 卸载观测  : keep_alive=0 逐个卸载, 观测显存回落
"""

import requests
import time
import json
import threading
import re
import os
from datetime import datetime

OLLAMA = "http://127.0.0.1:11434"
MODELS = ["phi3:3.8b", "gemma3:4b", "llama3:8b"]
VRAM_LIMIT_GB = 15.8
# serve 日志固定路径 (OLLAMA_MAX_LOADED_MODELS=1 重启后重定向到此)
SERVE_LOG = "C:/Users/27471/Desktop/123/ollama_serve.log"
DATA_FILE = "kv_cache_trace_v3.json"

state = {
    "lock": threading.Lock(),
    "samples": [],    # serve 日志事件
    "requests": [],
    "events": [],
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_ts(line):
    m = re.match(r"time=(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", line)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").timestamp()
    return None


def monitor_loop(stop_event):
    """tail serve 日志, 提取显存/KV事件。每秒检查新增行。"""
    offset = 0
    last_ts = None
    while not stop_event.is_set():
        try:
            size = os.path.getsize(SERVE_LOG)
            if size < offset:
                offset = 0  # 日志轮转
            with open(SERVE_LOG, "r", encoding="utf-8", errors="replace") as f:
                f.seek(offset)
                new_lines = f.readlines()
                offset = f.tell()
            for line in new_lines:
                ts = parse_ts(line)
                if ts is not None:
                    last_ts = ts
                rec = None
                if ts is not None:
                    m = re.search(r'msg="gpu memory".*?available="([\d.]+) GiB"', line)
                    if m:
                        rec = {"ts": ts, "type": "vram", "available_gb": float(m.group(1))}
                    else:
                        m = re.search(r"load_model: loading model '(\S+)'", line)
                        if m:
                            rec = {"ts": ts, "type": "load", "blob": m.group(1).split('-')[-1][:12]}
                        else:
                            m = re.search(r"srv\s+llama_server: model loaded", line)
                            if m:
                                rec = {"ts": ts, "type": "load_done"}
                            else:
                                m = re.search(r"llama_server.*(?:unload|unloading model)", line)
                                if m:
                                    rec = {"ts": ts, "type": "unload"}
                else:
                    m = re.search(r"Vulkan0 model buffer size =\s*([\d.]+) MiB", line)
                    if m:
                        rec = {"ts": last_ts or 0, "type": "weights", "mib": float(m.group(1))}
                    else:
                        m = re.search(r"llama_kv_cache: size =\s*([\d.]+) MiB \(\s*(\d+) cells", line)
                        if m:
                            rec = {"ts": last_ts or 0, "type": "kv",
                                   "mib": float(m.group(1)), "cells": int(m.group(2))}
                if rec:
                    with state["lock"]:
                        state["samples"].append(rec)
        except Exception:
            pass
        time.sleep(1.0)


def gen(model, prompt, phase, num_predict=8, num_ctx=None, keep_alive=None, timeout=180):
    payload = {"model": model, "prompt": prompt, "stream": True,
               "options": {"num_predict": num_predict}}
    if num_ctx:
        payload["options"]["num_ctx"] = num_ctx
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    t0 = time.time()
    ttft = None
    status = None
    try:
        with requests.post(f"{OLLAMA}/api/generate", json=payload, stream=True, timeout=timeout) as r:
            status = r.status_code
            if r.status_code == 200:
                for line in r.iter_lines(decode_unicode=True):
                    if line:
                        ttft = time.time() - t0
                        break
            else:
                # 非 200 先消费错误体,保证连接可复用
                for _ in r.iter_lines(decode_unicode=True):
                    pass
        rec = {"ts": round(t0, 2), "phase": phase, "model": model, "ok": status == 200,
               "http_status": status,
               "ttft_s": round(ttft, 3) if ttft is not None else None,
               "dur_s": round(time.time() - t0, 2), "num_ctx": num_ctx}
        if status != 200:
            rec["err"] = f"HTTP {status}"
        log(f"[REQ] {phase} {model} ctx={num_ctx} http={status} ok={status == 200} "
            f"ttft={rec['ttft_s']} dur={rec['dur_s']}s")
    except Exception as e:
        rec = {"ts": round(t0, 2), "phase": phase, "model": model, "ok": False,
               "ttft_s": None, "dur_s": round(time.time() - t0, 2),
               "err": str(e)[:100], "num_ctx": num_ctx}
        log(f"[REQ] {phase} {model} ctx={num_ctx} FAIL: {str(e)[:80]}")
    with state["lock"]:
        state["requests"].append(rec)
    return rec


def ev(phase, msg):
    with state["lock"]:
        state["events"].append({"ts": round(time.time(), 2), "phase": phase, "msg": msg})
    log(f"[EVENT] {phase}: {msg}")


def run_stage0(stop_event):
    ev("S0", "baseline llama3 4096")
    gen("llama3:8b", "Hello", "S0")
    time.sleep(3)
    gen("llama3:8b", "Hello", "S0")
    time.sleep(3)


def run_stage1(stop_event):
    ev("S1", "phi3 big context 32768 -> 65536 (KV inflate, force VRAM)")
    for ctx in (32768, 65536):
        ev("S1", f"phi3 num_ctx={ctx}")
        gen("phi3:3.8b", "Hello", "S1", num_ctx=ctx)
        time.sleep(3)
    ev("S1", "phi3 context inflate done")


def switching_worker(stop, wid, phase, num_ctx, interval):
    idx = 0
    while not stop.is_set():
        m = MODELS[idx % len(MODELS)]
        idx += 1
        gen(m, "Hello", phase, num_predict=8, num_ctx=num_ctx)
        time.sleep(interval)


def run_stage2(stop_event):
    ev("S2", "switching storm 2 workers ctx=16384")
    stop = threading.Event()
    workers = [threading.Thread(target=switching_worker, args=(stop, i, "S2", 16384, 1.0), daemon=True)
               for i in range(2)]
    for w in workers:
        w.start()
    time.sleep(75)
    stop.set()
    for w in workers:
        w.join(timeout=5)
    ev("S2", "switching storm done")


def run_stage3(stop_event):
    ev("S3", "unload curve: load each model, then keep_alive=0, watch fallback")
    for m in MODELS:
        ev("S3", f"load {m} resident")
        gen(m, "Hello", "S3")
        time.sleep(4)
        ev("S3", f"unload {m} with keep_alive=0, watch 45s")
        gen(m, "Hello", "S3", keep_alive=0)
        time.sleep(45)
    ev("S3", "unload curve done")


def main():
    stop_event = threading.Event()
    monitor = threading.Thread(target=monitor_loop, args=(stop_event,), daemon=True)
    monitor.start()
    time.sleep(2)

    for fn in (run_stage0, run_stage1, run_stage2, run_stage3):
        fn(stop_event)
        time.sleep(3)

    stop_event.set()
    monitor.join(timeout=5)

    reqs = state["requests"]
    by_phase = {}
    for r in reqs:
        by_phase.setdefault(r["phase"], []).append(r)
    summary = {}
    for ph, rs in by_phase.items():
        oks = [r for r in rs if r["ok"]]
        ttf = [r["ttft_s"] for r in oks if r.get("ttft_s")]
        dur = [r["dur_s"] for r in oks]
        summary[ph] = {
            "total": len(rs), "ok": len(oks),
            "ok_rate": round(len(oks) / len(rs), 3) if rs else 0,
            "avg_ttft_s": round(sum(ttf) / len(ttf), 3) if ttf else None,
            "max_ttft_s": round(max(ttf), 3) if ttf else None,
            "max_dur_s": round(max(dur), 3) if dur else None,
            "fail_errors": [r.get("err") for r in rs if not r["ok"]][:5],
        }

    vram_events = [s for s in state["samples"] if s["type"] == "vram"]
    kv_events = [s for s in state["samples"] if s["type"] == "kv"]
    report = {
        "vram_limit_gb": VRAM_LIMIT_GB,
        "summary": summary,
        "vram_events": vram_events,
        "kv_events": kv_events,
        "samples": state["samples"],
        "requests": reqs,
        "events": state["events"],
    }
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    log(f"DATA saved -> {DATA_FILE}")
    log(f"summary: {json.dumps(summary, ensure_ascii=False)}")
    vmin = min([v["available_gb"] for v in vram_events]) if vram_events else None
    vmaxkv = max([v["mib"] for v in kv_events]) if kv_events else None
    log(f"VRAM min available: {vmin} GiB ; max KV cache: {vmaxkv} MiB")


if __name__ == "__main__":
    main()
