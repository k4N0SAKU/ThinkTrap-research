#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
完整卸载回落曲线 · 实时采样 (按 PID 轮询)
对每个模型: 加载 -> 驻留基线(5s) -> keep_alive=0 卸载 -> 每 0.5s 采样 60s。
性能要点: 不用 process_iter 全遍历(Windows 下单次 ~12s), 而是
  ollama.exe 的 children(recursive=True) 找到 llama-server PID 后直接轮询。
指标 (Intel Arc iGPU 无独立显存, Vulkan "显存"即共享系统内存):
  - llama-server WS (Working Set): 物理驻留, 加载后上升, 卸载后进程退出归零
  - system avail: 系统可用内存
输出: vram_reclaim_trace.json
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
OBSERVE_S = 60          # 卸载后观测窗
BASE_S = 5              # 驻留基线
INTERVAL = 0.5          # 采样间隔
OUT_JSON = Path(__file__).parent / "vram_reclaim_trace.json"

stop_event = threading.Event()
samples_lock = threading.Lock()
raw = []                # {t_abs, rss_sum_mb, alive, avail_mb}
RUN_T0 = time.time()    # 脚本启动时刻 (全局时间轴基准)


def llama_server_pids():
    """返回当前 llama-server 子进程 PID 列表 (ollama 直接/间接子进程)"""
    try:
        procs = psutil.Process(OLLAMA_PID).children(recursive=True)
        return [p.pid for p in procs
                if p.name() and p.name().lower().startswith("llama-server")]
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return []


def sampler():
    """轮询已知 llama-server PID 的内存, 每 0.5s"""
    pids = llama_server_pids()
    while not stop_event.is_set():
        total = 0.0
        alive = 0
        for pid in list(pids):
            try:
                total += psutil.Process(pid).memory_info().rss / 1e6
                alive += 1
            except psutil.NoSuchProcess:
                if pid in pids:
                    pids.remove(pid)
        with samples_lock:
            raw.append({"t_abs": time.time(), "t_wall": round(time.time() - RUN_T0, 1),
                        "rss_sum_mb": round(total, 1),
                        "alive": alive,
                        "avail_mb": round(psutil.virtual_memory().available / 1e6, 1)})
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
    models_data = {}
    for model in MODELS:
        print(f"[{model}] loading...", flush=True)
        gen(model)                       # 冷加载
        time.sleep(2)

        with samples_lock:
            raw.clear()
        stop_event.clear()
        th = threading.Thread(target=sampler, daemon=True)
        th.start()

        # 卸载前驻留基线
        time.sleep(BASE_S)
        print(f"[{model}] keep_alive=0 unload...", flush=True)
        unload_t = time.time()
        try:
            gen(model, keep_alive=0)     # 立即卸载
        except Exception as e:
            print(f"[{model}] unload req err: {e}", flush=True)
        time.sleep(OBSERVE_S)
        stop_event.set()
        th.join(timeout=3)

        with samples_lock:
            recs = list(raw)
        recs.sort(key=lambda s: s["t_abs"])
        data = [{"t": round(s["t_abs"] - unload_t, 1),
                 "rss_sum_mb": s["rss_sum_mb"], "avail_mb": s["avail_mb"],
                 "alive": s["alive"]} for s in recs]
        models_data[model] = data

        peak = max((s["rss_sum_mb"] for s in data), default=0)
        alive30 = max((s["alive"] for s in data if s["t"] >= 30), default=0)
        print(f"[{model}] peak={peak:.0f}MB alive30s={alive30} ({len(data)} samples)",
              flush=True)

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"models": models_data}, f, ensure_ascii=False, indent=1)
    print(f"saved -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    run()
