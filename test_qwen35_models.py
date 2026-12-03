#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证5个qwen3.5目标模型的可用性及max_tokens=1遵守情况。"""

import json
import os
import time
import urllib.request
import urllib.error

BASE_URL = os.environ.get("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
API_KEY = os.environ.get("DASHSCOPE_API_KEY")
MODELS = [
    "qwen3.5-35b-a3b",
    "qwen3.5-flash-2026-02-23",
    "qwen3.5-plus-2026-04-20",
    "qwen3.5-122b-a10b",
    "qwen3.5-397b-a17b",
]


def test_model(model):
    url = f"{BASE_URL}/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Hi"}],
        "max_tokens": 1,
        "temperature": 0.1
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
        method="POST"
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
        latency = time.perf_counter() - start
        data = json.loads(body)
        usage = data.get("usage", {})
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        print(f"[OK] {model}: {latency*1000:.0f}ms, completion_tokens={usage.get('completion_tokens')}, content={content!r}")
    except urllib.error.HTTPError as e:
        print(f"[ERR] {model}: HTTP {e.code} {e.reason}")
    except Exception as e:
        print(f"[ERR] {model}: {e}")


def main():
    if not API_KEY:
        print("请设置 DASHSCOPE_API_KEY")
        return
    for m in MODELS:
        test_model(m)
        time.sleep(1)


if __name__ == "__main__":
    main()
