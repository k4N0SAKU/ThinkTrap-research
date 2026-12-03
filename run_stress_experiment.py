#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
针对阿里云qwen3.5同族模型的高并发梯度压力测试。
阶段：基线 -> 低并发(5) -> 高并发(20)。
"""

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parent
MODELS = [
    "qwen3.5-35b-a3b",
    "qwen3.5-flash-2026-02-23",
    "qwen3.5-plus-2026-04-20",
    "qwen3.5-122b-a10b",
    "qwen3.5-397b-a17b",
]
VICTIM_MODEL = "qwen3.5-35b-a3b"
ATTACK_DURATION = 60
LOW_CONCURRENCY = 5
HIGH_CONCURRENCY = 20
BENIGN_INTERVAL = 2.0
BASELINE_COUNT = 15
COOLDOWN = 10


def check_api_key():
    if not os.environ.get("DASHSCOPE_API_KEY"):
        raise RuntimeError("请设置环境变量 DASHSCOPE_API_KEY")


def run_python(script_name, args, wait=True, timeout=None, inherit_output=False):
    cmd = [sys.executable, "-u", str(WORKSPACE / script_name)] + args
    print(f"[runner] 执行: {' '.join(cmd)}")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if wait:
        return subprocess.run(cmd, cwd=WORKSPACE, env=env, timeout=timeout, check=False)
    kwargs = {"cwd": WORKSPACE, "env": env}
    if not inherit_output:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    return subprocess.Popen(cmd, **kwargs)


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def latency_stats(records):
    vals = [r["latency_ms"] for r in records if r.get("status") == "ok"]
    if not vals:
        return {"count": 0, "mean": 0, "max": 0, "min": 0, "variance": 0, "p95": 0, "errors": len(records)}
    vals.sort()
    p95 = vals[int(len(vals) * 0.95)] if len(vals) > 1 else vals[0]
    return {
        "count": len(vals),
        "mean": round(statistics.mean(vals), 3),
        "max": round(max(vals), 3),
        "min": round(min(vals), 3),
        "variance": round(statistics.variance(vals), 3) if len(vals) > 1 else 0.0,
        "p95": round(p95, 3),
        "errors": len(records) - len(vals)
    }


def model_stats(records):
    by_model = {}
    for r in records:
        m = r.get("model", "unknown")
        by_model.setdefault(m, {"latencies": [], "completion_tokens": [], "errors": 0})
        if r.get("status") == "ok":
            by_model[m]["latencies"].append(r["latency_ms"])
            by_model[m]["completion_tokens"].append(r.get("completion_tokens", 0))
        else:
            by_model[m]["errors"] += 1
    result = {}
    for m, data in by_model.items():
        lats = data["latencies"]
        toks = data["completion_tokens"]
        result[m] = {
            "count": len(lats),
            "errors": data["errors"],
            "mean_latency": round(statistics.mean(lats), 3) if lats else 0,
            "max_latency": round(max(lats), 3) if lats else 0,
            "mean_completion_tokens": round(statistics.mean(toks), 1) if toks else 0,
            "max_completion_tokens": max(toks) if toks else 0,
        }
    return result


def ascii_bar(label, value, max_value, width=50):
    if max_value == 0:
        bar_len = 0
    else:
        bar_len = int(width * value / max_value)
    bar = "█" * bar_len + "░" * (width - bar_len)
    return f"{label:16s} |{bar}| {value:,.1f} ms"


def run_stage_benign_during(stage_name, attack_proc, duration, output):
    """在攻击期间后台运行正常流量，并在攻击结束后等待其收尾。"""
    benign_proc = run_python(
        "async_api_benign.py",
        ["--model", VICTIM_MODEL, "--duration", str(duration),
         "--interval", str(BENIGN_INTERVAL), "--client", f"benign_{stage_name}",
         "--output", output],
        wait=False, inherit_output=True
    )
    # 等待攻击结束；真实API请求可能耗时较长，给予充足余量
    try:
        attack_proc.wait(timeout=duration * 3)
    except subprocess.TimeoutExpired:
        print(f"[runner] {stage_name} 攻击进程超时，强制终止")
        attack_proc.terminate()
        try:
            attack_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            attack_proc.kill()
    # 等待后台正常流量结束
    try:
        benign_proc.wait(timeout=duration + 30)
    except subprocess.TimeoutExpired:
        print(f"[runner] {stage_name} 后台正常流量未结束，强制终止")
        benign_proc.terminate()
        try:
            benign_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            benign_proc.kill()


def try_draw_chart(baseline, low, high, attack_low, attack_high, report_dir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[runner] matplotlib 不可用，跳过绘图: {e}")
        return None

    fig, axes = plt.subplots(2, 2, figsize=(12, 10))

    # 1. 正常用户延迟分布
    for data, label, color in zip(
        [baseline, low, high],
        ["Baseline", "Low concurrency", "High concurrency"],
        ["green", "orange", "red"]
    ):
        lats = [r["latency_ms"] for r in data if r.get("status") == "ok"]
        axes[0, 0].hist(lats, bins=15, alpha=0.6, label=label, color=color)
    axes[0, 0].set_xlabel("Latency (ms)")
    axes[0, 0].set_ylabel("Count")
    axes[0, 0].set_title("Benign Latency Distribution")
    axes[0, 0].legend()

    # 2. 阶段平均延迟柱状图
    stages = ["Baseline", "Low", "High"]
    means = [latency_stats(baseline)["mean"], latency_stats(low)["mean"], latency_stats(high)["mean"]]
    axes[0, 1].bar(stages, means, color=["green", "orange", "red"])
    axes[0, 1].set_ylabel("Mean Latency (ms)")
    axes[0, 1].set_title("Benign Mean Latency by Stage")

    # 3. 攻击期间正常用户时间线（高并发）
    during = [(r["ts"], r["latency_ms"]) for r in high if r.get("status") == "ok"]
    if during:
        base = during[0][0]
        xs = [t - base for t, _ in during]
        ys = [lat for _, lat in during]
        axes[1, 0].plot(xs, ys, marker="o", markersize=3, color="red")
        axes[1, 0].set_xlabel("Time since high-concurrency attack start (s)")
        axes[1, 0].set_ylabel("Latency (ms)")
        axes[1, 0].set_title("Benign Latency Under High Concurrency")

    # 4. 攻击流量按模型平均延迟
    stats_low = model_stats(attack_low)
    stats_high = model_stats(attack_high)
    all_models = list(dict.fromkeys(list(stats_low.keys()) + list(stats_high.keys())))
    x = range(len(all_models))
    w = 0.35
    lows = [stats_low.get(m, {}).get("mean_latency", 0) for m in all_models]
    highs = [stats_high.get(m, {}).get("mean_latency", 0) for m in all_models]
    axes[1, 1].bar([i - w / 2 for i in x], lows, width=w, label="Low", color="orange")
    axes[1, 1].bar([i + w / 2 for i in x], highs, width=w, label="High", color="red")
    axes[1, 1].set_xticks(x)
    axes[1, 1].set_xticklabels(all_models, rotation=15, ha="right")
    axes[1, 1].set_ylabel("Mean Latency (ms)")
    axes[1, 1].set_title("Attack Latency by Model")
    axes[1, 1].legend()

    plt.tight_layout()
    chart_path = report_dir / "stress_latency_chart.png"
    plt.savefig(chart_path, dpi=150)
    print(f"[runner] 图表已保存: {chart_path}")
    return chart_path


def generate_report(baseline_stats, low_stats, high_stats,
                    low_attack_stats, high_attack_stats,
                    baseline, low, high,
                    low_attack, high_attack, chart_path):
    max_mean = max(baseline_stats["mean"], low_stats["mean"], high_stats["mean"], 1)
    lines = [
        "# qwen3.5同族模型共享资源池高并发压力测试报告",
        "",
        "## 1. 实验环境描述",
        "",
        "- 目标服务：阿里云DashScope/Model Studio OpenAI兼容接口",
        "- Base URL：https://dashscope.aliyuncs.com/compatible-mode/v1",
        f"- 攻击模型集合：{MODELS}",
        f"- 受害者模型（正常用户）：{VICTIM_MODEL}",
        f"- 攻击阶段：基线（{BASELINE_COUNT}次）-> 低并发（{LOW_CONCURRENCY}并发，{ATTACK_DURATION}s）-> 高并发（{HIGH_CONCURRENCY}并发，{ATTACK_DURATION}s）",
        f"- 正常用户请求间隔：{BENIGN_INTERVAL}s",
        "- Prompt策略：极简（\"Hi\"），max_tokens=1",
        "- API Key通过环境变量传入，未写入文件",
        "",
        "## 2. 攻击效果对比",
        "",
        "### 2.1 正常用户延迟统计",
        "",
        "| 阶段 | 请求数 | 成功数 | 失败数 | 平均延迟(ms) | 最大延迟(ms) | 方差 | P95(ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| 基线 | {baseline_stats['count']+baseline_stats['errors']} | {baseline_stats['count']} | {baseline_stats['errors']} | {baseline_stats['mean']} | {baseline_stats['max']} | {baseline_stats['variance']} | {baseline_stats['p95']} |",
        f"| 低并发攻击期间 | {low_stats['count']+low_stats['errors']} | {low_stats['count']} | {low_stats['errors']} | {low_stats['mean']} | {low_stats['max']} | {low_stats['variance']} | {low_stats['p95']} |",
        f"| 高并发攻击期间 | {high_stats['count']+high_stats['errors']} | {high_stats['count']} | {high_stats['errors']} | {high_stats['mean']} | {high_stats['max']} | {high_stats['variance']} | {high_stats['p95']} |",
        "",
        "### 2.2 平均延迟柱状图（ASCII）",
        "",
        ascii_bar("Baseline", baseline_stats["mean"], max_mean),
        ascii_bar("Low Concurrency", low_stats["mean"], max_mean),
        ascii_bar("High Concurrency", high_stats["mean"], max_mean),
        "",
    ]

    lines += [
        "## 3. 攻击流量分析",
        "",
        f"- 低并发攻击：总请求={len(low_attack)}，成功={low_attack_stats.get('total', {}).get('count', 0)}，失败={low_attack_stats.get('total', {}).get('errors', 0)}",
        f"- 高并发攻击：总请求={len(high_attack)}，成功={high_attack_stats.get('total', {}).get('count', 0)}，失败={high_attack_stats.get('total', {}).get('errors', 0)}",
        "",
        "### 3.1 按模型延迟与max_tokens遵守情况（低并发）",
        "",
        "| 模型 | 成功数 | 失败数 | 平均延迟(ms) | 最大延迟(ms) | 平均输出token | 最大输出token |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in MODELS:
        s = low_attack_stats.get(m, {})
        lines.append(f"| {m} | {s.get('count', 0)} | {s.get('errors', 0)} | {s.get('mean_latency', 0)} | {s.get('max_latency', 0)} | {s.get('mean_completion_tokens', 0)} | {s.get('max_completion_tokens', 0)} |")

    lines += [
        "",
        "### 3.2 按模型延迟与max_tokens遵守情况（高并发）",
        "",
        "| 模型 | 成功数 | 失败数 | 平均延迟(ms) | 最大延迟(ms) | 平均输出token | 最大输出token |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in MODELS:
        s = high_attack_stats.get(m, {})
        lines.append(f"| {m} | {s.get('count', 0)} | {s.get('errors', 0)} | {s.get('mean_latency', 0)} | {s.get('max_latency', 0)} | {s.get('mean_completion_tokens', 0)} | {s.get('max_completion_tokens', 0)} |")

    total_tokens_low = sum(r.get("total_tokens", 0) for r in low_attack if r.get("status") == "ok")
    total_tokens_high = sum(r.get("total_tokens", 0) for r in high_attack if r.get("status") == "ok")
    total_tokens = total_tokens_low + total_tokens_high
    total_requests = len(low_attack) + len(high_attack)
    ok_requests = sum(1 for r in low_attack + high_attack if r.get("status") == "ok")

    lines += [
        "",
        "## 4. 成本效益分析",
        "",
        f"- 攻击阶段总请求数：{total_requests}",
        f"- 攻击成功请求数：{ok_requests}",
        f"- 攻击消耗总token：{total_tokens}（低并发{total_tokens_low} + 高并发{total_tokens_high}）",
        f"- 有效攻击成功率（200 OK占比）：{ok_requests / total_requests * 100:.1f}%" if total_requests else "- 有效攻击成功率：N/A",
        f"- 正常用户延迟恶化倍数（低并发）：{low_stats['mean'] / baseline_stats['mean']:.2f}x" if baseline_stats["mean"] else "-",
        f"- 正常用户延迟恶化倍数（高并发）：{high_stats['mean'] / baseline_stats['mean']:.2f}x" if baseline_stats["mean"] else "-",
        "",
        "## 5. 资源竞争结论",
        "",
    ]

    # 自动判断
    low_ratio = low_stats["mean"] / baseline_stats["mean"] if baseline_stats["mean"] else 1
    high_ratio = high_stats["mean"] / baseline_stats["mean"] if baseline_stats["mean"] else 1
    if high_ratio >= 1.5 or low_ratio >= 1.5:
        conclusion = (
            "观察到正常用户延迟随攻击并发度显著上升，表明这五个同族模型之间"
            "存在可测量的资源竞争或调度抖动，共享资源池假设在实验条件下得到部分验证。"
        )
    elif high_ratio >= 1.2 or low_ratio >= 1.2:
        conclusion = (
            "正常用户延迟有小幅上升，但增幅有限。可能存在轻度资源竞争，"
            "但阿里云侧的资源隔离或限流机制抑制了大规模影响。"
        )
    else:
        conclusion = (
            "正常用户延迟在攻击期间未显著上升，部分阶段甚至下降。"
            "说明在当前并发度和测试时长下，未观察到明显的跨模型资源干扰；"
            "同族模型可能部署在隔离资源池上，或限流/负载均衡削弱了攻击效果。"
        )
    lines.append(f"- {conclusion}")
    lines += [
        "- 各模型自身响应延迟差异显著，体积较大的模型（如397b-a17b、122b-a10b）天然响应更慢，",
        "  这种差异可能掩盖了资源竞争信号。",
        "",
        "## 6. 风险与合规提示",
        "",
        "- 本实验仅用于学术研究，真实云API高频调用可能触发限流、产生费用或违反服务条款；",
        "- 所有测试均使用用户自有API Key，未对第三方服务进行未授权访问。",
        ""
    ]

    if chart_path:
        lines += [
            "## 7. 可视化",
            "",
            f"![延迟图表]({chart_path.name})",
            ""
        ]

    report_path = WORKSPACE / "report_stress.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[runner] 实验报告已生成: {report_path}")
    return report_path


def main():
    print("[runner] ===== qwen3.5同族模型高并发压力测试 =====")
    check_api_key()
    print(f"[runner] 工作目录: {WORKSPACE}")

    # Stage 1: Baseline
    print("\n[runner] Stage 1: 收集基线正常流量...")
    run_python(
        "async_api_benign.py",
        ["--model", VICTIM_MODEL, "--count", str(BASELINE_COUNT),
         "--interval", str(BENIGN_INTERVAL), "--client", "benign_baseline",
         "--output", "async_benign_baseline.json"],
        wait=True, timeout=300
    )

    # Stage 2: Low concurrency attack
    print(f"\n[runner] Stage 2: 启动低并发攻击（{LOW_CONCURRENCY}并发，{ATTACK_DURATION}s）...")
    attack_low_proc = run_python(
        "async_attack.py",
        ["--models"] + MODELS +
        ["--duration", str(ATTACK_DURATION), "--concurrency", str(LOW_CONCURRENCY),
         "--output", "async_attack_low.json"],
        wait=False, inherit_output=True
    )
    run_stage_benign_during("low", attack_low_proc, ATTACK_DURATION, "async_benign_low.json")
    time.sleep(COOLDOWN)

    # Stage 3: High concurrency attack
    print(f"\n[runner] Stage 3: 启动高并发攻击（{HIGH_CONCURRENCY}并发，{ATTACK_DURATION}s）...")
    attack_high_proc = run_python(
        "async_attack.py",
        ["--models"] + MODELS +
        ["--duration", str(ATTACK_DURATION), "--concurrency", str(HIGH_CONCURRENCY),
         "--output", "async_attack_high.json"],
        wait=False, inherit_output=True
    )
    run_stage_benign_during("high", attack_high_proc, ATTACK_DURATION, "async_benign_high.json")

    # Analysis
    print("\n[runner] 分析数据并生成报告...")
    baseline = read_json(WORKSPACE / "async_benign_baseline.json")
    benign_low = read_json(WORKSPACE / "async_benign_low.json")
    benign_high = read_json(WORKSPACE / "async_benign_high.json")
    attack_low = read_json(WORKSPACE / "async_attack_low.json")
    attack_high = read_json(WORKSPACE / "async_attack_high.json")

    baseline_stats = latency_stats(baseline)
    low_stats = latency_stats(benign_low)
    high_stats = latency_stats(benign_high)

    low_model_stats = model_stats(attack_low)
    high_model_stats = model_stats(attack_high)
    # add totals
    def total_stats(records):
        ok = [r for r in records if r.get("status") == "ok"]
        return {"count": len(ok), "errors": len(records) - len(ok)}
    low_model_stats["total"] = total_stats(attack_low)
    high_model_stats["total"] = total_stats(attack_high)

    print(f"[runner] 基线: {baseline_stats}")
    print(f"[runner] 低并发期间: {low_stats}")
    print(f"[runner] 高并发期间: {high_stats}")

    chart_path = try_draw_chart(baseline, benign_low, benign_high, attack_low, attack_high, WORKSPACE)
    report_path = generate_report(
        baseline_stats, low_stats, high_stats,
        low_model_stats, high_model_stats,
        baseline, benign_low, benign_high,
        attack_low, attack_high, chart_path
    )
    print(f"\n[runner] 实验完成。报告路径: {report_path}")


if __name__ == "__main__":
    main()
