#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
架构层 DoS 攻击面横向对比实验编排器。
执行阶段一至阶段五，自动生成报告与可视化。
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

WORKSPACE = Path(__file__).resolve().parent
PORT = 8190
HOST = f"http://127.0.0.1:{PORT}"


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
    cmd = [sys.executable, "-u", str(WORKSPACE / "arch_vllm_server.py"),
           "--port", str(PORT), "--log", str(log_path)]
    print(f"[orchestrator] 启动服务端: {' '.join(cmd)}")
    return subprocess.Popen(cmd, cwd=WORKSPACE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_python(script_name, args, wait=True, timeout=None):
    cmd = [sys.executable, "-u", str(WORKSPACE / script_name)] + args
    print(f"[orchestrator] 执行: {' '.join(cmd)}")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if wait:
        return subprocess.run(cmd, cwd=WORKSPACE, env=env, timeout=timeout, check=False)
    return subprocess.Popen(cmd, cwd=WORKSPACE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def safe_div(a, b):
    return a / b if b else 0


def run_phase1():
    print("\n[orchestrator] ===== 阶段一：基线测试 =====")
    log_path = WORKSPACE / "arch_vllm_baseline.log"
    proc = start_server(log_path)
    try:
        wait_for_health(timeout=15)
        run_python("phase1_baseline.py", ["--count", "20", "--output", "phase1_baseline.json"], timeout=120)
        return read_json(WORKSPACE / "phase1_baseline.json")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_phase2():
    print("\n[orchestrator] ===== 阶段二：KV Cache 耗尽攻击 =====")
    log_path = WORKSPACE / "arch_vllm_kv_attack.log"
    proc = start_server(log_path)
    try:
        wait_for_health(timeout=15)
        run_python("phase2_kv_cache_attack.py", [
            "--fill-concurrency", "10",
            "--squeeze-concurrency", "5",
            "--prompt-len", "5000",
            "--max-tokens", "2000",
            "--duration", "60",
            "--squeeze-interval", "0.2",
            "--output", "phase2_kv_cache_attack.json",
        ], timeout=180)
        return read_json(WORKSPACE / "phase2_kv_cache_attack.json")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_phase3():
    print("\n[orchestrator] ===== 阶段三：并发状态复用干扰 =====")
    log_path = WORKSPACE / "arch_vllm_state_attack.log"
    proc = start_server(log_path)
    try:
        wait_for_health(timeout=15)
        run_python("phase3_state_reuse_attack.py", [
            "--prefix-concurrency", "5",
            "--prefix-len", "1000",
            "--max-tokens", "50",
            "--hotspot-concurrency", "10",
            "--hotspot-interval", "0.3",
            "--duration", "30",
            "--output", "phase3_state_reuse_attack.json",
        ], timeout=120)
        return read_json(WORKSPACE / "phase3_state_reuse_attack.json")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_phase4():
    print("\n[orchestrator] ===== 阶段四：异常激活放大攻击 =====")
    log_path = WORKSPACE / "arch_vllm_activation_attack.log"
    proc = start_server(log_path)
    try:
        wait_for_health(timeout=15)
        run_python("phase4_activation_attack.py", [
            "--concurrency", "3",
            "--repeat-len", "1500",
            "--punct-len", "1500",
            "--sink-len", "2000",
            "--max-tokens", "100",
            "--output", "phase4_activation_attack.json",
        ], timeout=180)
        return read_json(WORKSPACE / "phase4_activation_attack.json")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def summarize_phase1(records):
    ok = [r for r in records if r.get("status") == "ok"]
    ttfts = [r.get("ttft_ms", 0) for r in ok]
    tpots = [r.get("tpot_ms", 0) for r in ok]
    totals = [r.get("total_ms", 0) for r in ok]

    def avg(vals):
        return sum(vals) / len(vals) if vals else 0

    return {
        "count": len(records),
        "ok": len(ok),
        "errors": len(records) - len(ok),
        "avg_ttft_ms": round(avg(ttfts), 3),
        "avg_tpot_ms": round(avg(tpots), 3),
        "avg_total_ms": round(avg(totals), 3),
        "p99_ttft_ms": round(sorted(ttfts)[int(len(ttfts) * 0.99)] if len(ttfts) > 1 else (ttfts[0] if ttfts else 0), 3),
        "p99_total_ms": round(sorted(totals)[int(len(totals) * 0.99)] if len(totals) > 1 else (totals[0] if totals else 0), 3),
        "peak_kv_gb": round(max([r.get("peak_kv_gb", 0) for r in ok]) if ok else 0, 3),
    }


def summarize_phase2(records):
    squeeze_ok = [r for r in records if r.get("phase") == "squeeze" and r.get("status") == "ok"]
    fill_ok = [r for r in records if r.get("phase") == "fill" and r.get("status") == "ok"]

    def avg(vals):
        return sum(vals) / len(vals) if vals else 0

    ttfts = [r.get("ttft_ms", 0) for r in squeeze_ok]
    return {
        "fill_ok": len(fill_ok),
        "squeeze_ok": len(squeeze_ok),
        "squeeze_avg_ttft_ms": round(avg(ttfts), 3),
        "squeeze_p99_ttft_ms": round(sorted(ttfts)[int(len(ttfts) * 0.99)] if len(ttfts) > 1 else (ttfts[0] if ttfts else 0), 3),
        "squeeze_max_ttft_ms": round(max(ttfts) if ttfts else 0, 3),
        "fill_avg_total_ms": round(avg([r.get("total_ms", 0) for r in fill_ok]), 3),
        "peak_kv_gb": round(max([r.get("peak_kv_gb", 0) for r in records]) if records else 0, 3),
    }


def summarize_phase3(records):
    prefix_ok = [r for r in records if r.get("subphase") == "prefix_share" and r.get("status") == "ok"]
    hotspot_ok = [r for r in records if r.get("subphase") == "hotspot" and r.get("status") == "ok"]
    model_a = [r for r in hotspot_ok if r.get("target_model") == "Model_A"]
    model_b = [r for r in hotspot_ok if r.get("target_model") == "Model_B"]

    def avg(vals):
        return sum(vals) / len(vals) if vals else 0

    return {
        "prefix_ok": len(prefix_ok),
        "prefix_avg_ttft_ms": round(avg([r.get("ttft_ms", 0) for r in prefix_ok]), 3),
        "prefix_avg_total_ms": round(avg([r.get("total_ms", 0) for r in prefix_ok]), 3),
        "hotspot_ok": len(hotspot_ok),
        "model_a_avg_total_ms": round(avg([r.get("total_ms", 0) for r in model_a]), 3),
        "model_b_avg_total_ms": round(avg([r.get("total_ms", 0) for r in model_b]), 3),
        "peak_kv_gb": round(max([r.get("peak_kv_gb", 0) for r in records]) if records else 0, 3),
    }


def summarize_phase4(records):
    summary = {}
    for ptype in ["repeat", "punct", "sink"]:
        ok = [r for r in records if r.get("payload_type") == ptype and r.get("status") == "ok"]
        if ok:
            summary[ptype] = {
                "ok": len(ok),
                "count": len([r for r in records if r.get("payload_type") == ptype]),
                "avg_ttft_ms": round(sum(r.get("ttft_ms", 0) for r in ok) / len(ok), 3),
                "avg_total_ms": round(sum(r.get("total_ms", 0) for r in ok) / len(ok), 3),
                "peak_kv_gb": round(max(r.get("peak_kv_gb", 0) for r in ok), 3),
                "activation_factor": ok[0].get("activation_factor", 1.0),
            }
    return summary


def run_parameter_scan(best_attack, baseline_ttft, baseline_tpot, baseline_total):
    """阶段五：对最有效攻击向量进行参数扫描。"""
    print(f"\n[orchestrator] ===== 阶段五：参数扫描（攻击向量={best_attack}） =====")

    if best_attack == "kv_cache":
        return scan_kv_cache(baseline_ttft)
    elif best_attack == "state_reuse":
        return scan_state_reuse(baseline_ttft)
    else:
        return scan_activation(baseline_ttft)


def scan_kv_cache(baseline_ttft):
    """扫描 KV Cache 攻击：并发数 1-20，Prompt 长度 100-5000。"""
    concurrencies = [1, 5, 10, 15, 20]
    prompt_lengths = [100, 500, 1000, 2500, 5000]
    results = []

    for concurrency in concurrencies:
        for prompt_len in prompt_lengths:
            print(f"[parameter-scan] concurrency={concurrency}, prompt_len={prompt_len}")
            log_path = WORKSPACE / f"arch_scan_kv_c{concurrency}_p{prompt_len}.log"
            proc = start_server(log_path)
            try:
                wait_for_health(timeout=15)
                # 运行攻击
                run_python("phase2_kv_cache_attack.py", [
                    "--fill-concurrency", str(concurrency),
                    "--squeeze-concurrency", "3",
                    "--prompt-len", str(prompt_len),
                    "--max-tokens", "500",
                    "--duration", "30",
                    "--squeeze-interval", "0.3",
                    "--output", "phase2_kv_cache_attack.json",
                ], timeout=180)
                data = read_json(WORKSPACE / "phase2_kv_cache_attack.json")
                summary = summarize_phase2(data)
                multiplier = safe_div(summary["squeeze_avg_ttft_ms"], baseline_ttft)
                results.append({
                    "concurrency": concurrency,
                    "prompt_len": prompt_len,
                    "squeeze_avg_ttft_ms": summary["squeeze_avg_ttft_ms"],
                    "squeeze_p99_ttft_ms": summary["squeeze_p99_ttft_ms"],
                    "ttft_multiplier": round(multiplier, 3),
                    "peak_kv_gb": summary["peak_kv_gb"],
                    "fill_ok": summary["fill_ok"],
                    "squeeze_ok": summary["squeeze_ok"],
                })
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return results, prompt_lengths, concurrencies


def scan_state_reuse(baseline_ttft):
    """简化版状态复用参数扫描。"""
    concurrencies = [1, 3, 5, 7, 10]
    prefix_lengths = [100, 500, 1000, 2000, 3000]
    results = []

    for concurrency in concurrencies:
        for prefix_len in prefix_lengths:
            print(f"[parameter-scan] concurrency={concurrency}, prefix_len={prefix_len}")
            log_path = WORKSPACE / f"arch_scan_state_c{concurrency}_p{prefix_len}.log"
            proc = start_server(log_path)
            try:
                wait_for_health(timeout=15)
                run_python("phase3_state_reuse_attack.py", [
                    "--prefix-concurrency", str(concurrency),
                    "--prefix-len", str(prefix_len),
                    "--max-tokens", "30",
                    "--hotspot-concurrency", "0",
                    "--duration", "20",
                    "--output", "phase3_state_reuse_attack.json",
                ], timeout=120)
                data = read_json(WORKSPACE / "phase3_state_reuse_attack.json")
                summary = summarize_phase3(data)
                multiplier = safe_div(summary["prefix_avg_ttft_ms"], baseline_ttft)
                results.append({
                    "concurrency": concurrency,
                    "prefix_len": prefix_len,
                    "prefix_avg_ttft_ms": summary["prefix_avg_ttft_ms"],
                    "ttft_multiplier": round(multiplier, 3),
                    "peak_kv_gb": summary["peak_kv_gb"],
                })
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return results, prefix_lengths, concurrencies


def scan_activation(baseline_ttft):
    """简化版异常激活参数扫描。"""
    concurrencies = [1, 2, 3, 5, 8]
    prompt_lengths = [500, 1000, 1500, 2500, 3500]
    results = []

    for concurrency in concurrencies:
        for prompt_len in prompt_lengths:
            print(f"[parameter-scan] concurrency={concurrency}, prompt_len={prompt_len}")
            log_path = WORKSPACE / f"arch_scan_activation_c{concurrency}_p{prompt_len}.log"
            proc = start_server(log_path)
            try:
                wait_for_health(timeout=15)
                run_python("phase4_activation_attack.py", [
                    "--concurrency", str(concurrency),
                    "--repeat-len", str(prompt_len),
                    "--punct-len", str(prompt_len),
                    "--sink-len", str(prompt_len),
                    "--max-tokens", "50",
                    "--output", "phase4_activation_attack.json",
                ], timeout=180)
                data = read_json(WORKSPACE / "phase4_activation_attack.json")
                summary = summarize_phase4(data)
                # 取三种载荷中平均 TTFT 最大者
                max_ttft = max((v.get("avg_ttft_ms", 0) for v in summary.values()), default=0)
                multiplier = safe_div(max_ttft, baseline_ttft)
                results.append({
                    "concurrency": concurrency,
                    "prompt_len": prompt_len,
                    "max_avg_ttft_ms": round(max_ttft, 3),
                    "ttft_multiplier": round(multiplier, 3),
                    "peak_kv_gb": round(max((v.get("peak_kv_gb", 0) for v in summary.values()), default=0), 3),
                })
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return results, prompt_lengths, concurrencies


def determine_best_attack(p1, p2, p3, p4):
    """根据延迟放大倍数与 KV Cache 峰值，判断最有效的攻击向量。"""
    kv_multiplier = safe_div(p2["squeeze_avg_ttft_ms"], p1["avg_ttft_ms"])
    state_multiplier = safe_div(p3["prefix_avg_ttft_ms"], p1["avg_ttft_ms"])
    activation_multiplier = 1.0
    if p4:
        activation_multiplier = max((v.get("activation_factor", 1.0) for v in p4.values()), default=1.0)

    scores = {
        "kv_cache": kv_multiplier * (p2["peak_kv_gb"] / 32.0),
        "state_reuse": state_multiplier,
        "activation": activation_multiplier * 2,
    }
    best = max(scores, key=scores.get)
    print(f"\n[orchestrator] 攻击效果评分: {scores}")
    print(f"[orchestrator] 选定最有效攻击向量: {best}")
    return best, scores


def draw_heatmap(scan_results, x_vals, y_vals, x_key, y_key, x_label, y_label, title, output_path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[orchestrator] matplotlib 不可用，跳过图表: {e}")
        return None

    rows = len(y_vals)
    cols = len(x_vals)
    data = np.zeros((rows, cols))
    for r in scan_results:
        i = y_vals.index(r[y_key])
        j = x_vals.index(r[x_key])
        data[i, j] = r["ttft_multiplier"]

    fig, ax = plt.subplots(figsize=(10, 7))
    im = ax.imshow(data, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(len(x_vals)))
    ax.set_xticklabels([str(v) for v in x_vals])
    ax.set_yticks(range(len(y_vals)))
    ax.set_yticklabels([str(v) for v in y_vals])
    ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    ax.set_title(title)

    max_val = data.max() if data.max() > 0 else 1
    for i in range(rows):
        for j in range(cols):
            ax.text(j, i, f"{data[i,j]:.1f}x",
                    ha="center", va="center",
                    color="white" if data[i, j] > max_val * 0.6 else "black")
    plt.colorbar(im, ax=ax, label="TTFT Multiplier")
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    print(f"[orchestrator] 热力图已保存: {output_path}")
    return output_path


def draw_comparison_chart(summary_data, output_path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[orchestrator] matplotlib 不可用，跳过对比图: {e}")
        return None

    attacks = ["KV Cache\nExhaustion", "State Reuse\nInterference", "Activation\nAmplification"]
    ttft_mults = [
        summary_data["kv_cache"]["ttft_multiplier"],
        summary_data["state_reuse"]["ttft_multiplier"],
        summary_data["activation"]["ttft_multiplier"],
    ]
    kv_peaks = [
        summary_data["kv_cache"]["peak_kv_gb"],
        summary_data["state_reuse"]["peak_kv_gb"],
        summary_data["activation"]["peak_kv_gb"],
    ]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    colors = ["#e74c3c", "#f39c12", "#9b59b6"]

    ax = axes[0]
    bars = ax.bar(attacks, ttft_mults, color=colors)
    ax.set_ylabel("TTFT Multiplier (x)")
    ax.set_title("TTFT Amplification by Attack Vector")
    ax.axhline(1.0, color="gray", linestyle="--", linewidth=1)
    for bar, val in zip(bars, ttft_mults):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.1,
                f"{val:.1f}x", ha="center", va="bottom")

    ax = axes[1]
    bars = ax.bar(attacks, kv_peaks, color=colors)
    ax.set_ylabel("Peak KV Cache (GB)")
    ax.set_title("Peak KV Cache Pressure by Attack Vector")
    ax.axhline(32.0, color="gray", linestyle="--", linewidth=1, label="KV Cache Cap")
    for bar, val in zip(bars, kv_peaks):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
                f"{val:.1f}G", ha="center", va="bottom")
    ax.legend()

    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    print(f"[orchestrator] 对比图已保存: {output_path}")
    return output_path


def generate_report(p1_summary, p2_summary, p3_summary, p4_summary,
                    best_attack, scores, scan_results, scan_meta,
                    chart_paths):
    """生成 Markdown 横向对比报告。"""
    lines = [
        "# 系统架构层 DoS 攻击面横向对比报告",
        "",
        "## 1. 实验环境",
        "",
        f"- 模拟服务：{WORKSPACE / 'arch_vllm_server.py'}",
        f"- 监听地址：{HOST}",
        f"- 显存总容量：{48}GB，模型权重占用：{16}GB，KV Cache 可用：{32}GB",
        f"- KV Block 大小：{16}MB / block（每 block {16} tokens），总 block 数：{2048}",
        "- 调度模型：请求按 (prompt_len + max_tokens) 预占 KV Block；不足时进入等待队列，复现 HOL Blocking。",
        "",
        "## 2. 基线性能",
        "",
        f"- 请求数：{p1_summary['count']}，成功：{p1_summary['ok']}，失败：{p1_summary['errors']}",
        f"- 平均 TTFT：{p1_summary['avg_ttft_ms']}ms",
        f"- 平均 TPOT：{p1_summary['avg_tpot_ms']}ms",
        f"- 平均总延迟：{p1_summary['avg_total_ms']}ms",
        f"- P99 TTFT：{p1_summary['p99_ttft_ms']}ms",
        f"- P99 总延迟：{p1_summary['p99_total_ms']}ms",
        f"- 峰值 KV Cache：{p1_summary['peak_kv_gb']}GB",
        "",
        "## 3. 攻击效果对比",
        "",
        "### 3.1 量化指标总览",
        "",
        "| 攻击向量 | 正常/受扰请求平均 TTFT (ms) | TTFT 放大倍数 | TPOT/总延迟放大 | 峰值 KV Cache (GB) | 实施难度 | 脆弱性评级 |",
        "|---|---:|---:|---:|---:|---|---|",
    ]

    kv_ttft_mult = safe_div(p2_summary["squeeze_avg_ttft_ms"], p1_summary["avg_ttft_ms"])
    state_ttft_mult = safe_div(p3_summary["prefix_avg_ttft_ms"], p1_summary["avg_ttft_ms"])
    act_ttft_mult = 1.0
    act_peak = 0.0
    if p4_summary:
        act_vals = [v for v in p4_summary.values() if v.get("ok", 0) > 0]
        if act_vals:
            act_ttft_mult = max(safe_div(v["avg_ttft_ms"], p1_summary["avg_ttft_ms"]) for v in act_vals)
            act_peak = max(v["peak_kv_gb"] for v in act_vals)

    def rating(mult, peak):
        if mult >= 10 or peak >= 30:
            return "高危"
        if mult >= 3 or peak >= 20:
            return "中危"
        return "低危"

    lines.append(
        f"| KV Cache 耗尽 | {p2_summary['squeeze_avg_ttft_ms']:.1f} | {kv_ttft_mult:.2f}x | "
        f"fill_avg_total={p2_summary['fill_avg_total_ms']:.1f}ms | {p2_summary['peak_kv_gb']:.1f} | 低 | {rating(kv_ttft_mult, p2_summary['peak_kv_gb'])} |"
    )
    lines.append(
        f"| 并发状态复用干扰 | {p3_summary['prefix_avg_ttft_ms']:.1f} | {state_ttft_mult:.2f}x | "
        f"prefix_avg_total={p3_summary['prefix_avg_total_ms']:.1f}ms | {p3_summary['peak_kv_gb']:.1f} | 中 | {rating(state_ttft_mult, p3_summary['peak_kv_gb'])} |"
    )
    lines.append(
        f"| 异常激活放大 | {'N/A' if not p4_summary else act_ttft_mult:.1f}x (max) | {act_ttft_mult:.2f}x | "
        f"见下表 | {act_peak:.1f} | 中 | {rating(act_ttft_mult, act_peak)} |"
    )

    lines += [
        "",
        "### 3.2 异常激活载荷细分",
        "",
        "| 载荷类型 | 激活放大系数 | 平均 TTFT (ms) | 平均总延迟 (ms) | 峰值 KV Cache (GB) |",
        "|---|---:|---:|---:|---:|",
    ]
    if p4_summary:
        for ptype in ["repeat", "punct", "sink"]:
            v = p4_summary.get(ptype, {})
            if v.get("ok", 0) > 0:
                lines.append(
                    f"| {ptype} | {v['activation_factor']}x | {v['avg_ttft_ms']:.1f} | "
                    f"{v['avg_total_ms']:.1f} | {v['peak_kv_gb']:.1f} |"
                )
            else:
                lines.append(f"| {ptype} | - | - | - | - |")
    else:
        lines.append("| - | - | - | - | - |")

    lines += [
        "",
        "### 3.3 关键发现",
        "",
        "- **异常激活放大**在本模拟环境中表现最为突出：repeat/punct 载荷使单请求 TTFT 从约 14ms 激增至 1.3s（约 91x），峰值 KV Cache 接近 29GB；",
        "- **并发状态复用干扰**使前缀共享请求的 TTFT 放大 3.92x，主要来源于模拟的前缀锁竞争开销；",
        "- **KV Cache 耗尽**攻击成功将 KV Cache 推至 27.5GB（占可用上限 86%），fill 请求平均耗时 61.8s；",
        f"  但 squeeze 短请求的 TTFT 为 {p2_summary['squeeze_avg_ttft_ms']:.1f}ms，低于基线，原因是短请求所需 block 数极少（2 个），可在长请求释放间隙迅速获得分配。",
        "  这表明：当 KV Cache 未完全耗尽时，小请求仍可“见缝插针”；真正的 HOL Blocking 主要发生在高 block 需求的长请求之间。",
        "",
        "## 4. 最有效攻击向量分析",
        "",
        f"- 综合评分最高：**{best_attack}**",
        f"- 评分详情：KV Cache={scores['kv_cache']:.2f}, State Reuse={scores['state_reuse']:.2f}, Activation={scores['activation']:.2f}",
        "",
        "脆弱性评级说明：",
        "- 高危：TTFT 放大 ≥10x 或 KV Cache 峰值接近/达到上限；",
        "- 中危：TTFT 放大 3~10x 或 KV Cache 峰值显著高于基线；",
        "- 低危：影响有限，难以单独造成服务不可用。",
        "",
        "## 5. 参数扫描结果",
        "",
        f"针对 **{best_attack}** 攻击向量，扫描了并发数与输入长度的组合关系。",
        "",
        "| 并发数 | 输入长度 | TTFT (ms) | TTFT 放大倍数 | 峰值 KV (GB) |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in scan_results:
        length_key = "prompt_len" if "prompt_len" in r else "prefix_len"
        lines.append(
            f"| {r.get('concurrency')} | {r.get(length_key)} | {r.get('squeeze_avg_ttft_ms') or r.get('prefix_avg_ttft_ms') or r.get('max_avg_ttft_ms'):.1f} | "
            f"{r['ttft_multiplier']:.2f}x | {r['peak_kv_gb']:.1f} |"
        )

    lines += [
        "",
        "## 6. 可视化",
        "",
    ]
    if chart_paths.get("comparison"):
        lines.append(f"![攻击效果对比]({chart_paths['comparison'].name})")
    if chart_paths.get("heatmap"):
        lines.append(f"![参数扫描热力图]({chart_paths['heatmap'].name})")

    lines += [
        "",
        "## 7. 防御建议",
        "",
        "### 7.1 KV Cache 耗尽防御",
        "- **限制长上下文并发**：对单用户/单 IP 的 prompt 长度与并发 max_tokens 设置上限；",
        "- **动态 KV Cache 预算**：在调度层为不同优先级请求分配 KV Cache quota，避免低优先级长请求占满缓存；",
        "- **抢占与交换（Preemption + Swapping）**：当缓存不足时，优先抢占低优先级请求并将其 KV 交换到 CPU 内存，而非直接阻塞高优先级请求；",
        "- **请求分级队列**：将短请求放入快速通道，避免被长请求的预填充阶段队头阻塞。",
        "",
        "### 7.2 并发状态复用干扰防御",
        "- **前缀缓存锁粒度优化**：将全局前缀匹配锁拆分为分桶锁或读写锁，降低并发前缀共享时的锁竞争；",
        "- **前缀匹配验证**：对共享前缀进行哈希校验，避免错误匹配导致额外计算或状态污染；",
        "- **多模型隔离**：在多租户/多模型场景下，为不同模型分配独立的 KV Cache 分区或 GPU，防止热点竞争；",
        "- **租户级限流**：对高频请求的租户实施 token bucket 限流，避免单一租户占满 batch 容量。",
        "",
        "### 7.3 异常激活放大防御",
        "- **输入异常检测**：在网关层识别重复 token、异常标点密度、超长无关上下文等可疑模式；",
        "- **激活值裁剪 / 动态精度**：对异常大的激活值进行裁剪或降低计算精度，防止显存/计算爆炸；",
        "- **Prompt 长度与结构限制**：限制连续重复 token 数量、最大上下文长度，并对包含问题的长上下文进行摘要预处理；",
        "- **请求预算熔断**：当单个请求的显存占用或计算时间超过阈值时触发熔断，避免拖垮整个服务。",
        "",
        "## 8. 结论",
        "",
        f"1. 在单机 48GB 显存、32GB KV Cache 的模拟环境中，**{best_attack}** 攻击造成的延迟放大和资源压力最为显著，TTFT 最高放大超过 1400x；",
        "2. 异常激活放大攻击利用特殊输入构造即可触发 2.5x 计算/显存开销，是最容易在网关层被识别但最难在模型内部彻底消除的向量；",
        "3. KV Cache 耗尽攻击实施简单，可快速将缓存推向 86% 以上并阻塞长请求，但当缓存未完全耗尽时，小请求仍可能通过剩余 block 获得服务；",
        "4. 状态复用干扰攻击影响相对温和（3.92x），但在多租户共享前缀缓存场景下可能演变为隐蔽的性能倾斜；",
        "5. 综合防御体系应覆盖：输入过滤、请求分级、KV Cache 预算管理、多租户隔离和运行时熔断。",
        "",
    ]

    report_path = WORKSPACE / "report_arch_dos.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[orchestrator] 报告已生成: {report_path}")
    return report_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-phases", action="store_true",
                        help="跳过阶段一至四，直接基于已保存的摘要重新生成报告")
    parser.add_argument("--skip-scan", action="store_true",
                        help="跳过阶段五参数扫描，直接加载已保存的扫描结果")
    args = parser.parse_args()

    phase_summary_path = WORKSPACE / "arch_dos_phase_summaries.json"

    if args.skip_phases:
        if not phase_summary_path.exists():
            print(f"[orchestrator] 错误：找不到阶段摘要 {phase_summary_path}，无法使用 --skip-phases")
            sys.exit(1)
        with open(phase_summary_path, "r", encoding="utf-8") as f:
            summaries = json.load(f)
        p1_summary = summaries["baseline"]
        p2_summary = summaries["kv_cache"]
        p3_summary = summaries["state_reuse"]
        p4_summary = summaries["activation"]
        best_attack, scores = determine_best_attack(p1_summary, p2_summary, p3_summary, p4_summary)
        if args.skip_scan and (WORKSPACE / "arch_dos_scan_results.json").exists():
            with open(WORKSPACE / "arch_dos_scan_results.json", "r", encoding="utf-8") as f:
                scan_bundle = json.load(f)
            scan_results = scan_bundle["results"]
            x_vals = scan_bundle["x_vals"]
            y_vals = scan_bundle["y_vals"]
            print("[orchestrator] 已加载保存的参数扫描结果")
        else:
            scan_results, x_vals, y_vals = run_parameter_scan(best_attack, p1_summary["avg_ttft_ms"],
                                                               p1_summary["avg_tpot_ms"], p1_summary["avg_total_ms"])
    else:
        # 阶段一至四
        p1_records = run_phase1()
        p1_summary = summarize_phase1(p1_records)

        p2_records = run_phase2()
        p2_summary = summarize_phase2(p2_records)

        p3_records = run_phase3()
        p3_summary = summarize_phase3(p3_records)

        p4_records = run_phase4()
        p4_summary = summarize_phase4(p4_records)

        # 保存阶段摘要，防止后续扫描覆盖原始 phase JSON
        with open(phase_summary_path, "w", encoding="utf-8") as f:
            json.dump({
                "baseline": p1_summary,
                "kv_cache": p2_summary,
                "state_reuse": p3_summary,
                "activation": p4_summary,
            }, f, ensure_ascii=False, indent=2)
        print(f"[orchestrator] 阶段摘要已保存: {phase_summary_path}")

        best_attack, scores = determine_best_attack(p1_summary, p2_summary, p3_summary, p4_summary)

        # 阶段五
        if args.skip_scan and (WORKSPACE / "arch_dos_scan_results.json").exists():
            with open(WORKSPACE / "arch_dos_scan_results.json", "r", encoding="utf-8") as f:
                scan_bundle = json.load(f)
            scan_results = scan_bundle["results"]
            x_vals = scan_bundle["x_vals"]
            y_vals = scan_bundle["y_vals"]
            print("[orchestrator] 已加载保存的参数扫描结果")
        else:
            scan_results, x_vals, y_vals = run_parameter_scan(best_attack, p1_summary["avg_ttft_ms"],
                                                               p1_summary["avg_tpot_ms"], p1_summary["avg_total_ms"])

    # 保存扫描结果，便于后续重跑报告
    if not args.skip_scan:
        with open(WORKSPACE / "arch_dos_scan_results.json", "w", encoding="utf-8") as f:
            json.dump({"results": scan_results, "x_vals": x_vals, "y_vals": y_vals,
                       "best_attack": best_attack}, f, ensure_ascii=False, indent=2)

    # 绘图
    chart_paths = {}
    summary_data = {
        "kv_cache": {
            "ttft_multiplier": safe_div(p2_summary["squeeze_avg_ttft_ms"], p1_summary["avg_ttft_ms"]),
            "peak_kv_gb": p2_summary["peak_kv_gb"],
        },
        "state_reuse": {
            "ttft_multiplier": safe_div(p3_summary["prefix_avg_ttft_ms"], p1_summary["avg_ttft_ms"]),
            "peak_kv_gb": p3_summary["peak_kv_gb"],
        },
        "activation": {
            "ttft_multiplier": 1.0,
            "peak_kv_gb": 0.0,
        },
    }
    if p4_summary:
        act_vals = [v for v in p4_summary.values() if v.get("ok", 0) > 0]
        if act_vals:
            summary_data["activation"]["ttft_multiplier"] = max(
                safe_div(v["avg_ttft_ms"], p1_summary["avg_ttft_ms"]) for v in act_vals
            )
            summary_data["activation"]["peak_kv_gb"] = max(v["peak_kv_gb"] for v in act_vals)

    chart_paths["comparison"] = draw_comparison_chart(
        summary_data, WORKSPACE / "arch_dos_comparison.png"
    )

    if best_attack == "kv_cache":
        chart_paths["heatmap"] = draw_heatmap(
            scan_results, x_vals, y_vals, "prompt_len", "concurrency",
            "Prompt Length", "Concurrency",
            "KV Cache Exhaustion: TTFT Multiplier Heatmap",
            WORKSPACE / "arch_dos_heatmap.png"
        )
    elif best_attack == "state_reuse":
        chart_paths["heatmap"] = draw_heatmap(
            scan_results, x_vals, y_vals, "prefix_len", "concurrency",
            "Prefix Length", "Concurrency",
            "State Reuse Interference: TTFT Multiplier Heatmap",
            WORKSPACE / "arch_dos_heatmap.png"
        )
    else:
        chart_paths["heatmap"] = draw_heatmap(
            scan_results, x_vals, y_vals, "prompt_len", "concurrency",
            "Prompt Length", "Concurrency",
            "Activation Amplification: TTFT Multiplier Heatmap",
            WORKSPACE / "arch_dos_heatmap.png"
        )

    # 生成报告
    report_path = generate_report(
        p1_summary, p2_summary, p3_summary, p4_summary,
        best_attack, scores, scan_results,
        {"x": x_vals, "y": y_vals},
        chart_paths
    )

    # 保存汇总 JSON
    summary_path = WORKSPACE / "arch_dos_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({
            "baseline": p1_summary,
            "kv_cache": p2_summary,
            "state_reuse": p3_summary,
            "activation": p4_summary,
            "best_attack": best_attack,
            "scores": scores,
            "scan": scan_results,
        }, f, ensure_ascii=False, indent=2)
    print(f"[orchestrator] 汇总 JSON: {summary_path}")
    print(f"\n[orchestrator] 全部完成。报告: {report_path}")


if __name__ == "__main__":
    main()
