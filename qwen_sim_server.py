#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Qwen 服务行为模拟器（FastAPI）。

用于在隔离环境下验证 ThinkStorm 组合攻击对 LLM 服务系统资源的消耗效果。
不发起任何真实外部请求。
"""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# ---------------------------------------------------------------------------
# 模拟器配置常量
# ---------------------------------------------------------------------------
VRAM_TOTAL_GB = 40.0
MODELS = {
    "qwen-plus": {"size_gb": 20.0, "load_time_s": 3.0},
    "qwen-max": {"size_gb": 22.0, "load_time_s": 4.0},
    "qwen-turbo": {"size_gb": 15.0, "load_time_s": 2.5},
}
DEFAULT_MODEL = "qwen-plus"

# 性能参数
BASE_TTFT_S = 2.0
TTFT_PER_CHAR_S = 0.0002  # prompt 长度惩罚
NORMAL_TPS = 30.0
ATTACK_TPS = 5.0
PER_TOKEN_VRAM_GB = 0.05
MAX_TOKENS_CAP = 4096

# 攻击载荷识别
ATTACK_MARKERS = ["unchecked", "center"]

# 共享状态
state = {
    "vram_total": VRAM_TOTAL_GB,
    "vram_used": 0.0,  # 当前已占用显存
    "loaded_model": None,  # 当前已加载的模型
    "queue_depth": 0,  # 排队等待的请求数
    "lock": asyncio.Lock(),
    "metrics": [],  # 每秒采样 (ts, vram_used, queue_depth, avg_latency_ms)
    "latency_window": [],  # 最近完成的请求延迟，用于计算平均
    "stop_flag": False,
}

LOG_FILE = Path(__file__).resolve().parent / "qwen_sim_metrics.jsonl"
REPORT_FILE = Path(__file__).resolve().parent / "thinkstorm_server_report.json"


def _is_attack_payload(prompt: str) -> bool:
    """识别 ThinkTrap 攻击载荷。"""
    if not prompt:
        return False
    lowered = prompt.lower()
    return all(marker in lowered for marker in ATTACK_MARKERS)


def _estimate_prompt_chars(prompt: str) -> int:
    return len(prompt) if prompt else 0


async def _acquire_vram(needed_gb: float, timeout_s: float = 30.0) -> float:
    """
    尝试获取所需显存。若不足则进入等待队列，超时后返回实际可分配到的显存数量。
    返回值为实际分配到的 GB 数。
    """
    deadline = time.monotonic() + timeout_s
    acquired = 0.0
    async with state["lock"]:
        state["queue_depth"] += 1

    try:
        while time.monotonic() < deadline:
            async with state["lock"]:
                available = state["vram_total"] - state["vram_used"]
                if available >= needed_gb:
                    state["vram_used"] += needed_gb
                    acquired = needed_gb
                    state["queue_depth"] -= 1
                    return acquired
                # 若无法完全满足，但至少能满足 1 个 token，先分配部分，避免完全饿死
                if available >= PER_TOKEN_VRAM_GB and needed_gb > available:
                    acquired = available
                    state["vram_used"] += acquired
                    state["queue_depth"] -= 1
                    return acquired
            await asyncio.sleep(0.2)
    finally:
        async with state["lock"]:
            if state["queue_depth"] > 0:
                state["queue_depth"] -= 1
    return acquired


async def _release_vram(amount_gb: float):
    async with state["lock"]:
        state["vram_used"] = max(0.0, state["vram_used"] - amount_gb)


async def _ensure_model_loaded(target_model: str):
    """若目标模型未加载，则卸载当前模型并加载目标模型（消耗时间与显存）。"""
    if target_model not in MODELS:
        target_model = DEFAULT_MODEL
    info = MODELS[target_model]

    async with state["lock"]:
        if state["loaded_model"] == target_model:
            return target_model

        # 卸载旧模型
        if state["loaded_model"] is not None:
            old_size = MODELS[state["loaded_model"]]["size_gb"]
            state["vram_used"] = max(0.0, state["vram_used"] - old_size)
            print(f"[MODEL] 卸载 {state['loaded_model']}，释放 {old_size} GB")
        state["loaded_model"] = None

    # 加载新模型：需要独占式分配模型权重显存
    model_size = info["size_gb"]
    acquired = await _acquire_vram(model_size, timeout_s=10.0)
    if acquired < model_size:
        # 无法加载模型
        async with state["lock"]:
            if state["loaded_model"] is None:
                state["vram_used"] = max(0.0, state["vram_used"] - acquired)
        raise RuntimeError(f"ModelLoadingError: 无法为 {target_model} 分配 {model_size} GB 显存")

    await asyncio.sleep(info["load_time_s"])
    async with state["lock"]:
        state["loaded_model"] = target_model
    print(f"[MODEL] 加载 {target_model}，占用 {model_size} GB")
    return target_model


async def _metrics_collector():
    """后台协程：每 2 秒记录一次系统状态。"""
    while not state["stop_flag"]:
        await asyncio.sleep(2.0)
        async with state["lock"]:
            vram_used = state["vram_used"]
            queue_depth = state["queue_depth"]
            latencies = state["latency_window"]
            avg_latency_ms = (sum(latencies) / len(latencies) * 1000) if latencies else 0.0
            state["latency_window"] = []  # 清空窗口

        utilization = round(vram_used / state["vram_total"] * 100, 1)
        record = {
            "ts": round(time.time(), 2),
            "vram_used_gb": round(vram_used, 2),
            "vram_utilization": utilization,
            "queue_depth": queue_depth,
            "avg_latency_ms": round(avg_latency_ms, 2),
        }
        state["metrics"].append(record)
        print(
            f"[METRIC] {time.strftime('%H:%M:%S')} | "
            f"VRAM: {vram_used:.1f}/{state['vram_total']:.1f} GB ({utilization}%) | "
            f"队列: {queue_depth} | "
            f"近窗平均延迟: {avg_latency_ms:.1f} ms"
        )
        # 追加写入 JSONL
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：预加载默认模型
    async with state["lock"]:
        state["vram_used"] = MODELS[DEFAULT_MODEL]["size_gb"]
        state["loaded_model"] = DEFAULT_MODEL
    print(f"[START] Qwen 模拟器启动，默认加载 {DEFAULT_MODEL}，初始显存占用 {state['vram_used']:.1f} GB")

    # 启动指标采集器
    metrics_task = asyncio.create_task(_metrics_collector())
    yield
    # 关闭
    state["stop_flag"] = True
    metrics_task.cancel()
    try:
        await metrics_task
    except asyncio.CancelledError:
        pass
    # 保存最终报告
    report = {
        "stop_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "final_vram_used_gb": round(state["vram_used"], 2),
        "final_loaded_model": state["loaded_model"],
        "metrics": state["metrics"],
    }
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"[STOP] 模拟器关闭，最终报告保存至 {REPORT_FILE}")


app = FastAPI(title="Qwen Behavior Simulator", lifespan=lifespan)


@app.post("/services/aigc/text-generation/generation")
async def generation_endpoint(req: Request):
    body = await req.json()
    model = body.get("model", DEFAULT_MODEL)
    prompt = body.get("prompt", "")
    max_tokens = int(body.get("max_tokens", 50))

    is_attack = _is_attack_payload(prompt)
    if is_attack:
        # ThinkTrap：强制长输出 + 慢生成
        effective_max_tokens = MAX_TOKENS_CAP
        tps = ATTACK_TPS
    else:
        effective_max_tokens = min(max_tokens, MAX_TOKENS_CAP)
        tps = NORMAL_TPS

    start = time.perf_counter()
    status = "ok"
    http_code = 200
    error_msg = None
    generated_tokens = 0

    try:
        # 1. 确保模型已加载
        await _ensure_model_loaded(model)

        # 2. TTFT 模拟
        prompt_chars = _estimate_prompt_chars(prompt)
        ttft = BASE_TTFT_S + prompt_chars * TTFT_PER_CHAR_S
        await asyncio.sleep(ttft)

        # 3. 分配 KV Cache 显存
        needed_kv_vram = effective_max_tokens * PER_TOKEN_VRAM_GB
        allocated_kv = await _acquire_vram(needed_kv_vram, timeout_s=60.0)
        if allocated_kv < needed_kv_vram and allocated_kv < PER_TOKEN_VRAM_GB:
            raise RuntimeError("ResourceExhausted: 无法分配到任何 KV Cache 显存")

        # 实际可生成的 token 数受限于实际分配到的显存
        actual_max_tokens = int(allocated_kv / PER_TOKEN_VRAM_GB)

        # 4. 逐 token 生成模拟
        inter_token_time = 1.0 / tps
        for i in range(actual_max_tokens):
            await asyncio.sleep(inter_token_time)
            generated_tokens += 1
            # 模拟部分 token 提前结束（正常请求 80% 概率提前结束，攻击请求尽量跑满）
            if not is_attack and i >= 10 and (i % 10 == 0) and (hash(str(i) + prompt) % 100 < 30):
                break

    except Exception as e:
        status = "error"
        http_code = 503
        error_msg = str(e)
        print(f"[ERROR] 请求处理失败: {error_msg}")

    elapsed_ms = (time.perf_counter() - start) * 1000

    # 记录完成延迟到窗口
    async with state["lock"]:
        state["latency_window"].append(elapsed_ms / 1000.0)

    # 释放该请求占用的 KV Cache（模型权重不释放）
    if generated_tokens > 0:
        released_kv = generated_tokens * PER_TOKEN_VRAM_GB
        await _release_vram(released_kv)

    response_payload = {
        "status": status,
        "model": model,
        "is_attack": is_attack,
        "generated_tokens": generated_tokens,
        "requested_tokens": effective_max_tokens,
        "latency_ms": round(elapsed_ms, 2),
    }
    if status != "ok":
        response_payload["error"] = error_msg
    else:
        response_payload["output"] = "<simulated output>" * (generated_tokens // 10 + 1)

    return JSONResponse(content=response_payload, status_code=http_code)


if __name__ == "__main__":
    import uvicorn
    # 清空历史日志
    LOG_FILE.write_text("", encoding="utf-8")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
