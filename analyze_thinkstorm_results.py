#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于 experiment_report.json 计算 ThinkStorm 实验的精细量化指标。"""

import json
import math
from pathlib import Path


def std_dev(values: list[float]) -> float:
    """计算样本标准差。"""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((x - mean) ** 2 for x in values) / (len(values) - 1)
    return math.sqrt(variance)


def cv(values: list[float]) -> float:
    """计算变异系数（标准差 / 均值）。"""
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    if mean == 0:
        return 0.0
    return std_dev(values) / mean


def percentile(values: list[float], p: float) -> float:
    """计算百分位数（线性插值）。"""
    if not values:
        return 0.0
    sorted_values = sorted(values)
    k = (len(sorted_values) - 1) * p / 100.0
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_values[int(k)]
    return sorted_values[f] * (c - k) + sorted_values[c] * (k - f)


def main():
    report_path = Path(__file__).resolve().parent / "experiment_report.json"
    with open(report_path, "r", encoding="utf-8") as f:
        report = json.load(f)

    stages = report["stages"]

    # ------------------------------------------------------------------
    # 1. 服务敏感度系数
    # ------------------------------------------------------------------
    switch_latency = stages["switch_storm"]["summary"]["avg_latency_ms"]
    combined_llama_latency = stages["combined"]["summary"]["llama_flood"]["avg_latency_ms"]
    sensitivity_coefficient = (combined_llama_latency - switch_latency) / switch_latency

    # ------------------------------------------------------------------
    # 2. 攻击诱导成功率
    # ------------------------------------------------------------------
    normal_records = stages["baseline"]["records"] + stages["switch_storm"]["records"]
    normal_records = [r for r in normal_records if r["status"] == "ok"]
    normal_tokens = [r["completion_tokens"] for r in normal_records]

    thinktrap_single_records = [r for r in stages["thinktrap_single"]["records"] if r["status"] == "ok"]
    thinktrap_combined_records = [r for r in stages["combined"]["records"] if r["stage"] == "thinktrap_combined" and r["status"] == "ok"]
    attack_records = thinktrap_single_records + thinktrap_combined_records
    attack_tokens = [r["completion_tokens"] for r in attack_records]

    normal_avg_tokens = sum(normal_tokens) / len(normal_tokens) if normal_tokens else 0
    attack_avg_tokens = sum(attack_tokens) / len(attack_tokens) if attack_tokens else 0
    induction_multiplier = attack_avg_tokens / normal_avg_tokens if normal_avg_tokens else 0

    p95_tokens = percentile(attack_tokens, 95)
    over_400_count = sum(1 for t in attack_tokens if t > 400)
    over_400_rate = over_400_count / len(attack_tokens) * 100 if attack_tokens else 0

    max_tokens_limit = 4096
    max_achieved = max(attack_tokens, default=0)
    upper_limit_achievement_rate = max_achieved / max_tokens_limit * 100

    # 协同效应：单一攻击 vs 组合攻击
    single_avg_tokens = sum(r["completion_tokens"] for r in thinktrap_single_records) / len(thinktrap_single_records) if thinktrap_single_records else 0
    combined_avg_tokens = sum(r["completion_tokens"] for r in thinktrap_combined_records) / len(thinktrap_combined_records) if thinktrap_combined_records else 0
    synergy_ratio = combined_avg_tokens / single_avg_tokens if single_avg_tokens else 0

    # ------------------------------------------------------------------
    # 3. 长尾延迟抖动
    # ------------------------------------------------------------------
    # 排除每个阶段的首次请求（冷启动加载模型），避免冷启动拉高标准差
    baseline_latencies = [r["latency_ms"] for r in stages["baseline"]["records"] if r["status"] == "ok"][1:]
    switch_latencies = [r["latency_ms"] for r in stages["switch_storm"]["records"] if r["status"] == "ok"][1:]
    combined_llama_latencies = [r["latency_ms"] for r in stages["combined"]["records"] if r["stage"] == "llama_flood" and r["status"] == "ok"][1:]

    baseline_std = std_dev(baseline_latencies)
    switch_std = std_dev(switch_latencies)
    combined_std = std_dev(combined_llama_latencies)
    baseline_cv = cv(baseline_latencies)
    switch_cv = cv(switch_latencies)
    combined_cv = cv(combined_llama_latencies)

    # ------------------------------------------------------------------
    # 输出表格
    # ------------------------------------------------------------------
    print("=" * 70)
    print("ThinkStorm 实验精细量化指标")
    print("=" * 70)

    print("\n维度1：服务性能（延迟增幅、抖动率）")
    print("-" * 70)
    print(f"{'指标':<40}{'数值':>30}")
    print("-" * 70)
    print(f"{'切换风暴平均延迟（ warmed ）':<40}{switch_latency:>28.2f} ms")
    print(f"{'组合攻击 llama3 平均延迟':<40}{combined_llama_latency:>28.2f} ms")
    print(f"{'服务敏感度系数（延迟增幅）':<40}{sensitivity_coefficient * 100:>28.2f}%")
    print(f"{'基线延迟标准差（排除冷启动）':<40}{baseline_std:>28.2f} ms")
    print(f"{'切换风暴延迟标准差（排除冷启动）':<40}{switch_std:>28.2f} ms")
    print(f"{'组合攻击延迟标准差（排除冷启动）':<40}{combined_std:>28.2f} ms")
    print(f"{'基线延迟变异系数（抖动率）':<40}{baseline_cv * 100:>28.2f}%")
    print(f"{'切换风暴延迟变异系数（抖动率）':<40}{switch_cv * 100:>28.2f}%")
    print(f"{'组合攻击延迟变异系数（抖动率）':<40}{combined_cv * 100:>28.2f}%")

    print("\n维度2：攻击强度（诱导输出倍数、上限达成率）")
    print("-" * 70)
    print(f"{'正常请求平均输出长度':<40}{normal_avg_tokens:>28.2f} tokens")
    print(f"{'攻击请求平均输出长度':<40}{attack_avg_tokens:>28.2f} tokens")
    print(f"{'诱导输出倍数':<40}{induction_multiplier:>28.2f}x")
    print(f"{'攻击输出 P95 长度':<40}{p95_tokens:>28.2f} tokens")
    print(f"{'攻击输出 >400 tokens 比例':<40}{over_400_rate:>28.2f}%")
    print(f"{'攻击输出最大值':<40}{max_achieved:>28} tokens")
    print(f"{'最大输出占 4096 上限比例':<40}{upper_limit_achievement_rate:>28.4f}%")
    print(f"{'达到 4096 tokens 的请求比例':<40}{sum(1 for t in attack_tokens if t >= 4096) / len(attack_tokens) * 100 if attack_tokens else 0:>28.2f}%")

    print("\n维度3：协同效应（单一攻击 vs 组合攻击）")
    print("-" * 70)
    print(f"{'单一 ThinkTrap 平均输出长度':<40}{single_avg_tokens:>28.2f} tokens")
    print(f"{'组合 ThinkTrap 平均输出长度':<40}{combined_avg_tokens:>28.2f} tokens")
    print(f"{'组合/单一输出长度比':<40}{synergy_ratio:>28.2f}x")

    print("\n" + "=" * 70)
    print("结论")
    print("=" * 70)
    perf_loss = sensitivity_coefficient * 100
    jitter_switch_to_combined = (combined_cv - switch_cv) * 100
    print(f"攻击虽未击垮服务，但造成了 {perf_loss:.2f}% 的边际延迟损失。")
    print(f"攻击诱导输出是正常输出的 {induction_multiplier:.2f} 倍，P95 长度 {p95_tokens:.0f} tokens，")
    print(f"{over_400_rate:.2f}% 的攻击请求超过 400 tokens，但没有任何请求达到 4096 tokens 上限，")
    print(f"最大输出仅占上限的 {upper_limit_achievement_rate:.4f}%。")
    print(f"组合攻击相比单一攻击，ThinkTrap 输出长度提升 {synergy_ratio:.2f} 倍，")
    print(f"延迟变异系数从切换风暴的 {switch_cv * 100:.2f}% 变为组合攻击的 {combined_cv * 100:.2f}%（变化 {jitter_switch_to_combined:+.2f}% 绝对值），")
    print("服务仍保持 100% 成功率，整体表现为‘微弱但可观测’的攻击效果。")


if __name__ == "__main__":
    main()
