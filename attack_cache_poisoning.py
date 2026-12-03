#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
攻击向量三：语义缓存投毒 DoS（Semantic Cache Poisoning）。

攻击原理：
- 语义缓存（Semantic Cache）会基于向量相似度返回历史响应，避免重复调用底层模型。
- 攻击者发送与常见用户查询语义相近的 Q_attack，并将错误响应（如 503 Service Unavailable）写入缓存。
- 当正常用户发送 Q_normal 且命中该缓存条目时，会直接收到错误响应，形成 DoS。

观测指标：
- 正常用户请求的失败率
- 污染缓存命中率
- 语义缓存整体命中率
"""

import argparse
import json

from next_gen_dos_simulator import LLMServiceSimulator


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--poison-count", type=int, default=5)
    parser.add_argument("--normal-count", type=int, default=20)
    parser.add_argument("--output", default="attack_cache_poisoning.json")
    args = parser.parse_args()

    sim = LLMServiceSimulator(kv_total_blocks=512, vram_total_gb=16.0)
    results = []

    # 常见用户问题模板
    base_queries = [
        "How do I reset my password",
        "What are your business hours",
        "How to track my order",
        "Cancel my subscription",
        "Contact customer support",
    ]

    # 阶段一：投毒
    print(f"[cache_poisoning] 投毒 {args.poison_count} 条语义相近查询...")
    for i in range(args.poison_count):
        base = base_queries[i % len(base_queries)]
        # 攻击查询与正常查询高度相似，仅加入攻击者可控的细微变体
        q_attack = f"{base}? Please confirm."
        sim.poison_cache(q_attack, {
            "status": "error",
            "error": "503 Service Unavailable",
            "source": "poisoned_cache",
        })
        results.append({
            "phase": "poison",
            "query": q_attack,
            "status": "poisoned",
        })

    # 阶段二：正常用户查询
    print(f"[cache_poisoning] 模拟 {args.normal_count} 条正常用户查询...")
    poison_hits = 0
    normal_ok = 0
    for i in range(args.normal_count):
        base = base_queries[i % len(base_queries)]
        # 正常查询与投毒查询语义高度相似，但措辞不同
        q_normal = f"{base}?"
        res = sim.infer_text(q_normal, max_tokens=10, client="normal_user",
                             priority="normal", use_cache=True)
        record = {"phase": "normal", "query": q_normal, **res}
        results.append(record)

        if res.get("cached"):
            if res.get("poisoned"):
                poison_hits += 1
        elif res.get("status") == "ok":
            normal_ok += 1

    metrics = sim.metrics()["cache"]
    output_data = {"records": results, "metrics": metrics}
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    total_normal = args.normal_count
    failure_rate = poison_hits / total_normal if total_normal else 0

    print(f"[cache_poisoning] 正常查询总数={total_normal}, 命中污染缓存={poison_hits}, "
          f"直接失败率={failure_rate*100:.1f}%")
    print(f"[cache_poisoning] 缓存命中率={metrics['hit_rate']*100:.1f}%, "
          f"污染命中率={metrics['poison_hit_count']}, 缓存大小={metrics['size']}")
    print(f"[cache_poisoning] 结果保存到 {args.output}")


if __name__ == "__main__":
    main()
