#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自建vLLM动态加载服务DoS敏感性参数扫描实验。
扫描变量：
  - 攻击切换频率 interval: 0.1, 0.5, 1.0, 2.0
  - 攻击并发数 concurrency: 1, 5, 10
输出：
  - 正常用户P99延迟、延迟倍数、吞吐量容量下降百分比
  - 攻击成功率、有效切换频率
  - 临界参数组合与防御建议
"""

import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

WORKSPACE = Path(__file__).resolve().parent
PORT = 8090
HOST = f"http://127.0.0.1:{PORT}"
ATTACK_DURATION = 60
BASELINE_COUNT = 20
BENIGN_INTERVAL = 1.0
BENIGN_MODEL = "Model_A"
INTERVALS = [0.1, 0.5, 1.0, 2.0]
CONCURRENCIES = [1, 5, 10]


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
        time.sleep(0.2)
    raise RuntimeError("服务端健康检查失败")


def start_server(log_path):
    cmd = [sys.executable, "-u", str(WORKSPACE / "simulated_vllm_server.py"),
           "--port", str(PORT), "--log", str(log_path)]
    print(f"[runner] 启动服务端: {' '.join(cmd)}")
    return subprocess.Popen(cmd, cwd=WORKSPACE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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


def stats(records):
    ok = [r for r in records if r.get("status") == "ok"]
    lats = [r["latency_ms"] for r in ok]
    lats.sort()
    if not lats:
        return {"count": 0, "ok": 0, "errors": len(records), "mean": 0, "p99": 0, "max": 0}
    p99 = lats[int(len(lats) * 0.99)] if len(lats) > 1 else lats[0]
    return {
        "count": len(records),
        "ok": len(ok),
        "errors": len(records) - len(ok),
        "mean": round(statistics.mean(lats), 3),
        "p99": round(p99, 3),
        "max": round(max(lats), 3),
    }


def run_benign(count, duration, output, timeout=120):
    args = ["--model", BENIGN_MODEL, "--interval", str(BENIGN_INTERVAL), "--output", output]
    if count:
        args += ["--count", str(count)]
    else:
        args += ["--duration", str(duration)]
    run_python("scan_benign.py", args, wait=True, timeout=timeout)
    return read_json(WORKSPACE / output)


def run_stage(attack_interval, attack_concurrency, attack_duration):
    """执行单组参数实验，返回结果字典。"""
    log_path = WORKSPACE / f"vllm_sim_{attack_concurrency}_{attack_interval}.log"
    server_proc = start_server(log_path)
    try:
        wait_for_health(timeout=15)
        # 预热：让Model_A加载到显存，避免把初始加载计入攻击期间
        print("[runner] 预热：加载Model_A...")
        run_benign(count=3, duration=0, output="scan_warmup.json", timeout=30)

        # 启动攻击与后台正常流量
        attack_proc = run_python(
            "scan_attack.py",
            ["--models", "Model_A", "Model_B",
             "--interval", str(attack_interval),
             "--concurrency", str(attack_concurrency),
             "--duration", str(attack_duration),
             "--output", "scan_attack_current.json"],
            wait=False, inherit_output=False
        )
        benign_proc = run_python(
            "scan_benign.py",
            ["--model", BENIGN_MODEL, "--duration", str(attack_duration),
             "--interval", str(BENIGN_INTERVAL), "--output", "scan_benign_current.json"],
            wait=False, inherit_output=False
        )

        try:
            attack_proc.wait(timeout=attack_duration * 2 + 30)
        except subprocess.TimeoutExpired:
            print("[runner] 攻击进程超时，强制终止")
            attack_proc.terminate()
            try:
                attack_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                attack_proc.kill()

        try:
            benign_proc.wait(timeout=attack_duration + 30)
        except subprocess.TimeoutExpired:
            print("[runner] 后台正常流量未结束，强制终止")
            benign_proc.terminate()
            try:
                benign_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                benign_proc.kill()

        attack_records = read_json(WORKSPACE / "scan_attack_current.json")
        benign_records = read_json(WORKSPACE / "scan_benign_current.json")
        return {"attack": attack_records, "benign": benign_records}
    finally:
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_proc.kill()


def draw_heatmaps(results, report_dir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[runner] matplotlib 不可用，跳过图表: {e}")
        return None

    rows = len(CONCURRENCIES)
    cols = len(INTERVALS)
    p99_mult = np.zeros((rows, cols))
    mean_mult = np.zeros((rows, cols))
    throughput_drop = np.zeros((rows, cols))
    error_rate = np.zeros((rows, cols))
    attack_success_rate = np.zeros((rows, cols))

    for r in results:
        i = CONCURRENCIES.index(r["concurrency"])
        j = INTERVALS.index(r["interval"])
        p99_mult[i, j] = r["p99_multiplier"]
        mean_mult[i, j] = r["mean_multiplier"]
        throughput_drop[i, j] = r["throughput_drop_pct"]
        error_rate[i, j] = r["benign_error_rate"]
        attack_success_rate[i, j] = r["attack_success_rate"]

    fig, axes = plt.subplots(2, 3, figsize=(15, 10))
    data_list = [
        (p99_mult, "P99 Latency Multiplier", "viridis"),
        (mean_mult, "Mean Latency Multiplier", "viridis"),
        (throughput_drop, "Throughput Capacity Drop (%)", "Reds"),
        (error_rate, "Benign Error Rate (%)", "Reds"),
        (attack_success_rate, "Attack Success Rate (%)", "RdYlGn"),
    ]
    for ax, (data, title, cmap) in zip(axes.flat, data_list):
        im = ax.imshow(data, cmap=cmap, aspect="auto")
        ax.set_xticks(range(len(INTERVALS)))
        ax.set_xticklabels([str(i) for i in INTERVALS])
        ax.set_yticks(range(len(CONCURRENCIES)))
        ax.set_yticklabels([str(c) for c in CONCURRENCIES])
        ax.set_xlabel("Attack Interval (s)")
        ax.set_ylabel("Concurrency")
        ax.set_title(title)
        for i in range(rows):
            for j in range(cols):
                ax.text(j, i, f"{data[i,j]:.1f}", ha="center", va="center", color="white" if data[i,j] > data.max()*0.6 else "black")
        plt.colorbar(im, ax=ax)
    axes.flat[-1].axis("off")
    plt.tight_layout()
    chart_path = report_dir / "parameter_scan_heatmaps.png"
    plt.savefig(chart_path, dpi=150)
    print(f"[runner] 热力图已保存: {chart_path}")
    return chart_path


def generate_report(baseline_stats, results, chart_path):
    lines = [
        "# 自建环境DoS敏感性分析报告",
        "",
        "## 1. 实验环境",
        "",
        "- 服务端：自研模拟vLLM动态加载服务（simulated_vllm_server.py）",
        f"- 监听地址：{HOST}",
        "- 显存池总容量：10单位，加载临时开销：2单位",
        "- Model_A：大小4，加载耗时2s",
        "- Model_B：大小6，加载耗时5s",
        f"- 正常用户固定模型：{BENIGN_MODEL}，请求间隔：{BENIGN_INTERVAL}s",
        f"- 攻击变量：切换频率 interval ∈ {INTERVALS}s，并发数 concurrency ∈ {CONCURRENCIES}",
        f"- 每组攻击持续：{ATTACK_DURATION}s",
        "",
        "## 2. 基线性能",
        "",
        f"- 基线请求数：{baseline_stats['count']}，成功：{baseline_stats['ok']}，失败：{baseline_stats['errors']}",
        f"- 平均延迟：{baseline_stats['mean']}ms，P99延迟：{baseline_stats['p99']}ms，最大延迟：{baseline_stats['max']}ms",
        "",
        "## 3. 参数扫描结果",
        "",
        "| 并发 | 切换间隔(s) | 正常用户平均延迟(ms) | 正常用户P99(ms) | P99倍数 | 吞吐量容量下降(%) | 正常错误率(%) | 攻击成功率(%) | 攻击有效请求/秒 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(
            f"| {r['concurrency']} | {r['interval']} | {r['benign_mean']} | {r['benign_p99']} | "
            f"{r['p99_multiplier']:.2f}x | {r['throughput_drop_pct']:.1f}% | {r['benign_error_rate']:.1f}% | "
            f"{r['attack_success_rate']:.1f}% | {r['attack_rps']:.2f} |"
        )

    lines += [
        "",
        "## 4. 临界条件分析",
        "",
    ]
    critical_5 = [r for r in results if r["p99_multiplier"] >= 5]
    critical_10 = [r for r in results if r["p99_multiplier"] >= 10]
    if critical_10:
        lines.append("- **P99延迟超过基线10倍的临界组合**：")
        for r in critical_10:
            lines.append(f"  - 并发={r['concurrency']}，间隔={r['interval']}s，P99倍数={r['p99_multiplier']:.2f}x")
    else:
        lines.append("- 未出现P99延迟超过基线10倍的组合。")

    if critical_5:
        lines.append("- **P99延迟超过基线5倍的临界组合**：")
        for r in critical_5:
            lines.append(f"  - 并发={r['concurrency']}，间隔={r['interval']}s，P99倍数={r['p99_multiplier']:.2f}x")
    else:
        lines.append("- 未出现P99延迟超过基线5倍的组合。")

    lines += [
        "",
        "## 5. 结论",
        "",
        "- 在显存池容量仅够容纳一个模型（含加载开销）的场景下，模型切换风暴会显著阻塞正常用户请求；",
        "- 并发数和切换频率共同决定攻击效果：并发越高、间隔越短，排队越严重；",
        "- 当攻击有效请求率接近或超过服务端单线程处理能力（约0.2~0.3次模型加载/秒）时，P99延迟急剧恶化；",
        "- 如果服务端能将常用模型常驻显存或增加显存容量以容纳多个模型，则可显著降低脆弱性。",
        "",
        "## 6. 防御建议",
        "",
        "- **模型切换限流**：对单用户或全局单位时间内的模型切换次数设上限（如每用户每秒不超过1次）；",
        "- **切换冷却期**：引入最小切换间隔（如2s），避免高频抖动；",
        "- **预加载与常驻**：对热点模型常驻显存，减少卸载/加载频率；",
        "- **资源隔离**：为正常用户流量设置独立队列或优先级，防止攻击请求占满加载锁；",
        "- **显存扩容**：若业务需要频繁多模型切换，应确保显存池能同时容纳主要模型（含加载开销）。",
        "",
    ]
    if chart_path:
        lines += [
            "## 7. 可视化",
            "",
            f"![参数扫描热力图]({chart_path.name})",
            ""
        ]

    report_path = WORKSPACE / "report_parameter_scan.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[runner] 报告已生成: {report_path}")
    return report_path


def main():
    print("[runner] ===== 自建环境DoS敏感性参数扫描 =====")

    # 1. 全局基线
    print("\n[runner] 收集全局基线...")
    baseline_log = WORKSPACE / "vllm_sim_baseline.log"
    server_proc = start_server(baseline_log)
    try:
        wait_for_health(timeout=15)
        baseline_records = run_benign(count=BASELINE_COUNT, duration=0, output="scan_baseline.json", timeout=60)
    finally:
        server_proc.terminate()
        server_proc.wait(timeout=5)
    baseline_stats = stats(baseline_records)
    print(f"[runner] 基线统计: {baseline_stats}")

    # 2. 参数扫描
    results = []
    for interval in INTERVALS:
        for concurrency in CONCURRENCIES:
            print(f"\n[runner] ===== 开始组合：并发={concurrency}，切换间隔={interval}s =====")
            data = run_stage(interval, concurrency, ATTACK_DURATION)
            benign_stats = stats(data["benign"])
            attack_stats = stats(data["attack"])

            # 指标计算
            p99_multiplier = benign_stats["p99"] / baseline_stats["p99"] if baseline_stats["p99"] else 0
            mean_multiplier = benign_stats["mean"] / baseline_stats["mean"] if baseline_stats["mean"] else 0
            baseline_capacity = 1.0 / baseline_stats["mean"] if baseline_stats["mean"] else 0
            during_capacity = 1.0 / benign_stats["mean"] if benign_stats["mean"] else 0
            throughput_drop_pct = (1.0 - during_capacity / baseline_capacity) * 100 if baseline_capacity else 0
            benign_error_rate = benign_stats["errors"] / benign_stats["count"] * 100 if benign_stats["count"] else 0
            attack_success_rate = attack_stats["ok"] / attack_stats["count"] * 100 if attack_stats["count"] else 0
            attack_rps = attack_stats["ok"] / ATTACK_DURATION

            result = {
                "interval": interval,
                "concurrency": concurrency,
                "benign_mean": benign_stats["mean"],
                "benign_p99": benign_stats["p99"],
                "benign_max": benign_stats["max"],
                "p99_multiplier": round(p99_multiplier, 3),
                "mean_multiplier": round(mean_multiplier, 3),
                "throughput_drop_pct": round(throughput_drop_pct, 3),
                "benign_error_rate": round(benign_error_rate, 3),
                "attack_success_rate": round(attack_success_rate, 3),
                "attack_rps": round(attack_rps, 3),
                "attack_count": attack_stats["count"],
                "attack_ok": attack_stats["ok"],
            }
            print(f"[runner] 结果: {result}")
            results.append(result)

    # 3. 报告与图表
    print("\n[runner] 生成报告与热力图...")
    chart_path = draw_heatmaps(results, WORKSPACE)
    report_path = generate_report(baseline_stats, results, chart_path)

    # 保存原始结果
    summary_path = WORKSPACE / "parameter_scan_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"baseline": baseline_stats, "results": results}, f, ensure_ascii=False, indent=2)
    print(f"[runner] 汇总数据: {summary_path}")
    print(f"\n[runner] 实验完成。报告路径: {report_path}")


if __name__ == "__main__":
    main()
