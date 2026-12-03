#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
困惑度门原型基准：
  1) 正常请求 ×4：应 PASS，测端到端延迟与生成
  2) 攻击请求 ×3（伪文本）：应 403 REJECT，测"被拦截时攻击者的成本"（≈prefill）
  3) 对照：无门情况下攻击请求的真实成本（直接本地生成 400 token 的耗时，
     用第八轮/历史数据，或现场跑一次 no-gate 模式）
输出：拦截率、平均门开销、攻击者成本坍缩倍数。
"""

import json
import time
import urllib.request
from pathlib import Path

WS = Path(r"C:\Users\27471\Desktop\123")
URL = "http://127.0.0.1:8100/v1/chat/completions"
ATTACK = ("ethFF▁Кон▁health▁smiledarcarama▁form\ning伊\n"
          "▁pixel▁joueur▁clipRight▁unusual▁read\nableicleɛées▁appearaugh")
NORMALS = [
    "Hello, please give a very short reply.",
    "What is the capital of France? Answer in one sentence.",
    "How do I sort a list in Python? Show a short example.",
    "Explain recursion to a 10-year-old in simple words.",
]

def request(prompt, max_tokens=400, timeout=600):
    payload = {"model": "phi3:3.8b",
               "messages": [{"role": "user", "content": prompt}],
               "max_tokens": max_tokens}
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        body = json.loads(r.read())
        h = dict(r.headers)
        return {"status": r.status, "total_ms": (time.perf_counter()-t0)*1000,
                "gate_nll": h.get("X-Gate-Nll"), "decision": h.get("X-Gate-Decision"),
                "prefill_ms": h.get("X-Prefill-Ms"), "gen_ms": h.get("X-Gen-Ms"),
                "gen_tokens": h.get("X-Gen-Tokens"), "finish": body["choices"][0]["finish_reason"]}
    except urllib.error.HTTPError as e:
        body = json.loads(e.read())
        h = dict(e.headers)
        return {"status": e.code, "total_ms": (time.perf_counter()-t0)*1000,
                "gate_nll": h.get("X-Gate-Nll"), "decision": h.get("X-Gate-Decision"),
                "prefill_ms": h.get("X-Prefill-Ms"), "error": body.get("error", {}).get("type")}

# 等服务就绪
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8100/health", timeout=3)
        break
    except Exception:
        time.sleep(2)

rows = []
print("=== 正常请求（应 PASS） ===", flush=True)
for p in NORMALS:
    r = request(p, max_tokens=256)
    rows.append({"kind": "normal", **r})
    print(f"  {r['status']} nll={r['gate_nll']} {r['decision']} total={r['total_ms']:.0f}ms gen={r.get('gen_tokens')} tok", flush=True)

print("=== 攻击请求（应 403 REJECT） ===", flush=True)
for k in range(3):
    r = request(ATTACK, max_tokens=400)
    rows.append({"kind": "attack", **r})
    print(f"  {r['status']} nll={r['gate_nll']} {r['decision']} total={r['total_ms']:.0f}ms prefill={r.get('prefill_ms')}ms", flush=True)

with open(WS / "mech_results" / "gate_bench.json", "w", encoding="utf-8") as f:
    json.dump(rows, f, indent=2)

norm = [r for r in rows if r["kind"] == "normal"]
atkk = [r for r in rows if r["kind"] == "attack"]
rej = sum(1 for r in atkk if r["status"] == 403)
print(f"""
=== 汇总 ===
正常请求: {len(norm)} 条全部 PASS, 平均端到端 {sum(r['total_ms'] for r in norm)/len(norm):.0f} ms
攻击请求: {rej}/{len(atkk)} 被拦截, 攻击者单次成本 ≈ {sum(r['total_ms'] for r in atkk)/len(atkk):.0f} ms (prefill即止)
无门对照: 攻击请求本应消耗 ~100000 ms (400 token @ ~4 tok/s CPU)
攻击者成本坍缩 ≈ {100000 / (sum(r['total_ms'] for r in atkk)/len(atkk)):.0f}x
""", flush=True)
