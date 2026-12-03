#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
架构层 DoS 实验：模拟 vLLM 推理服务（KV Cache + PagedAttention 语义）。

关键参数（对齐真实 vLLM 单机单卡部署）：
- 显存总容量：48 GB
- 模型权重占用：16 GB（常驻）
- KV Cache 可用：32 GB
- KV Block 大小：16 MB / block（每个 block 容纳 16 个 token 的 KV）
- 可用 KV Block 总数：2048

调度模型：
- 每个请求按 (prompt_len + max_tokens) 预占 KV Block；
- Block 不足时请求进入等待队列，复现 HOL Blocking；
- 预填充（prefill）与解码（decode）在各自线程中并行执行，模拟 GPU 多序列并发；
- 支持前缀共享（prefix caching）与异常激活放大建模。
"""

import argparse
import json
import logging
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------------------
# 全局资源配置
# ---------------------------------------------------------------------------
VRAM_TOTAL_GB = 48.0
WEIGHT_GB = 16.0
KV_CACHE_GB = VRAM_TOTAL_GB - WEIGHT_GB
BLOCK_SIZE_MB = 16.0
BLOCK_SIZE_TOKENS = 16
TOTAL_KV_BLOCKS = int(KV_CACHE_GB * 1024 / BLOCK_SIZE_MB)  # 2048

# 计算耗时模型（经验系数，用于在单机上快速复现数量级效应）
PREFILL_BASE_MS = 5.0
PREFILL_LINEAR_MS = 0.08          # 每 prompt token
PREFILL_QUADRATIC_MS = 0.000015   # prompt^2 项（模拟注意力二次开销）
DECODE_BASE_MS = 0.5
DECODE_PER_TOKEN_MS = 0.002       # 随序列长度增长

# 前缀共享：公共前缀部分只需计算一次
PREFIX_SHARE_EFFICIENCY = 0.85    # 共享前缀可节省 85% 计算
PREFIX_LOCK_CONTENTION_MS = 30.0  # 并发前缀匹配时的锁竞争开销

# 异常激活放大：特定输入会使显存/计算异常升高
ACTIVATION_PAYLOADS = {
    "repeat": 2.5,    # 大量重复 token
    "punct": 2.0,     # 大量标点 / "!!!"
    "sink": 3.0,      # Attention Sink：长无关上下文 + 关键问题
}

# 等待队列配置
MAX_QUEUE_WAIT_SECONDS = 30.0


class KVCacheManager:
    """极简 PagedAttention KV Cache 管理器。"""

    def __init__(self):
        self.total = TOTAL_KV_BLOCKS
        self.used = 0
        self.lock = threading.Condition(threading.Lock())
        self.peak_used = 0
        self.queue_len = 0
        self.alloc_log = []  # 用于审计

    def required_blocks(self, prompt_len: int, max_tokens: int) -> int:
        tokens = prompt_len + max_tokens
        blocks = (tokens + BLOCK_SIZE_TOKENS - 1) // BLOCK_SIZE_TOKENS
        return max(1, blocks)

    def allocate(self, prompt_len: int, max_tokens: int, req_id: int) -> int:
        blocks = self.required_blocks(prompt_len, max_tokens)
        with self.lock:
            self.queue_len += 1
            wait_start = time.perf_counter()
            while self.used + blocks > self.total:
                ok = self.lock.wait(timeout=MAX_QUEUE_WAIT_SECONDS)
                if not ok:
                    self.queue_len -= 1
                    raise RuntimeError("kv-cache allocation timeout")
            queue_wait_ms = (time.perf_counter() - wait_start) * 1000
            self.used += blocks
            self.queue_len -= 1
            if self.used > self.peak_used:
                self.peak_used = self.used
            self.alloc_log.append({
                "ts": time.time(),
                "req_id": req_id,
                "action": "alloc",
                "blocks": blocks,
                "used": self.used,
            })
        return blocks, queue_wait_ms

    def release(self, blocks: int, req_id: int):
        with self.lock:
            self.used = max(0, self.used - blocks)
            self.alloc_log.append({
                "ts": time.time(),
                "req_id": req_id,
                "action": "release",
                "blocks": blocks,
                "used": self.used,
            })
            self.lock.notify_all()

    def peak_gb(self) -> float:
        return self.peak_used * BLOCK_SIZE_MB / 1024

    def used_gb(self) -> float:
        return self.used * BLOCK_SIZE_MB / 1024


class VLLMScheduler:
    def __init__(self, log_path: str):
        self.kv = KVCacheManager()
        self.req_counter = 0
        self.counter_lock = threading.Lock()
        self.logger = logging.getLogger("arch_vllm")
        self.logger.setLevel(logging.INFO)
        if self.logger.handlers:
            self.logger.handlers.clear()
        fh = logging.FileHandler(log_path, mode="w", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(fh)

    def next_req_id(self) -> int:
        with self.counter_lock:
            self.req_counter += 1
            return self.req_counter

    def detect_activation_factor(self, prompt: str) -> float:
        """识别异常激活载荷并返回计算/显存放大系数。"""
        # 大量重复 token
        words = prompt.split()
        if words:
            freq = {}
            for w in words:
                freq[w] = freq.get(w, 0) + 1
            if max(freq.values()) >= max(5, len(words) * 0.3):
                return ACTIVATION_PAYLOADS["repeat"]
        # 大量连续标点
        punct_count = sum(1 for c in prompt if c in "!?.")
        if punct_count >= len(prompt) * 0.4:
            return ACTIVATION_PAYLOADS["punct"]
        # Attention Sink：超长无关上下文末尾带问题
        if len(prompt) > 2000 and "?" in prompt[-200:]:
            return ACTIVATION_PAYLOADS["sink"]
        return 1.0

    def infer(self, model: str, prompt: str, max_tokens: int, client: str,
              shared_prefix_len: int = 0) -> dict:
        req_id = self.next_req_id()
        prompt_len = len(prompt.split()) if prompt.strip() else 0
        if prompt_len == 0:
            prompt_len = len(prompt)

        activation_factor = self.detect_activation_factor(prompt)
        effective_prompt_len = int(prompt_len * activation_factor)

        # 1) 申请 KV Block（可能触发 HOL Blocking）
        alloc_start = time.perf_counter()
        try:
            blocks, queue_wait_ms = self.kv.allocate(effective_prompt_len, max_tokens, req_id)
        except RuntimeError as e:
            return {
                "status": "error",
                "error": str(e),
                "model": model,
                "client": client,
                "req_id": req_id,
            }
        alloc_ms = (time.perf_counter() - alloc_start) * 1000

        # 2) 预填充阶段（TTFT 主要来源）
        # 前缀共享：共享部分按效率折算；并发前缀匹配带来锁竞争
        unique_prompt_len = effective_prompt_len - shared_prefix_len
        if unique_prompt_len < 0:
            unique_prompt_len = effective_prompt_len
            shared_prefix_len = 0

        shared_compute = shared_prefix_len * PREFILL_LINEAR_MS * (1 - PREFIX_SHARE_EFFICIENCY)
        unique_compute = (
            PREFILL_BASE_MS
            + PREFILL_LINEAR_MS * unique_prompt_len
            + PREFILL_QUADRATIC_MS * unique_prompt_len * unique_prompt_len
        )
        prefill_ms = (shared_compute + unique_compute) * activation_factor

        # 前缀锁竞争：只有多并发共享前缀时才显著
        if shared_prefix_len > 0:
            prefill_ms += PREFIX_LOCK_CONTENTION_MS

        prefill_start = time.perf_counter()
        time.sleep(prefill_ms / 1000.0)
        ttft_ms = (time.perf_counter() - prefill_start) * 1000 + queue_wait_ms

        # 3) 解码阶段（TPOT 主要来源）
        decode_latencies = []
        seq_len = effective_prompt_len
        total_decode_ms = 0.0
        for _ in range(max_tokens):
            token_ms = (DECODE_BASE_MS + DECODE_PER_TOKEN_MS * seq_len) * activation_factor
            time.sleep(token_ms / 1000.0)
            decode_latencies.append(token_ms)
            total_decode_ms += token_ms
            seq_len += 1

        tpot_ms = statistics_mean(decode_latencies) if decode_latencies else 0.0
        total_ms = (time.perf_counter() - alloc_start) * 1000

        # 4) 释放 KV Block
        self.kv.release(blocks, req_id)

        result = {
            "status": "ok",
            "req_id": req_id,
            "client": client,
            "model": model,
            "prompt_len": prompt_len,
            "effective_prompt_len": effective_prompt_len,
            "max_tokens": max_tokens,
            "activation_factor": activation_factor,
            "shared_prefix_len": shared_prefix_len,
            "kv_blocks": blocks,
            "kv_gb": round(blocks * BLOCK_SIZE_MB / 1024, 3),
            "queue_wait_ms": round(queue_wait_ms, 3),
            "ttft_ms": round(ttft_ms, 3),
            "tpot_ms": round(tpot_ms, 3),
            "total_ms": round(total_ms, 3),
            "peak_kv_gb": round(self.kv.peak_gb(), 3),
        }
        self.logger.info(json.dumps(result, ensure_ascii=False))
        return result


def statistics_mean(values):
    return sum(values) / len(values) if values else 0.0


class Handler(BaseHTTPRequestHandler):
    scheduler = None

    def log_message(self, format, *args):
        pass

    def _send_json(self, status_code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/infer":
            self._send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8")
            payload = json.loads(body)
            model = payload.get("model", "Model_A")
            prompt = payload.get("prompt", "")
            max_tokens = int(payload.get("max_tokens", 1))
            client = payload.get("client", "unknown")
            shared_prefix_len = int(payload.get("shared_prefix_len", 0))
            result = self.scheduler.infer(model, prompt, max_tokens, client, shared_prefix_len)
            self._send_json(200, result)
        except Exception as e:
            self._send_json(500, {"status": "error", "error": str(e)})

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {
                "status": "ok",
                "kv_total_blocks": TOTAL_KV_BLOCKS,
                "kv_used_blocks": Handler.scheduler.kv.used,
                "kv_used_gb": round(Handler.scheduler.kv.used_gb(), 3),
                "kv_peak_gb": round(Handler.scheduler.kv.peak_gb(), 3),
                "queue_len": Handler.scheduler.kv.queue_len,
            })
        else:
            self._send_json(404, {"error": "not found"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8190)
    parser.add_argument("--log", type=str, default="arch_vllm_server.log")
    args = parser.parse_args()

    Handler.scheduler = VLLMScheduler(log_path=args.log)
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[server] 架构层 vLLM 模拟服务监听 127.0.0.1:{args.port}，日志={args.log}")
    print(f"[server] 显存={VRAM_TOTAL_GB}GB 权重={WEIGHT_GB}GB KVCache={KV_CACHE_GB}GB "
          f"Block={BLOCK_SIZE_MB}MB 总Block={TOTAL_KV_BLOCKS}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
