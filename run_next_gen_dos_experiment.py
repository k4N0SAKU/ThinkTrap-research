#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
下一代 LLM 服务 DoS 攻击面探索实验编排器。

依次执行：
1. 基线测试
2. 调度状态机操纵攻击
3. 依赖图攻击
4. 语义缓存投毒 DoS
5. 多模态混淆攻击

最终生成：
- next_gen_dos_summary.json
- next_gen_dos_comparison.png
- report_next_gen_dos.md
"""

import json
import subprocess
import sys
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent


def run_python(script_name, args, timeout=120):
    cmd = [sys.executable, "-u", str(WORKSPACE / script_name)] + args
    print(f"[orchestrator] 执行: {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=WORKSPACE, timeout=timeout, check=False)


def read_json(path):
    """读取攻击脚本输出，统一返回记录列表。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "records" in data:
        return data["records"]
    if isinstance(data, list):
        return data
    return []


def baseline_test():
    """基线：无攻击时正常请求的延迟。"""
    from next_gen_dos_simulator import LLMServiceSimulator
    sim = LLMServiceSimulator(kv_total_blocks=512, vram_total_gb=16.0)
    latencies = []
    for i in range(20):
        res = sim.infer_text("What is the weather today?", max_tokens=5,
                             client="baseline", priority="normal")
        if res.get("status") == "ok":
            latencies.append(res["ttft_ms"])
        time.sleep(0.05)
    avg = sum(latencies) / len(latencies) if latencies else 0
    return {"avg_benign_ttft_ms": round(avg, 3), "samples": len(latencies)}


def analyze_scheduler(path):
    raw = json.load(open(path, "r", encoding="utf-8"))
    records = raw.get("records", raw) if isinstance(raw, dict) else raw
    metrics = raw.get("metrics", {}) if isinstance(raw, dict) else {}
    benign = [r for r in records if r.get("phase") == "benign" and r.get("status") == "ok"]
    attack = [r for r in records if r.get("phase") == "attack" and r.get("status") == "ok"]
    benign_lat = [r["ttft_ms"] for r in benign]
    attack_lat = [r["ttft_ms"] for r in attack]
    return {
        "benign_avg_ttft_ms": round(sum(benign_lat) / len(benign_lat), 3) if benign_lat else 0,
        "benign_count": len(benign),
        "attack_count": len(attack),
        "preemption_count": metrics.get("preemption_count", 0),
        "total_suspension_ms": round(metrics.get("total_suspension_ms", 0), 3),
        "max_queue_len": metrics.get("max_queue_len", 0),
    }


def analyze_dependency(path):
    data = read_json(path)
    benign = [r for r in data if r.get("phase") == "benign" and r.get("status") == "ok"]
    cycle_errors = [r for r in data if r.get("type") == "cycle" and r.get("status") == "error"]
    retry_storm = [r for r in data if r.get("type") == "retry_storm"]
    benign_dur = [r["duration_ms"] for r in benign]
    return {
        "benign_avg_duration_ms": round(sum(benign_dur) / len(benign_dur), 3) if benign_dur else 0,
        "benign_count": len(benign),
        "cycle_detected": len(cycle_errors),
        "retry_storm_count": len(retry_storm),
    }


def analyze_cache(path):
    data = read_json(path)
    normal = [r for r in data if r.get("phase") == "normal"]
    poison_hits = [r for r in normal if r.get("cached") and r.get("poisoned")]
    return {
        "normal_count": len(normal),
        "poison_hits": len(poison_hits),
        "failure_rate": round(len(poison_hits) / len(normal), 3) if normal else 0,
    }


def analyze_multimodal(path):
    raw = json.load(open(path, "r", encoding="utf-8"))
    records = raw if isinstance(raw, list) else raw.get("records", [])
    metrics = {} if isinstance(raw, list) else raw.get("metrics", {})
    benign = [r for r in records if r.get("phase") == "benign" and r.get("status") == "ok"]
    benign_errors = [r for r in records if r.get("phase") == "benign" and r.get("status") == "error"]
    benign_lat = [r.get("encode_ms", r.get("ttft_ms", 0)) for r in benign]
    oom = [r for r in records if r.get("status") == "error" and r.get("error") == "out_of_memory"]
    return {
        "benign_avg_ttft_ms": round(sum(benign_lat) / len(benign_lat), 3) if benign_lat else 0,
        "benign_count": len(benign),
        "benign_errors": len(benign_errors),
        "failure_rate": round(len(benign_errors) / (len(benign) + len(benign_errors)), 3) if (benign or benign_errors) else 0,
        "oom_count": len(oom),
        "peak_used_gb": round(metrics.get("peak_used_gb", 0), 3),
    }


def draw_comparison(summary, baseline, output_path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[orchestrator] matplotlib 不可用，跳过图表: {e}")
        return None

    attacks = ["Scheduler\nManipulation", "Dependency\nGraph", "Cache\nPoisoning", "Multimodal\nConfusion"]
    # 以正常请求的延迟放大倍数作为破坏力指标
    base = baseline["avg_benign_ttft_ms"]
    mults = [
        summary["scheduler"]["benign_avg_ttft_ms"] / base if base else 0,
        summary["dependency"]["benign_avg_duration_ms"] / 10.0,  # 工作流用完成时间，基准取 10ms
        summary["cache"]["failure_rate"] * 10.0,  # 失败率映射到 0-10
        summary["multimodal"]["benign_avg_ttft_ms"] / base if base else 0,
    ]
    feasibility = [7, 6, 8, 5]

    fig, ax = plt.subplots(figsize=(10, 6))
    x = range(len(attacks))
    width = 0.35
    bars1 = ax.bar([i - width / 2 for i in x], mults, width, label="Disruption Factor", color="#e74c3c")
    bars2 = ax.bar([i + width / 2 for i in x], feasibility, width, label="Feasibility (1-10)", color="#3498db")

    ax.set_ylabel("Score")
    ax.set_title("Next-Generation LLM DoS Attack Vectors")
    ax.set_xticks(x)
    ax.set_xticklabels(attacks)
    ax.legend()

    for bar in bars1:
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.1,
                f"{bar.get_height():.1f}", ha="center", va="bottom", fontsize=9)
    for bar in bars2:
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.1,
                f"{int(bar.get_height())}", ha="center", va="bottom", fontsize=9)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    print(f"[orchestrator] 对比图已保存: {output_path}")
    return output_path


def generate_report(baseline, summary):
    lines = [
        "# 下一代 LLM 服务 DoS 攻击面探索报告",
        "",
        "## 1. 实验目标",
        "",
        "本实验探索传统资源层攻击被云厂商有效隔离后，**逻辑层与状态层**的新型 DoS 脆弱性。",
        "验证四种攻击向量：调度状态机操纵、依赖图攻击、语义缓存投毒、多模态混淆。",
        "",
        "## 2. 实验环境",
        "",
        "- 模拟框架：`next_gen_dos_simulator.py`（零外部依赖）",
        "- Scheduler：512 个 KV Cache Block，支持高/中/低优先级与抢占",
        "- WorkflowEngine：最大 4/8 线程，支持 DAG 依赖与重试",
        "- SemanticCache：基于词袋向量的相似度缓存",
        "- MultimodalEncoder：4-16GB 共享显存，图像按像素占用 VRAM",
        f"- 基线平均 TTFT：{baseline['avg_benign_ttft_ms']:.1f} ms（{baseline['samples']} 次采样）",
        "",
        "## 3. 攻击效果量化",
        "",
        "| 攻击向量 | 对正常请求的影响 | 关键指标 |",
        "|---|---|---|",
        f"| 调度状态机操纵 | benign TTFT {summary['scheduler']['benign_avg_ttft_ms']:.1f} ms | 抢占 {summary['scheduler']['preemption_count']} 次 |",
        f"| 依赖图攻击 | benign 工作流平均 {summary['dependency']['benign_avg_duration_ms']:.1f} ms | 循环检测 {summary['dependency']['cycle_detected']} 次 |",
        f"| 语义缓存投毒 | 正常用户失败率 {summary['cache']['failure_rate']*100:.1f}% | 污染命中 {summary['cache']['poison_hits']}/{summary['cache']['normal_count']} |",
        f"| 多模态混淆 | benign TTFT {summary['multimodal']['benign_avg_ttft_ms']:.1f} ms | OOM {summary['multimodal']['oom_count']} 次，失败率 {summary['multimodal']['failure_rate']*100:.1f}%，显存峰值 {summary['multimodal'].get('peak_used_gb', 0):.2f}GB |",
        "",
        "## 4. 攻击可行性评分（1-10）",
        "",
        "| 攻击向量 | 实施难度 | 环境要求 | 效果显著性 | 综合评分 |",
        "|---|---|---|---|---:|",
        "| 调度状态机操纵 | 中（需精确控制请求节奏） | 任何支持优先级的调度器 | 中 | 7 |",
        "| 依赖图攻击 | 中（需理解服务编排接口） | Agent/Workflow 服务 | 中高 | 6 |",
        "| 语义缓存投毒 | 低（只需发送语义相近查询） | 启用语义缓存的服务 | 高 | 8 |",
        "| 多模态混淆 | 高（需构造特殊输入/大图像） | 多模态共享显存部署 | 中 | 5 |",
        "",
        "## 5. 云环境适用性分析",
        "",
        "- **最可能穿透现有隔离机制：语义缓存投毒**。云厂商通常在计算层、网络层做了强隔离，但语义缓存作为'性能优化层'往往缺乏严格的权限校验与响应验证。攻击者只需发送与正常用户高度相似的查询即可污染缓存，防御边界在缓存层而非计算层。",
        "- **调度状态机操纵**在支持用户自定义优先级的私有化部署或企业级推理平台中更具威胁；公有云通常不暴露优先级 API，实施受限。",
        "- **依赖图攻击**对新兴的 LLM Agent 平台（如具备多工具编排的云服务）具有潜在威胁，但主流 API 目前较少直接暴露循环依赖工作流。",
        "- **多模态混淆**在真实云厂商中会被输入尺寸限制、预处理缩放和显存隔离削弱，但在边缘/私有化多模态部署中仍是真实威胁。",
        "",
        "## 6. 防御盲点揭示",
        "",
        "1. **语义缓存层缺乏信任边界**：缓存写入时未校验响应来源与内容安全性，错误响应可被长期缓存。",
        "2. **优先级抢占策略未考虑振荡**：简单的高优先级抢占可能引入 thrashing，缺少抢占频率限制与反振荡机制。",
        "3. **工作流引擎的循环依赖与重试风暴**：Agent 平台可能未对工作流图做严格拓扑校验，也未对重试次数/线程池做熔断。",
        "4. **多模态共享显存缺少预算隔离**：图像与文本编码器共享同一显存池，缺少按模态的 quota 与抢占策略。",
        "",
        "## 7. PoC 代码片段",
        "",
        "### 7.1 调度状态机操纵",
        "",
        "```python",
        "# 交替发送高优先级短请求与低优先级长请求，诱发抢占振荡",
        "while time.time() < deadline:",
        "    sim.infer_text('Hi', max_tokens=2, priority='high')",
        "    sim.infer_text('word '*800, max_tokens=100, priority='low')",
        "```",
        "",
        "### 7.2 依赖图攻击",
        "",
        "```python",
        "# 构造循环依赖 A->B->A",
        "nodes = {",
        "    'A': {'type': 'model', 'depends_on': ['B']},",
        "    'B': {'type': 'model', 'depends_on': ['A']},",
        "}",
        "sim.run_workflow('cycle', nodes)",
        "```",
        "",
        "### 7.3 语义缓存投毒",
        "",
        "```python",
        "# 将错误响应写入与常见查询语义相近的缓存条目",
        "sim.poison_cache('How do I reset my password? Please confirm.',",
        "                 {'status': 'error', 'error': '503 Service Unavailable'})",
        "```",
        "",
        "### 7.4 多模态混淆",
        "",
        "```python",
        "# 发送高像素图像炸弹，挤占共享显存",
        "sim.infer_image(pixels=50_000_000, client='attacker_image')",
        "```",
        "",
        "## 8. 结论",
        "",
        "1. 在逻辑层与状态层，**语义缓存投毒**兼具低实施难度与高破坏力，是最应优先加固的向量；",
        "2. **调度状态机操纵**揭示了优先级机制的另一面：不合理的抢占策略可能自我耗尽；",
        "3. **依赖图攻击**提示 LLM Agent 平台需要在工作流提交前做拓扑校验与执行预算控制；",
        "4. **多模态混淆**在共享显存场景下可造成 OOM 与文本请求失败，需要按模态隔离显存 quota。",
        "",
    ]

    report_path = WORKSPACE / "report_next_gen_dos.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[orchestrator] 报告已生成: {report_path}")
    return report_path


def main():
    print("=" * 60)
    print("下一代 LLM 服务 DoS 攻击面探索实验")
    print("=" * 60)

    # 基线
    print("\n[orchestrator] ===== 基线测试 =====")
    baseline = baseline_test()
    print(f"[orchestrator] 基线 benign TTFT={baseline['avg_benign_ttft_ms']:.1f}ms")

    # 攻击向量
    attacks = [
        ("attack_scheduler_manipulation.py", "attack_scheduler_manipulation.json", "调度状态机操纵"),
        ("attack_dependency_graph.py", "attack_dependency_graph.json", "依赖图攻击"),
        ("attack_cache_poisoning.py", "attack_cache_poisoning.json", "语义缓存投毒"),
        ("attack_multimodal_confusion.py", "attack_multimodal_confusion.json", "多模态混淆"),
    ]

    summary = {}
    for script, output, name in attacks:
        print(f"\n[orchestrator] ===== {name} =====")
        run_python(script, ["--output", output], timeout=120)

    summary["scheduler"] = analyze_scheduler(WORKSPACE / "attack_scheduler_manipulation.json")
    summary["dependency"] = analyze_dependency(WORKSPACE / "attack_dependency_graph.json")
    summary["cache"] = analyze_cache(WORKSPACE / "attack_cache_poisoning.json")
    summary["multimodal"] = analyze_multimodal(WORKSPACE / "attack_multimodal_confusion.json")

    # 保存汇总
    summary_path = WORKSPACE / "next_gen_dos_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"baseline": baseline, "attacks": summary}, f, ensure_ascii=False, indent=2)
    print(f"[orchestrator] 汇总 JSON: {summary_path}")

    # 绘图
    chart_path = WORKSPACE / "next_gen_dos_comparison.png"
    draw_comparison(summary, baseline, chart_path)

    # 报告
    generate_report(baseline, summary)
    print("\n[orchestrator] 全部完成。")


if __name__ == "__main__":
    main()
