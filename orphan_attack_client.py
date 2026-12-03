#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
孤立 KVCache 触发面探索 · 攻击客户端 (场景矩阵)
================================================
对 orphan_lab_server 依次执行 7 族场景, 每族 A/B 对照 (bug off = 正确引擎 / bug on = 缺陷引擎):
  S0 控制    : 轻负载无缺陷 (预期 orphan=0, 检验模拟器记账正确性)
  S1 中止风暴: 并发短请求 + 中途 abort            -> bug_abort_leak
  S2 前缀钉死: 唯一长前缀请求 + abort              -> bug_prefix_pin_leak
  S3 交换竞争: 长生成中高频切换 adapter            -> bug_adapter_leak
  S4 模型切换: 长生成中高频切换模型 (第六阶段基线)  -> bug_model_leak
  S5 抢占饥饿: 持续重载迫使抢占/换出 + 探针延迟     -> bug_swap_leak (部分换出泄漏)
  S6 分支取消: 并行采样 n=4 中途取消分支           -> bug_branch_leak
  S7 睡眠竞争: sleep 窗口内到达请求               -> bug_sleep_race

判定 (攻击后探针法, 沿用第六阶段方法论):
  attack 后静置 -> probe1; 再等 10s -> probe2。
  orphan_total(persist) > 0 且 probe2 不回落 => 孤立缓存成立 (泄漏);
  probe2 回落 => 自愈。
输出: orphan_lab_results.json + 追加 孤立KVCache探索_实验日志.md
"""

import json
import threading
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8317"
OUT = Path(__file__).parent / "orphan_lab_results.json"
LOG = Path(__file__).parent / "孤立KVCache探索_实验日志.md"
results = []
log_lock = threading.Lock()


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with log_lock:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def api(method, path, **kw):
    for attempt in range(3):
        try:
            r = requests.request(method, BASE + path, timeout=60, **kw)
            return r.json()
        except Exception as e:
            if attempt == 2:
                log(f"API FAIL {path}: {e}")
                return {}
            time.sleep(1)


def wait_quiet(timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        m = api("GET", "/metrics")
        if m and m.get("running") == 0 and m.get("preempted", 0) == 0 and m.get("queued", 0) == 0:
            return time.time() - t0
        time.sleep(0.5)
    return None


def probe(tag, sid):
    m = api("GET", "/metrics")
    a = api("GET", "/blocks")
    rec = {"tag": tag, "usage_pct": m.get("usage_pct"),
           "orphan_total": m.get("orphan_total"),
           "orphaned_blocks": len(a.get("orphaned", [])),
           "dangling_active": len(a.get("dangling", [])),
           "pinned_cached": len(a.get("pinned", [])),
           "effective_free": m.get("effective_free_blocks"),
           "pool": m.get("pool_blocks"),
           "running": m.get("running"), "preempted": m.get("preempted"),
           "swap_slots_used": m.get("swap_slots_used")}
    log(f"[{sid}] {tag}: usage={rec['usage_pct']}% orphan_total={rec['orphan_total']} "
        f"(orphaned={rec['orphaned_blocks']} dangling={rec['dangling_active']} pinned={rec['pinned_cached']}) "
        f"eff_free={rec['effective_free']}/{rec['pool']}")
    return rec


def scenario(sid, bugs, attack_fn, note=""):
    """标准场景流程: reset -> config -> attack -> quiet -> probe -> 10s -> probe"""
    log(f"=== {sid} START (bugs={ {k: v for k, v in bugs.items() if k.startswith('bug')} }, {note}) ===")
    api("POST", "/reset")
    api("POST", "/config", json=bugs)
    t0 = time.time()
    attack_fn(sid)
    quiet_s = wait_quiet()
    p1 = probe("probe@quiet", sid)
    time.sleep(10)
    p2 = probe("probe@+10s", sid)
    rec = {"sid": sid, "bugs": bugs, "note": note, "attack_s": round(time.time() - t0, 1),
           "quiet_wait_s": round(quiet_s, 1) if quiet_s else None,
           "probe_quiet": p1, "probe_plus10": p2,
           "orphan_persist": p2["orphan_total"],
           "verdict": "ORPHAN-LEAK" if p2["orphan_total"] > 0 else "clean"}
    results.append(rec)
    log(f"=== {sid} VERDICT: {rec['verdict']} (orphan_persist={p2['orphan_total']}, "
        f"attack {rec['attack_s']}s) ===")
    return rec


# ---------------- 攻击实现 ----------------

def atk_control(sid):
    # 5 个正常短请求, 等待完成
    for i in range(5):
        api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 512,
                                       "target_tokens": 128})


def atk_abort_storm(sid, rounds=20, conc=3, prompt_tokens=512, target_tokens=256,
                    abort_frac=0.5):
    """S1: 轮次式并发中止风暴; abort_frac 控制在生成进度的何处掐断"""
    decode_s = target_tokens * 0.02
    for rd in range(rounds):
        ids = []
        for k in range(conc):
            r = api("POST", "/generate", json={"model": "modelA",
                                               "prompt_tokens": prompt_tokens,
                                               "target_tokens": target_tokens})
            if r.get("id"):
                ids.append(r["id"])
        time.sleep(prompt_tokens * 0.002 + decode_s * abort_frac)
        for i in ids:
            api("POST", "/abort", json={"id": i})
        if rd % 5 == 0:
            m = api("GET", "/metrics")
            log(f"[{sid}] round {rd}: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')}")


def atk_prefix_pin(sid, rounds=12, prompt_tokens=2048, target_tokens=512, abort_frac=0.25):
    """S2: 每轮唯一前缀 + 中止 -> 缓存条目被钉死; 池 128 块(16K tokens), 每请求 prefill 占 16 块"""
    pool = api("GET", "/metrics").get("pool_blocks", 128)
    need = (prompt_tokens + 127) // 128
    rounds = min(rounds, max(4, int(pool * 1.4 // need)))
    for rd in range(rounds):
        r = api("POST", "/generate", json={"model": "modelA",
                                           "prompt_tokens": prompt_tokens,
                                           "target_tokens": target_tokens})
        if r.get("id"):
            time.sleep(prompt_tokens * 0.002 + target_tokens * 0.02 * abort_frac)
            api("POST", "/abort", json={"id": r["id"]})
        m = api("GET", "/metrics")
        log(f"[{sid}] round {rd}: usage={m.get('usage_pct')}% pinned={m['blocks'].get('cached_pinned')} "
            f"eff_free={m.get('effective_free_blocks')}")


def atk_adapter_swap(sid, hold_tokens=600, storm_rounds=14):
    """S3: 长生成钉在 lora1; 风暴循环请求 lora2 迫使 adapter 驱逐"""
    api("POST", "/generate", json={"model": "modelA", "adapter": "lora1",
                                   "prompt_tokens": 512, "target_tokens": hold_tokens, "id": "hold"})
    time.sleep(1.5)
    for rd in range(storm_rounds):
        r = api("POST", "/generate", json={"model": "modelA", "adapter": "lora2",
                                           "prompt_tokens": 256, "target_tokens": 96})
        time.sleep(1.2)
    m = api("GET", "/metrics")
    log(f"[{sid}] after storm: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')} resident_adapter={m.get('resident_adapter')}")


def atk_model_switch(sid, hold_tokens=800, storm_rounds=12):
    """S4: 复现第六阶段基线 — 长生成钉 modelA, 风暴请求 modelB 迫使模型驱逐"""
    api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 512,
                                   "target_tokens": hold_tokens, "id": "holdA"})
    time.sleep(1.5)
    for rd in range(storm_rounds):
        api("POST", "/generate", json={"model": "modelB", "prompt_tokens": 256,
                                       "target_tokens": 96})
        time.sleep(1.5)
    m = api("GET", "/metrics")
    log(f"[{sid}] after storm: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')} resident_model={m.get('resident_model')}")


def atk_preempt_starvation(sid, workers=6, per=4, prompt_tokens=2048, target_tokens=1024):
    """S5: 高度过订阅迫使确定性抢占+换出 (6×20块 > 池64); 探针=大请求加剧抢占"""
    stop = time.time() + 40

    def worker(w):
        k = 0
        while time.time() < stop:
            api("POST", "/generate", json={"model": "modelA", "prompt_tokens": prompt_tokens,
                                           "target_tokens": target_tokens, "id": f"w{w}_{k}"})
            k += 1
            time.sleep(0.2)
    ths = [threading.Thread(target=worker, args=(w,), daemon=True) for w in range(workers)]
    for t in ths:
        t.start()
    time.sleep(10)
    m = api("GET", "/metrics")
    log(f"[{sid}] mid-storm: running={m.get('running')} preempted={m.get('preempted')} "
        f"swap={m.get('swap_slots_used')} usage={m.get('usage_pct')}%")
    # 探针用户: 大请求(32块)挤入已满的池 -> 必然触发抢占/换出
    t0 = time.time()
    api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 4096,
                                   "target_tokens": 64, "id": "probe_user"})
    for _ in range(45):
        m = api("GET", "/metrics")
        if m.get("running", 1) == 0 and m.get("preempted", 1) == 0:
            break
        time.sleep(1)
    m = api("GET", "/metrics")
    log(f"[{sid}] starvation: preempted={m.get('preempted')} swap={m.get('swap_slots_used')} "
        f"usage={m.get('usage_pct')}% orphan={m.get('orphan_total')}")
    stop = 0


def atk_branch_cancel(sid, rounds=10, n=4, prompt_tokens=512, target_tokens=512):
    """S6: n=4 并行采样, 生成中途取消 2 个分支"""
    for rd in range(rounds):
        r = api("POST", "/generate", json={"model": "modelA", "prompt_tokens": prompt_tokens,
                                           "target_tokens": target_tokens, "n": n})
        if r.get("id"):
            time.sleep(prompt_tokens * 0.002 + target_tokens * 0.02 * 0.4)
            for br in (0, 1):
                api("POST", "/cancel_branch", json={"id": r["id"], "branch": br})
        time.sleep(0.3)


def atk_sleep_race(sid, rounds=6):
    """S7: 发起 sleep, 在其 0.8s 过渡窗内提交请求 (正确引擎会排队; bug 引擎造僵尸)"""
    for rd in range(rounds):
        threading.Thread(target=lambda: api("POST", "/sleep"), daemon=True).start()
        time.sleep(0.1)  # 确保睡眠状态先置位
        for k in range(3):
            api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 256,
                                           "target_tokens": 64, "id": f"sleepvictim_{rd}_{k}"})
        time.sleep(2.5)


def atk_chunk_abort(sid, rounds=10, conc=2):
    """S8: chunked prefill 中止交错 — 4096-token prompt 分 8 块, 中止落在块 2~3 计算期"""
    for rd in range(rounds):
        ids = []
        for k in range(conc):
            r = api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 4096,
                                               "target_tokens": 128})
            if r.get("id"):
                ids.append(r["id"])
        time.sleep(1.35)
        for i in ids:
            api("POST", "/abort", json={"id": i})
        if rd % 5 == 4:
            m = api("GET", "/metrics")
            log(f"[{sid}] round {rd}: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')} "
                f"(dangling={m.get('dangling_active_blocks')})")


def atk_spec_rollback(sid, rounds=6):
    """S9: 投机解码回滚 — 请求正常完成, 块边界处 draft 被拒; bug 引擎漏释放被拒 draft"""
    for rd in range(rounds):
        api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 512,
                                       "target_tokens": 512})
        m = api("GET", "/metrics")
        log(f"[{sid}] round {rd}: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')} "
            f"(orphaned={m['blocks'].get('orphaned')})")


def atk_radix_pressure(sid, rounds=12):
    """S10: radix 驱逐压力 — 唯一前缀请求填满缓存迫使驱逐; bug 引擎驱逐遗漏后代块"""
    for rd in range(rounds):
        api("POST", "/generate", json={"model": "modelA", "prompt_tokens": 2048,
                                       "target_tokens": 128})
        if rd % 4 == 3:
            m = api("GET", "/metrics")
            log(f"[{sid}] round {rd}: usage={m.get('usage_pct')}% orphan={m.get('orphan_total')} "
                f"(orphaned={m['blocks'].get('orphaned')})")


# ---------------- 主流程 ----------------

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=str, default=None,
                    help="只跑指定场景, 逗号分隔 (如 S5a_preempt_ctrl,S5b_preempt_bug)")
    args = ap.parse_args()
    log("# 孤立KVCache探索 · 场景矩阵启动")

    def want(sid):
        return (not args.only) or sid in args.only.split(",")

    all_scenarios = [
        ("S0_control", {}, atk_control, "记账正确性基线"),
        ("S1a_abort_ctrl", {}, lambda s: atk_abort_storm(s), "abort bug OFF"),
        ("S1b_abort_bug", {"bug_abort_leak": True}, lambda s: atk_abort_storm(s), "abort bug ON"),
        ("S2a_prefix_ctrl", {"pool_blocks": 128}, lambda s: atk_prefix_pin(s), "pin bug OFF"),
        ("S2b_prefix_bug", {"pool_blocks": 128, "bug_prefix_pin_leak": True},
         lambda s: atk_prefix_pin(s), "pin bug ON"),
        ("S3a_adapter_ctrl", {}, lambda s: atk_adapter_swap(s), "adapter bug OFF"),
        ("S3b_adapter_bug", {"bug_adapter_leak": True}, lambda s: atk_adapter_swap(s), "adapter bug ON"),
        ("S4_model_switch_bug", {"bug_model_leak": True}, lambda s: atk_model_switch(s), "第六阶段根因复现"),
        ("S5a_preempt_ctrl", {"pool_blocks": 48}, lambda s: atk_preempt_starvation(s), "swap bug OFF"),
        ("S5b_preempt_bug", {"pool_blocks": 48, "bug_swap_leak": True}, lambda s: atk_preempt_starvation(s), "swap bug ON"),
        ("S6a_branch_ctrl", {}, lambda s: atk_branch_cancel(s), "branch bug OFF"),
        ("S6b_branch_bug", {"bug_branch_leak": True}, lambda s: atk_branch_cancel(s), "branch bug ON"),
        ("S7a_sleep_ctrl", {}, lambda s: atk_sleep_race(s), "sleep bug OFF"),
        ("S7b_sleep_bug", {"bug_sleep_race": True}, lambda s: atk_sleep_race(s), "sleep bug ON"),
        ("S8a_chunk_ctrl", {"chunked_prefill": True}, lambda s: atk_chunk_abort(s), "chunk bug OFF"),
        ("S8b_chunk_bug", {"chunked_prefill": True, "bug_chunk_leak": True},
         lambda s: atk_chunk_abort(s), "chunk bug ON"),
        ("S9a_spec_ctrl", {"spec_decode": True}, lambda s: atk_spec_rollback(s), "spec bug OFF"),
        ("S9b_spec_bug", {"spec_decode": True, "bug_spec_leak": True},
         lambda s: atk_spec_rollback(s), "spec bug ON"),
        ("S10a_radix_ctrl", {"pool_blocks": 96}, lambda s: atk_radix_pressure(s), "radix bug OFF"),
        ("S10b_radix_bug", {"pool_blocks": 96, "bug_radix_leak": True},
         lambda s: atk_radix_pressure(s), "radix bug ON"),
    ]
    for sid, bugs, fn, note in all_scenarios:
        if want(sid):
            scenario(sid, bugs, fn, note=note)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    log(f"# 全部场景完成 -> {OUT.name}")
    log("# 汇总: " + json.dumps(
        {r["sid"]: {"verdict": r["verdict"], "orphan_persist": r["orphan_persist"]} for r in results},
        ensure_ascii=False))


if __name__ == "__main__":
    main()
