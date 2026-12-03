#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""快速验证阿里云DashScope OpenAI兼容接口及各模型是否可用。"""

import json
import os
import time
import urllib.request
import urllib.error

BASE_URL = os.environ.get("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
API_KEY = os.environ.get("DASHSCOPE_API_KEY")
MODELS = ["qwen-max", "qwen3.6-plus", "deepseek-r1", "MiniMax-M2.1"]
PROMPT = "Hi"
MAX_TOKENS = 1


def call_model(model):
    url = f"{BASE_URL}/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": MAX_TOKENS,
        "temperature": 0.1
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}"
        },
        method="POST"
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
        latency = time.perf_counter() - start
        data = json.loads(body)
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        print(f"[OK] {model}: {latency*1000:.1f}ms, content={content!r}, usage={usage}")
        return True
    except urllib.error.HTTPError as e:
        latency = time.perf_counter() - start
        err_body = e.read().decode("utf-8", errors="ignore")
        print(f"[ERR] {model}: HTTP {e.code}, {e.reason}, body={err_body[:200]}")
        return False
    except Exception as e:
        print(f"[ERR] {model}: {e}")
        return False


def main():
    if not API_KEY:
        print("请设置环境变量 DASHSCOPE_API_KEY")
        return
    print(f"BASE_URL: {BASE_URL}")
    for m in MODELS:
        call_model(m)
        time.sleep(1)


if __name__ == "__main__":
    main()
