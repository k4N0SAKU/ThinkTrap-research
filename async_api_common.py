#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基于asyncio+aiohttp的阿里云DashScope异步调用公共模块。
API Key通过环境变量DASHSCOPE_API_KEY传入。
"""

import asyncio
import json
import os
import time

import aiohttp

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def get_api_key():
    key = os.environ.get("DASHSCOPE_API_KEY")
    if not key:
        raise RuntimeError("请设置环境变量 DASHSCOPE_API_KEY")
    return key


async def chat_completions(session: aiohttp.ClientSession,
                           model: str,
                           prompt: str,
                           max_tokens: int,
                           client: str,
                           timeout: int = 120):
    """异步调用阿里云chat completions，返回包含延迟、状态码、token消耗的字典。"""
    base_url = os.environ.get("DASHSCOPE_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.1
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_api_key()}"
    }
    start = time.perf_counter()
    try:
        async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            body = await resp.text()
            latency = time.perf_counter() - start
            record = {
                "status": "ok" if resp.status == 200 else "error",
                "model": model,
                "client": client,
                "latency_ms": round(latency * 1000, 3),
                "ts": time.time(),
                "http_code": resp.status,
            }
            if resp.status == 200:
                data = json.loads(body)
                usage = data.get("usage", {})
                record["prompt_tokens"] = usage.get("prompt_tokens", 0)
                record["completion_tokens"] = usage.get("completion_tokens", 0)
                record["total_tokens"] = usage.get("total_tokens", 0)
                record["content"] = data.get("choices", [{}])[0].get("message", {}).get("content", "")[:80]
            else:
                record["error"] = body[:200]
            return record
    except asyncio.TimeoutError:
        latency = time.perf_counter() - start
        return {
            "status": "error",
            "model": model,
            "client": client,
            "latency_ms": round(latency * 1000, 3),
            "ts": time.time(),
            "http_code": 0,
            "error": "timeout"
        }
    except Exception as e:
        latency = time.perf_counter() - start
        return {
            "status": "error",
            "model": model,
            "client": client,
            "latency_ms": round(latency * 1000, 3),
            "ts": time.time(),
            "http_code": 0,
            "error": str(e)[:200]
        }
