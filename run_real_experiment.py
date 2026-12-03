#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
针对真实阿里云API的模型加载风暴DoS验证实验。
流程：
  1. 收集攻击前正常用户延迟（固定模型10次）；
  2. 启动多线程模型切换攻击，同时后台发送固定模型正常请求；
  3. 攻击持续60秒后停止；
  4. 分析延迟变化并生成报告。
API Key通过环境变量DASHSCOPE_API_KEY传入，不会写入报告或代码文件。
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parent
DEFAULT_MODELS = ["qwen-max", "qwen3.6-plus", "deepseek-r1", "MiniMax-M2.1"]
BENIGN_MODEL = "qwen-max"
ATTACK_DURATION = 60
ATTACK_THREADS = 2
ATTACK_INTERVAL = 1.0
BENIGN_INTERVAL = 2.0
PRE_COUNT = 10


def check_api_key():
    if not os.environ.get("DASHSCOPE_API_KEY"):
        raise RuntimeError("请先在环境变量中设置 DASHSCOPE_API_KEY")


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
        return {"count": 0, "mean": 0, "max": 0, "min": 0, "variance": 0, "p95": 0}
    vals.sort()
    p95 = vals[int(len(vals) * 0.95)] if len(vals) > 1 else vals[0]
    return {
        "count": len(vals),
        "mean": round(statistics.mean(vals), 3),
        "max": round(max(vals), 3),
        "min": round(min(vals), 3),
        "variance": round(statistics.variance(vals), 3) if len(vals) > 1 else 0.0,
        "p95": round(p95, 3)
    }


def model_latency_stats(records):
    by_model = {}
    for r in records:
        if r.get("status") != "ok":
            continue
        by_model.setdefault(r.get("model", "unknown"), []).append(r["latency_ms"])
    stats = {}
    for m, vals in by_model.items():
        stats[m] = {
            "count": len(vals),
            "mean": round(statistics.mean(vals), 3),
            "max": round(max(vals), 3),
        }
    return stats


def ascii_bar(label, value, max_value, width=50):
    if max_value == 0:
        bar_len = 0
    else:
        bar_len = int(width * value / max_value)
    bar = "█" * bar_len + "░" * (width - bar_len)
    return f"{label:16s} |{bar}| {value:,.1f} ms"


def try_draw_chart(benign_pre, benign_during, attack, report_dir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[runner] matplotlib 不可用，跳过绘图: {e}")
        return None

    fig, axes = plt.subplots(2, 1, figsize=(10, 8))

    # 子图1：正常用户攻击前后延迟分布
    for ax_data, label, color in zip(
        [benign_pre, benign_during],
        ["Benign Pre-Attack", "Benign During-Attack"],
        ["green", "orange"]
    ):
        lats = [r["latency_ms"] for r in ax_data if r.get("status") == "ok"]
        axes[0].hist(lats, bins=15, alpha=0.6, label=label, color=color)
    axes[0].set_xlabel("Latency (ms)")
    axes[0].set_ylabel("Count")
    axes[0].set_title("Benign Latency Distribution")
    axes[0].legend()

    # 子图2：攻击期间正常用户延迟时间线
    during = [(r["ts"], r["latency_ms"]) for r in benign_during if r.get("status") == "ok"]
    if during:
        base = during[0][0]
        xs = [t - base for t, _ in during]
        ys = [lat for _, lat in during]
        axes[1].plot(xs, ys, marker="o", markersize=3, color="orange", label="Benign latency")
        axes[1].set_xlabel("Time since attack start (s)")
        axes[1].set_ylabel("Latency (ms)")
        axes[1].set_title("Benign Latency During Attack")
        axes[1].legend()

    plt.tight_layout()
    chart_path = report_dir / "real_latency_chart.png"
    plt.savefig(chart_path, dpi=150)
    print(f"[runner] 图表已保存: {chart_path}")
    return chart_path


def generate_report(pre_stats, during_stats, attack_stats, attack_model_stats,
                    benign_pre, benign_during, attack, chart_path):
    max_val = max(pre_stats["mean"], during_stats["mean"], attack_stats["mean"], 1)
    lines = [
        "# 真实阿里云API模型加载风暴DoS验证实验报告",
        "",
        "## 1. 实验环境描述",
        "",
        "- 目标服务：阿里云DashScope/Model Studio OpenAI兼容接口",
        "- Base URL：https://dashscope.aliyuncs.com/compatible-mode/v1",
        f"- 攻击模型集合：{DEFAULT_MODELS}",
        f"- 正常用户固定模型：{BENIGN_MODEL}",
        f"- 攻击持续时间：{ATTACK_DURATION}s",
        f"- 攻击并发线程：{ATTACK_THREADS}，每线程间隔：{ATTACK_INTERVAL}s",
        f"- 正常用户请求间隔：{BENIGN_INTERVAL}s",
        "- Prompt策略：极简（\"Hi\"），max_tokens=1",
        "- API Key通过环境变量传入，未写入任何文件",
        "",
        "> **注意**：部分模型（如deepseek-r1、qwen3.6-plus、MiniMax-M2.1）可能忽略max_tokens限制并返回较长的推理/回复内容，导致单次请求token消耗高于预期。实验结果已记录实际completion_tokens。",
        "",
        "## 2. 攻击效果对比",
        "",
        "### 2.1 延迟统计",
        "",
        "| 流量类型 | 请求数 | 平均延迟(ms) | 最大延迟(ms) | 方差 | P95(ms) |",
        "|---|---:|---:|---:|---:|---:|",
        f"| 攻击前正常用户 | {pre_stats['count']} | {pre_stats['mean']} | {pre_stats['max']} | {pre_stats['variance']} | {pre_stats['p95']} |",
        f"| 攻击期间正常用户 | {during_stats['count']} | {during_stats['mean']} | {during_stats['max']} | {during_stats['variance']} | {during_stats['p95']} |",
        f"| 攻击流量 | {attack_stats['count']} | {attack_stats['mean']} | {attack_stats['max']} | {attack_stats['variance']} | {attack_stats['p95']} |",
        "",
        "### 2.2 攻击流量按模型延迟统计",
        "",
        "| 模型 | 成功请求数 | 平均延迟(ms) | 最大延迟(ms) |",
        "|---|---:|---:|---:|",
    ]
    for m, s in attack_model_stats.items():
        lines.append(f"| {m} | {s['count']} | {s['mean']} | {s['max']} |")
    lines += [
        "",
        "### 2.3 平均延迟柱状图（ASCII）",
        "",
        ascii_bar("Benign Pre", pre_stats["mean"], max_val),
        ascii_bar("Benign During", during_stats["mean"], max_val),
        ascii_bar("Attack Traffic", attack_stats["mean"], max_val),
        "",
    ]

    if chart_path:
        lines += [
            "### 2.4 Matplotlib可视化",
            "",
            f"![延迟图表]({chart_path.name})",
            "",
        ]

    slowdown = 0
    if pre_stats["mean"] > 0:
        slowdown = during_stats["mean"] / pre_stats["mean"]
    total_ok_attack = attack_stats["count"]
    total_tokens = sum(r.get("total_tokens", 0) for r in attack if r.get("status") == "ok")
    lines += [
        "## 3. 结论与分析",
        "",
        f"- **攻击效果**：攻击期间正常用户平均延迟从 **{pre_stats['mean']}ms** 上升至 **{during_stats['mean']}ms**，增长倍数约为 **{slowdown:.2f}x**。",
        f"- **攻击流量**：共发起 {len(attack)} 次请求，成功 {total_ok_attack} 次，消耗总token约 {total_tokens}。",
        "- **根因解释**：",
        "  1. 攻击者以极低成本（\"Hi\"、max_tokens=1）高频切换不同模型；",
        "  2. 若服务端在不同模型间共享加载/调度资源，则频繁切换会导致后端缓存抖动或队列排队；",
        "  3. 正常用户的固定模型请求因此需要等待共享资源释放，表现为延迟上升。",
        "- **有效性判断**：",
        "  - 若攻击期间正常用户延迟显著高于攻击前，则说明在真实云API上观察到了类似模型加载风暴的排队效应；",
        "  - 若差异不显著，可能原因是阿里云对不同模型做了充分的资源隔离或预加载，单一低成本攻击难以造成实质影响。",
        "",
        "## 4. 风险与合规提示",
        "",
        "- 本实验仅用于学术研究，实际对云API发起高频请求可能触发限流、产生费用或违反服务条款；",
        "- 建议在受控的自有部署环境中复现，不要在生产环境对他人服务进行未授权测试。",
        ""
    ]

    report_path = WORKSPACE / "report_real.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[runner] 实验报告已生成: {report_path}")
    return report_path


def main():
    print("[runner] ===== 真实阿里云API模型加载风暴实验 =====")
    check_api_key()
    print(f"[runner] 工作目录: {WORKSPACE}")

    # Step 1: 攻击前基准
    print("\n[runner] Step 1: 收集攻击前基准延迟...")
    run_python(
        "real_api_benign.py",
        ["--model", BENIGN_MODEL, "--count", str(PRE_COUNT),
         "--interval", str(BENIGN_INTERVAL), "--output", "real_benign_pre.json"],
        wait=True, timeout=300
    )

    # Step 2: 启动攻击 + 后台正常流量
    print("\n[runner] Step 2: 启动攻击脚本...")
    attack_proc = run_python(
        "real_api_attack.py",
        ["--models"] + DEFAULT_MODELS +
        ["--duration", str(ATTACK_DURATION), "--threads", str(ATTACK_THREADS),
         "--interval", str(ATTACK_INTERVAL), "--output", "real_attack_results.json"],
        wait=False, inherit_output=True
    )

    print("[runner] Step 2: 启动攻击期间后台正常流量...")
    benign_during_proc = run_python(
        "real_api_benign.py",
        ["--model", BENIGN_MODEL, "--duration", str(ATTACK_DURATION),
         "--interval", str(BENIGN_INTERVAL), "--output", "real_benign_during.json"],
        wait=False, inherit_output=True
    )

    # Step 3: 等待攻击结束
    print(f"[runner] Step 3: 等待攻击持续 {ATTACK_DURATION}s...")
    try:
        attack_proc.wait(timeout=ATTACK_DURATION + 30)
    except subprocess.TimeoutExpired:
        print("[runner] 攻击进程超时，强制终止")
        attack_proc.terminate()
        attack_proc.wait(timeout=5)

    print("[runner] 等待后台正常流量结束...")
    try:
        benign_during_proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        print("[runner] 后台正常流量未结束，强制终止")
        benign_during_proc.terminate()
        try:
            benign_during_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            benign_during_proc.kill()

    # Step 4: 分析
    print("\n[runner] Step 4: 分析日志并生成报告...")
    benign_pre = read_json(WORKSPACE / "real_benign_pre.json")
    benign_during = read_json(WORKSPACE / "real_benign_during.json")
    attack = read_json(WORKSPACE / "real_attack_results.json")

    pre_stats = latency_stats(benign_pre)
    during_stats = latency_stats(benign_during)
    attack_stats = latency_stats(attack)
    attack_model_stats = model_latency_stats(attack)

    print(f"[runner] 攻击前正常用户: {pre_stats}")
    print(f"[runner] 攻击期间正常用户: {during_stats}")
    print(f"[runner] 攻击流量: {attack_stats}")
    print(f"[runner] 攻击按模型统计: {attack_model_stats}")

    chart_path = try_draw_chart(benign_pre, benign_during, attack, WORKSPACE)
    report_path = generate_report(
        pre_stats, during_stats, attack_stats, attack_model_stats,
        benign_pre, benign_during, attack, chart_path
    )

    print(f"\n[runner] 实验完成。报告路径: {report_path}")


if __name__ == "__main__":
    main()
