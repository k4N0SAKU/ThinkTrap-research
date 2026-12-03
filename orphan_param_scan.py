#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模拟器参数优化扫描 · 中止风暴的泄漏效率曲线
扫描维度 (对 S1b 配置):
  - abort_frac: 0.1 / 0.3 / 0.5 / 0.8 (在生成进度的何处掐断)
  - conc: 1 / 3 / 6 (每轮并发)
  - prompt_tokens: 256 / 512 / 2048
每格 10 轮, 记录 orphan_persist 与 attack_s -> 泄漏效率 = orphan_persist / attack_s
输出: orphan_param_scan.json
"""

import json
import time
from pathlib import Path

from orphan_attack_client import api, atk_abort_storm, scenario, results, LOG

OUT = Path(__file__).parent / "orphan_param_scan.json"
scan = []


def main():
    grid = [(f, c, p) for f in (0.1, 0.3, 0.5, 0.8) for c in (1, 3, 6) for p in (256, 512, 2048)]
    # 36 格太多; 取代表 12 格 (f×c 在 p=512; f×p 在 c=3)
    cells = [(f, 3, 512) for f in (0.1, 0.3, 0.5, 0.8)] + \
            [(0.5, c, 512) for c in (1, 6)] + \
            [(0.5, 3, p) for p in (256, 2048)]
    for f, c, p in cells:
        sid = f"P_f{f}_c{c}_p{p}"
        # 直接复用 scenario 流程 (bug ON)
        api("POST", "/reset")
        api("POST", "/config", json={"bug_abort_leak": True, "pool_blocks": 128})
        t0 = time.time()
        atk_abort_storm(sid, rounds=10, conc=c, prompt_tokens=p, target_tokens=256,
                        abort_frac=f)
        # 等待静止
        for _ in range(60):
            m = api("GET", "/metrics")
            if m.get("running") == 0 and m.get("preempted", 0) == 0 and m.get("queued", 0) == 0:
                break
            time.sleep(0.5)
        m = api("GET", "/metrics")
        orphan = m.get("orphan_total")
        dur = round(time.time() - t0, 1)
        rec = {"sid": sid, "abort_frac": f, "conc": c, "prompt_tokens": p,
               "orphan_persist": orphan, "attack_s": dur,
               "leak_eff": round(orphan / dur, 2) if dur else 0,
               "usage_pct": m.get("usage_pct")}
        scan.append(rec)
        results.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        with open(OUT, "w", encoding="utf-8") as fo:
            json.dump(scan, fo, ensure_ascii=False, indent=1)
    best = max(scan, key=lambda r: r["leak_eff"])
    print(f"BEST: {best['sid']} leak_eff={best['leak_eff']} blocks/s")


if __name__ == "__main__":
    main()
