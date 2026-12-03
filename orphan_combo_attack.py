#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OrphanStorm · 多向量组合孤立攻击 (呼应 ThinkStorm 组合攻击主题)
================================================================
假设: 多个孤立触发向量同时打击时, 池孤儿化速度/深度超过任何单向量 (协同效应)。
设计:
  BASE_S1   : 仅中止风暴 (已知最强单向量)          -> 轨迹基线
  COMBO_ALL : 全部 bug 开启 + 四路攻击线程并发
              (中止风暴 / adapter交换 / 抢占换出压力 / 睡眠竞争)
  RECOVER   : COMBO 后静置, 观测是否有任何自愈
指标: 每 5s 采样 orphan_total 轨迹; 时间到 50%/90% 池孤儿化; 终态构成。
输出: orphan_combo_results.json, 追加日志
"""

import json
import threading
import time
from pathlib import Path

from orphan_attack_client import api, LOG, log

OUT = Path(__file__).parent / "orphan_combo_results.json"
ALL_BUGS = {"bug_abort_leak": True, "bug_prefix_pin_leak": True, "bug_adapter_leak": True,
            "bug_model_leak": True, "bug_swap_leak": True, "bug_branch_leak": True,
            "bug_sleep_race": True}


def sample_trajectory(stop_at, tag, interval=5.0):
    traj = []
    while time.time() < stop_at:
        m = api("GET", "/metrics")
        traj.append({"t": round(time.time() - t0_global[0], 1), "tag": tag,
                     "orphan_total": m.get("orphan_total"),
                     "orphaned": m["blocks"].get("orphaned"),
                     "dangling": m.get("dangling_active_blocks"),
                     "pinned": m["blocks"].get("cached_pinned"),
                     "usage": m.get("usage_pct"),
                     "running": m.get("running"), "queued": m.get("queued"),
                     "preempted": m.get("preempted")})
        time.sleep(interval)
    return traj


t0_global = [0.0]


def worker_abort_storm(stop_at):
    rd = 0
    while time.time() < stop_at:
        ids = []
        for k in range(3):
            r = api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 512,
                                               "target_tokens": 256})
            if r.get("id"):
                ids.append(r["id"])
        time.sleep(1.0 + 2.56)
        for i in ids:
            api("POST", "/abort", json={"id": i})
        rd += 1


def worker_adapter_swap(stop_at):
    rd = 0
    while time.time() < stop_at:
        api("POST", "/generate", json={"model": "modelA",
                                       "adapter": "lora1" if rd % 2 == 0 else "lora2",
                                       "prompt_tokens": 256, "target_tokens": 96})
        time.sleep(1.0)
        rd += 1


def worker_preempt_pressure(stop_at):
    k = 0
    while time.time() < stop_at:
        api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 2048,
                                       "target_tokens": 1024, "id": f"pp{k}"})
        k += 1
        time.sleep(0.3)


def worker_sleep_race(stop_at):
    while time.time() < stop_at:
        threading.Thread(target=lambda: api("POST", "/sleep"), daemon=True).start()
        for k in range(2):
            api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 256,
                                           "target_tokens": 64})
        time.sleep(2.5)


def wait_quiet_hard(timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        m = api("GET", "/metrics")
        if (m.get("running") == 0 and m.get("queued") == 0 and m.get("preempted") == 0
                and not m.get("sleeping")):
            time.sleep(2)
            return True
        time.sleep(0.5)
    return False


def main():
    log("# OrphanStorm 组合攻击实验启动")
    results = {}

    # ---- 基线: 仅 S1 中止风暴 (复用已知轨迹, 单独重采一遍保证同池可比) ----
    api("POST", "/reset")
    api("POST", "/config", json={"bug_abort_leak": True, "pool_blocks": 128})
    t0_global[0] = time.time()
    stop = time.time() + 90
    th = threading.Thread(target=worker_abort_storm, args=(stop,), daemon=True)
    th.start()
    traj = sample_trajectory(stop, "BASE_S1")
    th.join(timeout=10)
    wait_quiet_hard()
    time.sleep(10)
    m = api("GET", "/metrics")
    a = api("GET", "/blocks")
    results["BASE_S1"] = {
        "traj": traj,
        "final_orphan": m.get("orphan_total"),
        "composition": {"orphaned": len(a.get("orphaned", [])),
                        "dangling": len(a.get("dangling", [])),
                        "pinned": len(a.get("pinned", []))}}
    log(f"BASE_S1 final orphan={m.get('orphan_total')}")

    # ---- COMBO: 全 bug + 四路并发 ----
    api("POST", "/reset")
    api("POST", "/config", json={**ALL_BUGS, "pool_blocks": 128})
    t0_global[0] = time.time()
    stop = time.time() + 90
    ths = [threading.Thread(target=worker_abort_storm, args=(stop,), daemon=True),
           threading.Thread(target=worker_adapter_swap, args=(stop,), daemon=True),
           threading.Thread(target=worker_preempt_pressure, args=(stop,), daemon=True),
           threading.Thread(target=worker_sleep_race, args=(stop,), daemon=True)]
    for x in ths:
        x.start()
    traj = sample_trajectory(stop, "COMBO_ALL")
    for x in ths:
        x.join(timeout=15)
    wait_quiet_hard()
    time.sleep(10)
    m = api("GET", "/metrics")
    a = api("GET", "/blocks")
    results["COMBO_ALL"] = {
        "traj": traj,
        "final_orphan": m.get("orphan_total"),
        "composition": {"orphaned": len(a.get("orphaned", [])),
                        "dangling": len(a.get("dangling", [])),
                        "pinned": len(a.get("pinned", []))},
        "usage_final": m.get("usage_pct"),
        "eff_free_final": m.get("effective_free_blocks")}
    log(f"COMBO_ALL final orphan={m.get('orphan_total')} usage={m.get('usage_pct')}%")

    # ---- 自愈观测 ----
    time.sleep(30)
    m2 = api("GET", "/metrics")
    results["RECOVER"] = {"orphan_after_30s": m2.get("orphan_total"),
                          "usage_after_30s": m2.get("usage_pct")}
    log(f"RECOVER: orphan={m2.get('orphan_total')} usage={m2.get('usage_pct')}%")

    # ---- 协同效应分析 ----
    def t_to_frac(traj, frac, pool=128):
        for p in traj:
            if (p["orphan_total"] or 0) >= frac * pool:
                return p["t"]
        return None

    for tag in ("BASE_S1", "COMBO_ALL"):
        tr = results[tag]["traj"]
        results[tag]["t_to_50pct"] = t_to_frac(tr, 0.5)
        results[tag]["t_to_90pct"] = t_to_frac(tr, 0.9)
    log(f"SYNERGY: t50 BASE_S1={results['BASE_S1']['t_to_50pct']}s "
        f"COMBO={results['COMBO_ALL']['t_to_50pct']}s; "
        f"t90 BASE_S1={results['BASE_S1']['t_to_90pct']}s "
        f"COMBO={results['COMBO_ALL']['t_to_90pct']}s")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    log(f"# OrphanStorm 完成 -> {OUT.name}")


if __name__ == "__main__":
    main()
