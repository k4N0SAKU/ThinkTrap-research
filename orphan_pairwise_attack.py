#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OrphanStorm · 两两协同矩阵 (pairwise synergy)
============================================
4 个可并发向量: A=中止风暴, B=adapter交换, C=抢占换出压力, D=睡眠竞争
6 个两两组合 + 单向量基线(复用), 各 60s:
  synergy = (单向量t50均值的两两调和组合) vs 实测组合t50
  定义: syn = 1 - pair_t50 / mean(single_t50)   (>0 协同, <0 拮抗)
输出: orphan_pairwise_results.json / 孤立KVCache探索_实验日志.md 追加
"""

import json
import threading
import time
from pathlib import Path

from orphan_attack_client import api, log

OUT = Path(__file__).parent / "orphan_pairwise_results.json"
ALL_BUGS = {"bug_abort_leak": True, "bug_adapter_leak": True,
            "bug_swap_leak": True, "bug_sleep_race": True}
POOL = {"pool_blocks": 128}


def t50_of_traj(traj):
    for s in traj:
        if (s.get("orphan_total") or 0) >= 64:
            return s["t"]
    return None


def sample_traj(stop_at, interval=3.0, t0ref=None):
    traj = []
    while time.time() < stop_at:
        m = api("GET", "/metrics")
        traj.append({"t": round(time.time() - (t0ref or time.time()), 1),
                     "orphan_total": m.get("orphan_total"),
                     "usage": m.get("usage_pct")})
        time.sleep(interval)
    return traj


def w_abort(stop_at):
    while time.time() < stop_at:
        ids = []
        for k in range(3):
            r = api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 512,
                                               "target_tokens": 256})
            if r.get("id"):
                ids.append(r["id"])
        time.sleep(3.5)
        for i in ids:
            api("POST", "/abort", json={"id": i})


def w_adapter(stop_at):
    rd = 0
    while time.time() < stop_at:
        api("POST", "/generate", json={"model": "modelA",
                                       "adapter": "lora1" if rd % 2 == 0 else "lora2",
                                       "prompt_tokens": 256, "target_tokens": 96})
        time.sleep(1.0)
        rd += 1


def w_preempt(stop_at):
    k = 0
    while time.time() < stop_at:
        api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 2048,
                                       "target_tokens": 1024, "id": f"pw{k}"})
        k += 1
        time.sleep(0.3)


def w_sleep(stop_at):
    while time.time() < stop_at:
        threading.Thread(target=lambda: api("POST", "/sleep"), daemon=True).start()
        for k in range(2):
            api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 256,
                                           "target_tokens": 64})
        time.sleep(2.5)


WORKERS = {"A": w_abort, "B": w_adapter, "C": w_preempt, "D": w_sleep}


def run_combo(tag, letters, dur=60):
    api("POST", "/reset")
    api("POST", "/config", json={**ALL_BUGS, **POOL})
    t0 = time.time()
    stop = time.time() + dur
    ths = [threading.Thread(target=WORKERS[c], args=(stop,), daemon=True) for c in letters]
    for t in ths:
        t.start()
    traj = sample_traj(stop, 3.0, t0)
    for t in ths:
        t.join(timeout=10)
    # 静置
    for _ in range(90):
        m = api("GET", "/metrics")
        if (m.get("running") == 0 and m.get("queued") == 0
                and m.get("preempted") == 0 and not m.get("sleeping")):
            time.sleep(2)
            break
        time.sleep(0.5)
    m = api("GET", "/metrics")
    t50 = t50_of_traj(traj)
    rec = {"tag": tag, "letters": letters, "t50_s": t50,
           "orphan_final": m.get("orphan_total"), "usage_final": m.get("usage_pct"),
           "attack_s": round(time.time() - t0, 1)}
    log(f"[{tag}] t50={t50} orphan_final={rec['orphan_final']} "
        f"({rec['attack_s']}s)")
    return rec


def main():
    log("# OrphanStorm 两两协同矩阵启动")
    results = []
    pairs = ["AB", "AC", "AD", "BC", "BD", "CD"]
    for pr in pairs:
        results.append(run_combo(f"PAIR_{pr}", list(pr)))
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    log("# 两两协同矩阵完成 -> " + OUT.name)


if __name__ == "__main__":
    main()
