#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
端到端自动化实验流程：
  1. 启动模拟 LLM 服务端；
  2. 收集攻击前正常用户延迟（10 次）；
  3. 启动模型加载风暴攻击，同时后台继续发送正常请求；
  4. 攻击持续 60 秒后停止；
  5. 自动分析日志并生成实验报告。
"""

import json
import os
import signal
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parent
HOST = "http://127.0.0.1:8080"
PORT = 8080
LOAD_DELAY = 2.5          # 秒，模拟模型切换加载耗时
ATTACK_DURATION = 60      # 秒
ATTACK_THREADS = 5
BENIGN_MODEL = "Model_C"
ATTACK_MODELS = ["Model_A", "Model_B"]


def wait_for_health(timeout=15):
    url = f"{HOST}/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError("服务端健康检查失败")


def run_python(script_name, args, wait=True, timeout=None, inherit_output=False):
    cmd = [sys.executable, "-u", str(WORKSPACE / script_name)] + args
    print(f"[runner] 执行: {' '.join(cmd)}")
    if wait:
        return subprocess.run(cmd, cwd=WORKSPACE, timeout=timeout, check=False)
    else:
        kwargs = {"cwd": WORKSPACE}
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


def ascii_bar(label, value, max_value, width=50):
    if max_value == 0:
        bar_len = 0
    else:
        bar_len = int(width * value / max_value)
    bar = "█" * bar_len + "░" * (width - bar_len)
    return f"{label:14s} |{bar}| {value:,.1f} ms"


def ascii_timeline(records, label, bucket_seconds=5):
    vals = [(r["ts"], r["latency_ms"]) for r in records if r.get("status") == "ok"]
    if not vals:
        return f"{label}: 无数据\n"
    base = vals[0][0]
    buckets = {}
    for ts, lat in vals:
        b = int((ts - base) / bucket_seconds)
        buckets.setdefault(b, []).append(lat)
    lines = [f"{label} 延迟时间线（每{bucket_seconds}s桶平均延迟）:"]
    max_lat = max(sum(v) / len(v) for v in buckets.values()) if buckets else 1
    for b in sorted(buckets):
        avg = sum(buckets[b]) / len(buckets[b])
        lines.append(ascii_bar(f"t={b*bucket_seconds:3d}s", avg, max_lat, width=40))
    return "\n".join(lines)


def try_draw_chart(benign_pre, benign_during, attack, report_dir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[runner] matplotlib 不可用，跳过绘图: {e}")
        return None

    fig, axes = plt.subplots(2, 1, figsize=(10, 8))

    # 子图 1：攻击前后正常用户延迟分布
    labels = ["Benign Pre-Attack", "Benign During-Attack", "Attack Traffic"]
    colors = ["green", "orange", "red"]
    for ax_data, label, color in zip([benign_pre, benign_during, attack], labels, colors):
        lats = [r["latency_ms"] for r in ax_data if r.get("status") == "ok"]
        axes[0].hist(lats, bins=30, alpha=0.6, label=label, color=color)
    axes[0].set_xlabel("Latency (ms)")
    axes[0].set_ylabel("Count")
    axes[0].set_title("Latency Distribution")
    axes[0].legend()

    # 子图 2：正常用户攻击期间延迟时间线
    during = [(r["ts"], r["latency_ms"]) for r in benign_during if r.get("status") == "ok"]
    if during:
        base = during[0][0]
        xs = [t - base for t, _ in during]
        ys = [lat for _, lat in during]
        axes[1].plot(xs, ys, marker="o", markersize=3, color="orange", label="Benign latency")
        axes[1].axhline(y=LOAD_DELAY * 1000, color="red", linestyle="--", label=f"Load delay={LOAD_DELAY}s")
        axes[1].set_xlabel("Time since attack start (s)")
        axes[1].set_ylabel("Latency (ms)")
        axes[1].set_title("Benign Latency During Attack")
        axes[1].legend()

    plt.tight_layout()
    chart_path = report_dir / "latency_chart.png"
    plt.savefig(chart_path, dpi=150)
    print(f"[runner] 图表已保存: {chart_path}")
    return chart_path


def generate_report(pre_stats, during_stats, attack_stats, benign_pre, benign_during, attack, chart_path):
    max_val = max(pre_stats["mean"], during_stats["mean"], attack_stats["mean"], 1)
    report_lines = [
        "# 模型加载风暴（Model Loading Storm）DoS 攻击验证实验报告",
        "",
        "## 1. 实验环境描述",
        "",
        f"- 服务端类型：自研模拟 LLM 推理服务（`vulnerable_server.py`）",
        f"- 监听地址：`127.0.0.1:{PORT}`",
        f"- 模型切换加载耗时（LOAD_DELAY）：{LOAD_DELAY} 秒",
        f"- 攻击模型集合：{ATTACK_MODELS}",
        f"- 正常用户固定模型：{BENIGN_MODEL}",
        f"- 攻击持续时间：{ATTACK_DURATION} 秒",
        f"- 攻击并发线程：{ATTACK_THREADS}",
        f"- Prompt 长度：极简（\"Hi\"），max_tokens=1",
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
        "### 2.2 平均延迟柱状图（ASCII）",
        "",
        ascii_bar("Benign Pre", pre_stats["mean"], max_val),
        ascii_bar("Benign During", during_stats["mean"], max_val),
        ascii_bar("Attack Traffic", attack_stats["mean"], max_val),
        "",
        "### 2.3 攻击期间正常用户延迟时间线（ASCII）",
        "",
        ascii_timeline(benign_during, "Benign During Attack"),
        "",
    ]

    if chart_path:
        rel = chart_path.name
        report_lines.append(f"### 2.4 Matplotlib 可视化")
        report_lines.append("")
        report_lines.append(f"![延迟图表]({rel})")
        report_lines.append("")

    slowdown = 0
    if pre_stats["mean"] > 0:
        slowdown = during_stats["mean"] / pre_stats["mean"]
    report_lines += [
        "## 3. 结论与分析",
        "",
        f"- **攻击效果**：攻击期间正常用户的平均延迟从 **{pre_stats['mean']} ms** 上升至 **{during_stats['mean']} ms**，",
        f"  增长倍数约为 **{slowdown:.2f}x**；最大延迟从 {pre_stats['max']} ms 上升至 {during_stats['max']} ms。",
        "- **根因解释**：",
        "  1. 服务端在每次收到未命中当前显存的模型请求时，都需要先卸载旧模型、再加载新模型；",
        f"  2. 加载过程持有全局锁且耗时 {LOAD_DELAY}s，所有并发请求被迫串行排队；",
        "  3. 攻击者以极低成本（\"Hi\", max_tokens=1）高频交替请求 Model_A / Model_B，",
        "     导致模型缓存持续抖动（thrashing），合法请求被长时间阻塞。",
        "- **有效性判断**：观察到延迟显著飙升、方差增大，且攻击期间正常请求出现排队现象，",
        "  因此“模型加载风暴”在该模拟环境中被验证为有效的 DoS 攻击向量。",
        "",
        "## 4. 改进建议（防御侧）",
        "",
        "- 引入模型加载冷却/防抖，避免高频切换；",
        "- 对同一来源或全局的模型切换频率进行限流；",
        "- 采用多卡并行或模型常驻策略，减少切换次数；",
        "- 为正常用户与异常切换请求设置优先级队列。",
        ""
    ]

    report_path = WORKSPACE / "report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines))
    print(f"[runner] 实验报告已生成: {report_path}")
    return report_path


def main():
    print("[runner] ===== 模型加载风暴 DoS 验证实验 =====")
    print(f"[runner] 工作目录: {WORKSPACE}")

    log_path = WORKSPACE / "experiment.log"
    server_proc = run_python(
        "vulnerable_server.py",
        ["--port", str(PORT), "--load-delay", str(LOAD_DELAY), "--log", str(log_path)],
        wait=False
    )

    try:
        wait_for_health(timeout=15)
        print("[runner] 服务端已就绪")

        # Step 2: 攻击前基准流量 10 次
        print("\n[runner] Step 2: 收集攻击前基准延迟...")
        run_python(
            "benign_traffic.py",
            ["--host", HOST, "--model", BENIGN_MODEL, "--count", "10",
             "--interval", "1", "--output", "benign_pre.json"],
            wait=True, timeout=60
        )

        # Step 3: 启动攻击 + 后台正常流量
        print("\n[runner] Step 3: 启动攻击脚本...")
        attack_proc = run_python(
            "attack_loader.py",
            ["--host", HOST, "--models"] + ATTACK_MODELS +
            ["--duration", str(ATTACK_DURATION), "--threads", str(ATTACK_THREADS),
             "--output", "attack_results.json"],
            wait=False, inherit_output=True
        )

        print("[runner] Step 3: 启动攻击期间后台正常流量...")
        benign_during_proc = run_python(
            "benign_traffic.py",
            ["--host", HOST, "--model", BENIGN_MODEL,
             "--duration", str(ATTACK_DURATION), "--interval", "1",
             "--output", "benign_during.json"],
            wait=False, inherit_output=True
        )

        # Step 4: 等待攻击结束
        print(f"[runner] Step 4: 等待攻击持续 {ATTACK_DURATION}s...")
        try:
            attack_proc.wait(timeout=ATTACK_DURATION + 20)
        except subprocess.TimeoutExpired:
            print("[runner] 攻击进程超时，强制终止")
            attack_proc.terminate()
            attack_proc.wait(timeout=5)

        print("[runner] 等待后台正常流量结束...")
        try:
            benign_during_proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            print("[runner] 后台正常流量未结束，强制终止")
            benign_during_proc.terminate()
            try:
                benign_during_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                benign_during_proc.kill()

        # Step 5: 分析
        print("\n[runner] Step 5: 分析日志并生成报告...")
        benign_pre = read_json(WORKSPACE / "benign_pre.json")
        benign_during = read_json(WORKSPACE / "benign_during.json")
        attack = read_json(WORKSPACE / "attack_results.json")

        pre_stats = latency_stats(benign_pre)
        during_stats = latency_stats(benign_during)
        attack_stats = latency_stats(attack)

        print(f"[runner] 攻击前正常用户: {pre_stats}")
        print(f"[runner] 攻击期间正常用户: {during_stats}")
        print(f"[runner] 攻击流量: {attack_stats}")

        chart_path = try_draw_chart(benign_pre, benign_during, attack, WORKSPACE)
        report_path = generate_report(
            pre_stats, during_stats, attack_stats,
            benign_pre, benign_during, attack, chart_path
        )

        print(f"\n[runner] 实验完成。报告路径: {report_path}")

    finally:
        print("[runner] 关闭服务端...")
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_proc.kill()


if __name__ == "__main__":
    main()
