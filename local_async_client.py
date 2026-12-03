#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""针对本地模拟vLLM服务端的异步HTTP客户端。"""

import asyncio
import json
import time

import aiohttp

DEFAULT_HOST = "http://127.0.0.1:8090"


async def infer(session, model, prompt, max_tokens, client, timeout=10):
    url = f"{DEFAULT_HOST}/infer"
    payload = {
        "model": model,
        "prompt": prompt,
        "max_tokens": max_tokens,
        "client": client
    }
    start = time.perf_counter()
    try:
        async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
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
                record["action"] = data.get("action", "unknown")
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
