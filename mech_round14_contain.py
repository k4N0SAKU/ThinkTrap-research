#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
机理研究第十四轮 v2：会话预算遏制仿真（事件循环修正版）。

修正：攻击流在请求完成后立即重提交（持续轰炸），会话预算耗尽后静默至窗口重置。
调度：FCFS1（Ollama 默认 num_parallel=1）/ PS16（连续批处理）。
防御：none / cap512 / budget{256,512,1024,2048} / gate。
攻击：k 流；栈 = llama.cpp 实测重尾分布 / HF 无界（4096）。
指标：正常用户 mean/P95 时延、成功率（600s 窗）。
"""

import json
import random
import statistics
from pathlib import Path

WS = Path(r"C:\Users\27471\Desktop\123")
OUT = WS / "mech_results" / "round14_contain"
OUT.mkdir(parents=True, exist_ok=True)

C = 11.0
NORMAL_TOK = 4.0
WINDOW = 600.0
REPS = 8
CONC_PS = 16
ATTACK_LLAMA = [908, 90, 1171, 93, 766, 52, 86, 76, 94]
NORMAL_RATE = 0.5

def log(msg):
    print(msg, flush=True)

def simulate(scheduler, cap, budget, k_attack, attack_dist, rng, attacker_evades=True):
    """budget=None 表示无会话预算。attacker_evades=True 表示门被绕过（自采样噪声）。"""
    normal_arr = []
    t = 0.0
    while t < WINDOW:
        t += rng.expovariate(NORMAL_RATE)
        if t <= WINDOW:
            normal_arr.append(t)

    # 攻击流状态
    used = [0.0] * k_attack
    reset_at = [0.0] * k_attack
    next_submit = [0.1 + 0.3 * s for s in range(k_attack)]

    # 请求队列：FCFS 用 slot_end 顺序处理；PS 用活跃集
    normal_q = list(normal_arr)
    ni = 0
    slot_end = 0.0
    active = []          # PS: [remain, arrive, kind, sid]
    lat_N, total_N, done_N = [], 0, 0
    horizon = WINDOW + 120.0

    # 主循环：时间 = 正常到达与攻击提交的合并时间线（FCFS 用 slot 顺序；PS 步进）
    if scheduler == "FCFS1":
        # 攻击请求生成器：按流推进
        def gen_attack_requests():
            """生成 (submit_time, tokens) 流水，直到预算耗尽（静默至重置）或超窗。"""
            out = []
            for sid in range(k_attack):
                t_sub = next_submit[sid]
                while t_sub < WINDOW:
                    if budget is not None and t_sub >= reset_at[sid] + 300:
                        used[sid] = 0.0
                        reset_at[sid] = t_sub
                    if budget is not None and used[sid] >= budget:
                        # 静默到重置
                        t_sub = max(t_sub, reset_at[sid] + 300)
                        continue
                    tok = (rng.choice(attack_dist) if attack_dist != "HF" else 4096.0)
                    tok = min(tok, cap)
                    out.append((t_sub, tok, sid))
                    used[sid] += tok
                    t_sub += tok / C  # 完成即重提交（FCFS 下真实提交会被排队，占用等价）
            return out
        attack_reqs = sorted(gen_attack_requests())
        ai = 0
        # 合并时间线：正常用户到达 + 攻击请求提交；slot 顺序服务
        timeline = []
        for a in normal_arr:
            timeline.append((a, "N", NORMAL_TOK, -1))
        for ts, tok, sid in attack_reqs:
            timeline.append((ts, "A", tok, sid))
        timeline.sort(key=lambda e: e[0])
        for arr, kind, tok, sid in timeline:
            start = max(arr, slot_end)
            end = start + tok / C
            slot_end = end
            if kind == "N":
                lat = end - arr
                lat_N.append(lat); total_N += 1
                if lat <= 30:
                    done_N += 1
        return {"mean_lat": statistics.mean(lat_N) if lat_N else None,
                "p95_lat": sorted(lat_N)[int(0.95 * len(lat_N)) - 1] if lat_N else None,
                "success": done_N / total_N if total_N else None}
    # PS16：时间步进
    else:
        # 攻击请求流水：预生成（预算内连续重提交）
        attack_reqs = []
        for sid in range(k_attack):
            t_sub = 0.1 + 0.3 * sid
            while t_sub < WINDOW:
                if budget is not None and t_sub >= reset_at[sid] + 300:
                    used[sid] = 0.0
                    reset_at[sid] = t_sub
                if budget is not None and used[sid] >= budget:
                    t_sub = max(t_sub, reset_at[sid] + 300)
                    continue
                tok = (rng.choice(attack_dist) if attack_dist != "HF" else 4096.0)
                tok = min(tok, cap)
                attack_reqs.append((t_sub, tok, sid))
                used[sid] += tok
                # PS 下完成时间取决于共享，近似用 tok/(C*k) 保守推进
                t_sub += tok / (C / k_attack)
        events = [(a, NORMAL_TOK, "N", -1) for a in normal_arr] + \
                 [(ts, tok, "A", sid) for ts, tok, sid in attack_reqs]
        events.sort(key=lambda e: e[0])
        i = 0
        t = 0.0
        dt = 0.2
        while t < horizon:
            while i < len(events) and events[i][0] <= t:
                arr, tok, kind, sid = events[i]; i += 1
                if len(active) < CONC_PS:
                    active.append([tok, arr, kind, sid])
                elif kind == "N":
                    total_N += 1  # 并发溢出 = 失败
            if active:
                share = C * dt / len(active)
                for r in active:
                    r[0] -= share
                for r in [r for r in active if r[0] <= 0]:
                    active.remove(r)
                    if r[2] == "N":
                        lat = t + dt - r[1]
                        lat_N.append(lat); total_N += 1
                        if lat <= 30:
                            done_N += 1
            t += dt
        return {"mean_lat": statistics.mean(lat_N) if lat_N else None,
                "p95_lat": sorted(lat_N)[int(0.95 * len(lat_N)) - 1] if lat_N else None,
                "success": done_N / total_N if total_N else None}

DEFENSES = [
    ("none", 4096, None),
    ("cap512", 512, None),
    ("budget256", 4096, 256),
    ("budget512", 4096, 512),
    ("budget1024", 4096, 1024),
    ("budget2048", 4096, 2048),
    ("cap512+budget512", 512, 512),
]

rows = []
for scheduler in ["FCFS1", "PS16"]:
    for stack, dist in [("llama.cpp", ATTACK_LLAMA), ("HF_unbounded", "HF")]:
        for dname, cap, budget in DEFENSES:
            for k in [1, 2, 4]:
                ms, ss = [], []
                for rep in range(REPS):
                    rng = random.Random(hash((scheduler, stack, dname, k, rep)) & 0xffff)
                    # gate 已在第八/十轮证明可被绕过 → 最坏场景全部按 evaded 处理，
                    # 即攻击请求恒可达（gate 不单独建模仿olding）
                    r = simulate(scheduler, cap, budget, k, dist, rng)
                    ms.append(r["mean_lat"]); ss.append(r["success"])
                rows.append({"sched": scheduler, "stack": stack, "defense": dname, "k": k,
                             "mean_lat": round(statistics.mean(ms), 2),
                             "success": round(statistics.mean(ss), 3)})
                log(f"{scheduler:6s} {stack:12s} {dname:18s} k={k}: "
                    f"mean={rows[-1]['mean_lat']:8.2f}s success={rows[-1]['success']:.0%}")

with open(OUT / "containment_sim_v2.json", "w", encoding="utf-8") as f:
    json.dump(rows, f, indent=1)
log("=== 第十四轮 v2 完成 ===")
