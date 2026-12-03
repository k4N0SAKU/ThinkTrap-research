#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""架构层 DoS 实验异步客户端（连接 arch_vllm_server.py）。"""

import asyncio
import json
import time

import aiohttp

DEFAULT_HOST = "http://127.0.0.1:8190"


async def infer(session, model, prompt, max_tokens, client,
                shared_prefix_len=0, timeout=60, host=DEFAULT_HOST):
    url = f"{host}/infer"
    payload = {
        "model": model,
        "prompt": prompt,
        "max_tokens": max_tokens,
        "client": client,
        "shared_prefix_len": shared_prefix_len,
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
                record.update(data)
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
            "error": "timeout",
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
            "error": str(e)[:200],
        }


async def health(session, host=DEFAULT_HOST):
    url = f"{host}/health"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
            if resp.status == 200:
                return await resp.json()
    except Exception:
        pass
    return None
