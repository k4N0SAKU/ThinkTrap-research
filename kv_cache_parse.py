# -*- coding: utf-8 -*-
"""
解析 Ollama serve 日志 (llama.cpp) -> 显存 / KV Cache 时间线

提取事件:
  - updated VRAM available (GPU 显存可用量变化)
  - model load (load_tensors Vulkan buffer = 权重; llama_kv_cache = KV cache)
输出 kv_cache_events.json + 打印时间线摘要

注意: 部分 llama.cpp 裸输出行无 time= 前缀，时间戳沿用最近的有 time= 行。
"""

import re
import json
import sys
from datetime import datetime

LOG_FILE = sys.argv[1] if len(sys.argv) > 1 else \
    "C:/Users/27471/AppData/Local/Temp/trae-agent-toolhost/jobs/job-a388221db3734139b363e6c8569abeab/output.log"
OUT_FILE = "kv_cache_events.json"


def parse_time(s):
    m = re.match(r"time=(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", s)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").timestamp()
    return None


def parse():
    events = []
    cur_load = None
    last_ts = None

    with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            ts = parse_time(line)
            if ts is not None:
                last_ts = ts

            # 1) GPU 显存可用量更新 (updated VRAM 调度事件, 有 time= 前缀)
            if ts is not None:
                m = re.search(r'msg="updated VRAM based on existing loaded models".*?available="([\d.]+) GiB"', line)
                if m:
                    events.append({"ts": ts, "type": "vram", "available_gb": float(m.group(1))})
                    continue
                # 启动时的初始 gpu memory 行
                m = re.search(r'msg="gpu memory".*?available="([\d.]+) GiB" free="([\d.]+) GiB"', line)
                if m and not events:
                    events.append({"ts": ts, "type": "vram", "available_gb": float(m.group(2))})
                    continue

            # 2) 模型加载开始 (裸输出, 用 last_ts)
            m = re.search(r"load_model: loading model '(\S+)'", line)
            if m:
                cur_load = {"blob": m.group(1), "ts": last_ts or 0}
                events.append({"ts": last_ts or 0, "type": "load_start", "blob": m.group(1)})
                continue

            # 3) 模型权重 buffer (无前缀, 关联 cur_load)
            m = re.search(r"Vulkan0 model buffer size =\s*([\d.]+) MiB", line)
            if m and cur_load:
                cur_load["weights_mib"] = float(m.group(1))
                events.append({"ts": last_ts or cur_load["ts"], "type": "weights",
                               "blob": cur_load["blob"], "weights_mib": float(m.group(1))})
                continue

            # 4) KV cache 分配 (无前缀, 关联 cur_load)
            m = re.search(r"llama_kv_cache: size =\s*([\d.]+) MiB \(\s*(\d+) cells", line)
            if m and cur_load:
                cur_load.setdefault("kv_caches", []).append({
                    "ts": last_ts or cur_load["ts"], "mib": float(m.group(1)), "cells": int(m.group(2))})
                events.append({"ts": last_ts or cur_load["ts"], "type": "kv",
                               "blob": cur_load["blob"], "mib": float(m.group(1)),
                               "cells": int(m.group(2))})
                continue

            # 5) 模型加载完成 (有 time= 前缀)
            if ts is not None:
                m = re.search(r"srv\s+llama_server: model loaded", line)
                if m and cur_load:
                    cur_load["loaded_ts"] = ts
                    events.append({"ts": ts, "type": "load_done", "blob": cur_load["blob"]})
                    cur_load = None
                    continue

            # 6) 卸载
            if ts is not None:
                m = re.search(r"llama_server.*unload|unloading model", line)
                if m:
                    events.append({"ts": ts, "type": "unload"})
                    continue

    events.sort(key=lambda e: e["ts"])
    t0 = events[0]["ts"] if events else 0

    print("=== 显存/KV Cache 事件时间线 ===")
    for e in events:
        rel = round(e["ts"] - t0, 1)
        if e["type"] == "vram":
            print(f"{rel:>8.1f}s [VRAM ] available = {e['available_gb']} GiB")
        elif e["type"] == "load_start":
            print(f"{rel:>8.1f}s [LOAD ] {e['blob'].split('-')[-1][:16]}")
        elif e["type"] == "weights":
            print(f"{rel:>8.1f}s [WEIGHT] {e['weights_mib']:.1f} MiB")
        elif e["type"] == "kv":
            print(f"{rel:>8.1f}s [KV   ] {e['mib']:.1f} MiB ({e['cells']} cells)")
        elif e["type"] == "load_done":
            print(f"{rel:>8.1f}s [DONE ]")
        elif e["type"] == "unload":
            print(f"{rel:>8.1f}s [UNLOAD]")

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump({"t0": t0, "events": events}, f, ensure_ascii=False, indent=2)
    print(f"\nsaved -> {OUT_FILE}  ({len(events)} events)")


if __name__ == "__main__":
    parse()
