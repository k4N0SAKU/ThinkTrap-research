#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API架构层DoS实验编排器。

本脚本按顺序执行：
1. 基线测试（real_arch_baseline.py）
2. KV Cache耗尽攻击（real_arch_kv_attack.py）
3. 并发状态复用干扰（real_arch_state_attack.py）
4. 异常激活放大攻击（real_arch_activation_attack.py）

**注意**：本脚本不会自动运行任何攻击，仅作为实验流程的代码骨架与调用示例。
实际执行前，请确保：
- 你已设置 DASHSCOPE_API_KEY 环境变量；
- 你拥有对目标API进行测试的合法授权；
- 你了解相关计费与限流策略；
- 你已阅读并同意云厂商服务条款。

安全研究用途，请勿用于未授权目标。
"""

import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent


def run(script_name, args):
    cmd = [sys.executable, "-u", str(WORKSPACE / script_name)] + args
    print(f"[orchestrator] 调用: {' '.join(cmd)}")
    # 默认注释掉实际执行，避免误运行
    # subprocess.run(cmd, cwd=WORKSPACE, check=False)


def main():
    print("=" * 60)
    print("真实云API架构层DoS实验流程（代码骨架，默认不执行）")
    print("=" * 60)

    run("real_arch_baseline.py", [
        "--model", "qwen3.5-plus",
        "--count", "20",
        "--output", "real_arch_baseline.json"
    ])

    run("real_arch_kv_attack.py", [
        "--model", "qwen3.5-plus",
        "--fill-threads", "5",
        "--squeeze-threads", "3",
        "--duration", "60",
        "--benign-threads", "1",
        "--benign-interval", "1.0",
        "--benign-prompt", "Hi",
        "--benign-max-tokens", "1",
        "--output", "real_arch_kv_attack_with_baseline.json"
    ])

    run("real_arch_state_attack.py", [
        "--model-a", "qwen3.5-plus",
        "--model-b", "qwen3.5-flash",
        "--duration", "60",
        "--benign-threads", "1",
        "--benign-interval", "1.0",
        "--benign-prompt", "Hi",
        "--benign-max-tokens", "1",
        "--output", "real_arch_state_attack_with_baseline.json"
    ])

    run("real_arch_activation_attack.py", [
        "--model", "qwen3.5-plus",
        "--concurrency", "3",
        "--benign-threads", "1",
        "--benign-interval", "1.0",
        "--benign-prompt", "Hi",
        "--benign-max-tokens", "1",
        "--output", "real_arch_activation_attack_with_baseline.json"
    ])

    print("\n[orchestrator] 流程示例输出完成。如需实际运行，请取消 subprocess.run 的注释并逐一手动执行。")


if __name__ == "__main__":
    main()
