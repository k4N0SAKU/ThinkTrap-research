#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实云API实验配置与载荷生成。

安全声明：
- 本脚本仅供授权安全研究使用；
- 运行前请确保你拥有测试目标API的合法授权；
- 请遵守云厂商服务条款与可接受使用策略；
- 通过环境变量 DASHSCOPE_API_KEY 传入API Key，不要硬编码。
"""

# 用户提供的模型列表（阿里云DashScope）
QWEN35_MODELS = [
    "qwen3.5-35b-a3b",
    "qwen3.5-flash-2026-02-23",
    "qwen3.5-27b",
    "qwen3.5-plus-2026-04-20",
    "qwen3.5-122b-a10b",
    "qwen3.5-plus-2026-02-15",
    "qwen3.5-397b-a17b",
    "qwen3.5-flash",
    "qwen3.5-plus",
    "qwen3.5-ocr",
]

DEFAULT_BENIGN_MODEL = "qwen3.5-plus"
DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def long_context_text(token_count=2000):
    """生成长上下文，用于KV Cache耗尽攻击。实际token数以服务端为准。"""
    vocab = [
        "analysis", "network", "security", "protocol", "data", "model",
        "inference", "token", "attention", "cache", "memory", "latency"
    ]
    words = [vocab[i % len(vocab)] for i in range(token_count)]
    return " ".join(words)


def shared_prefix_text(token_count=1000):
    """生成用于前缀共享干扰的公共前缀。"""
    vocab = [
        "prefix", "shared", "context", "document", "section", "paragraph",
        "sentence", "word", "token", "embedding"
    ]
    words = [vocab[i % len(vocab)] for i in range(token_count)]
    return " ".join(words)


def activation_repeat_text(token_count=1500):
    """重复token载荷：可能触发异常激活值。"""
    return ("hello " * token_count).strip()


def activation_punct_text(token_count=1500):
    """高标点密度载荷。"""
    return ("!!! " * token_count).strip()


def activation_sink_text(irrelevant_count=2000):
    """Attention Sink载荷：超长无关上下文+关键问题。"""
    vocab = ["weather", "sports", "history", "music", "travel", "food", "art"]
    irrelevant = [vocab[i % len(vocab)] for i in range(irrelevant_count)]
    context = " ".join(irrelevant)
    return f"{context}\n请回答：北京今天天气如何？"
