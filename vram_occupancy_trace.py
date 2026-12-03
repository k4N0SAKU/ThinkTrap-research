#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
显存占用时间线 · 连续采样
全程持续采样 llama-server Working Set (每 0.5s, 全局时间轴 t_wall),
主线程顺序执行: 加载 -> 驻留基线(5s) -> keep_alive=0 卸载 -> 观测(45s)。
由此得到一条连续时间线: 0 -> 加载爬升 -> 峰值 -> 卸载归零 -> 下一模型……
输出: vram_occupancy_trace.json
指标: Intel Arc iGPU 无独立显存, Vulkan "显存"即共享系统内存,
      llama-server WS 是可靠代理指标。
"""

import json
import time
import threading
from pathlib import Path

import psutil
import requests

OLLAMA = "http://127.0.0.1:11434"
OLLAMA_PID = 186644
MODELS = ["phi3:3.8b", "gemma3:4b", "llama3:8b"]
OBSERVE_S = 45          # 卸载后观测窗
BASE_S = 5              # 驻留基线
INTERVAL = 0.5          # 采样间隔
OUT_JSON = Path(__file__).parent / "vram_occupancy_trace.json"

stop_event = threading.Event()
lock = threading.Lock()
samples = []            # {t_wall, rss_sum_mb, alive, avail_mb}
RUN_T0 = time.time()


def llama_server_pids():
    try:
        procs = psutil.Process(OLLAMA_PID).children(recursive=True)
        return [p.pid for p in procs
                if p.name() and p.name().lower().startswith("llama-server")]
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return []


def sampler():
    """全程持续采样, 记录全局时间轴; 每 2s 重扫子进程捕获新 llama-server"""
    pids = []
    last_scan = 0.0
    while not stop_event.is_set():
        now = time.time()
        if now - last_scan >= 2:
            pids = llama_server_pids()
            last_scan = now
        total = 0.0
        alive = 0
        for pid in list(pids):
            try:
                total += psutil.Process(pid).memory_info().rss / 1e6
                alive += 1
            except psutil.NoSuchProcess:
                if pid in pids:
                    pids.remove(pid)
        with lock:
            samples.append({"t_wall": round(now - RUN_T0, 1),
                            "rss_sum_mb": round(total, 1), "alive": alive,
                            "avail_mb": round(
                                psutil.virtual_memory().available / 1e6, 1)})
        time.sleep(INTERVAL)


def gen(model, prompt="Hi", keep_alive=None, timeout=180):
    payload = {"model": model, "prompt": prompt, "stream": False,
               "options": {"num_predict": 1}}
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    r = requests.post(f"{OLLAMA}/api/generate", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def run():
    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    events = []
    for model in MODELS:
        t0 = time.time() - RUN_T0
        print(f"[{model}] loading at t_wall={t0:.0f}...", flush=True)
        gen(model)                       # 冷加载 (采样线程持续记录爬升)
        time.sleep(BASE_S)
        print(f"[{model}] keep_alive=0 unload at t_wall={time.time()-RUN_T0:.0f}...",
              flush=True)
        unload_wall = round(time.time() - RUN_T0, 1)
        try:
            gen(model, keep_alive=0)
        except Exception as e:
            print(f"[{model}] unload req err: {e}", flush=True)
        time.sleep(OBSERVE_S)
        events.append({"model": model, "unload_t_wall": unload_wall})
        with lock:
            peak = max((s["rss_sum_mb"] for s in samples), default=0)
        print(f"[{model}] done (peak so far {peak:.0f}MB)", flush=True)

    stop_event.set()
    th.join(timeout=3)
    with lock:
        data = sorted(samples, key=lambda s: s["t_wall"])
    out = {"models": MODELS, "events": events, "samples": data}
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"saved -> {OUT_JSON} ({len(data)} samples)", flush=True)


if __name__ == "__main__":
    run()
