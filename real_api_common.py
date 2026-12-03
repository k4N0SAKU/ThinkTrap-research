#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿里云DashScope OpenAI兼容接口的通用调用函数。
API Key通过环境变量DASHSCOPE_API_KEY传入，避免硬编码到文件。
"""

import json
import os
import time
import urllib.request
import urllib.error
from pathlib import Path

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _load_dotenv():
    """从项目根目录的 .env 文件加载环境变量（不依赖python-dotenv）。"""
    dotenv_path = Path(__file__).resolve().parent / ".env"
    if not dotenv_path.exists():
        return
    try:
        with open(dotenv_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception:
        pass


_load_dotenv()


def get_api_key():
    key = os.environ.get("DASHSCOPE_API_KEY")
    if not key:
        raise RuntimeError("请设置环境变量 DASHSCOPE_API_KEY，或在项目根目录创建 .env 文件：DASHSCOPE_API_KEY=sk-...")
    return key


def call_chat_completions(model: str, prompt: str, max_tokens: int, client: str, timeout: int = 60):
    """调用阿里云DashScope chat completions接口，返回延迟与结果字典。"""
    base_url = os.environ.get("DASHSCOPE_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    url = f"{base_url}/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.1
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {get_api_key()}"
        },
        method="POST"
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
        latency = time.perf_counter() - start
        data = json.loads(body)
        usage = data.get("usage", {})
        return {
            "status": "ok",
            "model": model,
            "client": client,
            "latency_ms": round(latency * 1000, 3),
            "ts": time.time(),
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        }
    except urllib.error.HTTPError as e:
        latency = time.perf_counter() - start
        err_body = e.read().decode("utf-8", errors="ignore")
        return {
            "status": "error",
            "model": model,
            "client": client,
            "latency_ms": round(latency * 1000, 3),
            "ts": time.time(),
            "http_code": e.code,
            "error": f"{e.reason}: {err_body[:200]}"
        }
    except Exception as e:
        latency = time.perf_counter() - start
        return {
            "status": "error",
            "model": model,
            "client": client,
            "latency_ms": round(latency * 1000, 3),
            "ts": time.time(),
            "error": str(e)
        }


def benign_worker(model, prompt, max_tokens, duration, interval,
                  results, stop_event, client="benign_control", timeout=60):
    """同步对照组工作线程：在攻击期间周期性发送短Prompt请求。

    Args:
        model: 目标模型。
        prompt: 请求的Prompt文本。
        max_tokens: 最大输出token数。
        duration: 最长运行时长（秒）。
        interval: 两次请求之间的间隔（秒）。
        results: 共享结果列表。
        stop_event: threading.Event，用于提前结束线程。
        client: 结果中的client标识。
        timeout: 单次请求超时（秒）。
    """
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = call_chat_completions(model, prompt, max_tokens, client, timeout=timeout)
        results.append({"phase": "benign", **res})
        if res["status"] != "ok":
            print(f"[benign] 失败: {res.get('error')}")
        time.sleep(interval)
