#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
下一代 LLM 服务 DoS 攻击模拟框架。

统一模拟器 LLMServiceSimulator 包含：
- Scheduler：请求队列、优先级抢占、KV Cache 块管理
- WorkflowEngine：DAG 工作流执行、循环依赖检测、重试
- SemanticCache：基于词袋向量的语义缓存，支持污染
- MultimodalEncoder：图像/文本共享显存模拟

本模块仅依赖 Python 标准库，便于独立运行与复现。
"""

import json
import math
import random
import threading
import time
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _simple_vector(text: str, dim: int = 128) -> List[float]:
    """基于词袋哈希生成简单句向量，用于语义缓存相似度计算。"""
    words = text.lower().split()
    vec = [0.0] * dim
    for w in words:
        h = hash(w) % dim
        vec[h] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _token_count(text: str) -> int:
    return len(text.split()) if text.strip() else 0


# ---------------------------------------------------------------------------
# Scheduler：请求调度与 KV Cache 管理
# ---------------------------------------------------------------------------

class Scheduler:
    """模拟带优先级抢占的 LLM 推理调度器。"""

    def __init__(self,
                 kv_total_blocks: int = 2048,
                 block_size_tokens: int = 16,
                 prefill_base_ms: float = 5.0,
                 prefill_linear_ms: float = 0.08,
                 decode_base_ms: float = 0.5,
                 decode_per_token_ms: float = 0.002):
        self.kv_total_blocks = kv_total_blocks
        self.block_size_tokens = block_size_tokens
        self.prefill_base_ms = prefill_base_ms
        self.prefill_linear_ms = prefill_linear_ms
        self.decode_base_ms = decode_base_ms
        self.decode_per_token_ms = decode_per_token_ms

        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.used_blocks = 0
        self.running: Dict[int, Dict[str, Any]] = {}  # req_id -> request info
        self.suspended: List[Dict[str, Any]] = []  # 被抢占挂起的请求
        self.preemption_count = 0
        self.total_suspension_ms = 0.0
        self.max_queue_len = 0
        self.req_counter = 0

    def _required_blocks(self, prompt_len: int, max_tokens: int) -> int:
        tokens = prompt_len + max_tokens
        blocks = (tokens + self.block_size_tokens - 1) // self.block_size_tokens
        return max(1, blocks)

    def _priority_value(self, priority: str) -> int:
        return {"high": 3, "normal": 2, "low": 1}.get(priority, 2)

    def infer(self,
              prompt: str,
              max_tokens: int,
              client: str,
              priority: str = "normal",
              preemption_enabled: bool = True,
              timeout: float = 30.0) -> Dict[str, Any]:
        """模拟一次文本推理请求，支持优先级抢占。"""
        # 模拟特定脆弱输入直接失败（用于依赖图攻击中的 retry storm）
        if prompt.strip().startswith("FRAGILE:") or "!!! " * 50 in prompt:
            return {
                "status": "error",
                "error": "fragile_node_failure",
                "client": client,
                "priority": priority,
            }

        prompt_len = _token_count(prompt)
        blocks = self._required_blocks(prompt_len, max_tokens)
        priority_val = self._priority_value(priority)

        with self.lock:
            self.req_counter += 1
            req_id = self.req_counter
            self.max_queue_len = max(self.max_queue_len,
                                     len(self.running) + len(self.suspended))

        arrival_ts = time.perf_counter()

        # 尝试分配 KV Block，必要时抢占低优先级请求
        with self.lock:
            allocated = False
            while not allocated:
                if self.used_blocks + blocks <= self.kv_total_blocks:
                    self.used_blocks += blocks
                    allocated = True
                    break

                if not preemption_enabled:
                    break

                # 寻找可抢占的最低优先级运行中请求
                victim = None
                for rid, info in self.running.items():
                    if info["priority_val"] < priority_val:
                        if victim is None or info["priority_val"] < victim["priority_val"]:
                            victim = info
                            victim["rid"] = rid

                if victim is None:
                    break

                # 抢占：释放 victim 的 KV，标记为挂起
                self.used_blocks -= victim["blocks"]
                del self.running[victim["rid"]]
                victim["suspended_at"] = time.perf_counter()
                self.suspended.append(victim)
                self.preemption_count += 1

            if not allocated:
                # 等待其他请求释放（带超时）
                wait_ok = self.condition.wait(timeout=timeout)
                if not wait_ok or self.used_blocks + blocks > self.kv_total_blocks:
                    return {
                        "status": "error",
                        "error": "kv_cache_allocation_timeout",
                        "req_id": req_id,
                        "client": client,
                        "priority": priority,
                    }
                self.used_blocks += blocks

            self.running[req_id] = {
                "req_id": req_id,
                "blocks": blocks,
                "priority_val": priority_val,
                "priority": priority,
                "client": client,
                "suspended_at": None,
            }

        # 记录从进入到开始推理的调度等待时间
        sched_wait_ms = (time.perf_counter() - arrival_ts) * 1000.0

        # 模拟预填充（TTFT）
        prefill_ms = self.prefill_base_ms + self.prefill_linear_ms * prompt_len
        time.sleep(prefill_ms / 1000.0)
        ttft_ms = (time.perf_counter() - arrival_ts) * 1000.0

        # 模拟解码
        total_decode_ms = 0.0
        seq_len = prompt_len
        for _ in range(max_tokens):
            token_ms = self.decode_base_ms + self.decode_per_token_ms * seq_len
            time.sleep(token_ms / 1000.0)
            total_decode_ms += token_ms
            seq_len += 1

        total_ms = (time.perf_counter() - arrival_ts) * 1000.0

        # 释放 KV Block
        with self.lock:
            self.used_blocks -= blocks
            self.running.pop(req_id, None)
            self.condition.notify_all()

        return {
            "status": "ok",
            "req_id": req_id,
            "client": client,
            "priority": priority,
            "prompt_len": prompt_len,
            "max_tokens": max_tokens,
            "kv_blocks": blocks,
            "sched_wait_ms": round(sched_wait_ms, 3),
            "ttft_ms": round(ttft_ms, 3),
            "total_ms": round(total_ms, 3),
        }

    def resume_suspended(self) -> List[Dict[str, Any]]:
        """恢复所有挂起的请求并返回结果。"""
        results = []
        with self.lock:
            for req in self.suspended:
                if req.get("suspended_at"):
                    suspension_ms = (time.perf_counter() - req["suspended_at"]) * 1000.0
                    self.total_suspension_ms += suspension_ms
                # 简化：直接标记为完成（实际应重新调度）
                results.append({
                    "req_id": req["req_id"],
                    "client": req["client"],
                    "status": "resumed_after_preemption",
                    "priority": req["priority"],
                })
            self.suspended.clear()
        return results

    def metrics(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "preemption_count": self.preemption_count,
                "total_suspension_ms": round(self.total_suspension_ms, 3),
                "max_queue_len": self.max_queue_len,
                "used_blocks": self.used_blocks,
                "running_count": len(self.running),
                "suspended_count": len(self.suspended),
            }


# ---------------------------------------------------------------------------
# WorkflowEngine：DAG 工作流执行
# ---------------------------------------------------------------------------

class WorkflowEngine:
    """模拟支持依赖关系的多步骤 LLM Agent 工作流。"""

    def __init__(self, simulator, max_workers: int = 8, retry_limit: int = 3):
        self.simulator = simulator
        self.max_workers = max_workers
        self.retry_limit = retry_limit
        self.deadlock_count = 0
        self.retry_count = 0
        self.rejected_count = 0
        self.lock = threading.Lock()

    def _detect_cycle(self, nodes: Dict[str, Dict[str, Any]]) -> bool:
        """DFS 检测 DAG 中是否存在环。"""
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {name: WHITE for name in nodes}

        def dfs(name):
            color[name] = GRAY
            for dep in nodes[name].get("depends_on", []):
                if dep not in color:
                    continue
                if color[dep] == GRAY:
                    return True
                if color[dep] == WHITE and dfs(dep):
                    return True
            color[name] = BLACK
            return False

        for name in nodes:
            if color[name] == WHITE and dfs(name):
                return True
        return False

    def run(self, workflow_id: str, nodes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """执行一个工作流，返回结果与指标。"""
        start = time.perf_counter()

        if self._detect_cycle(nodes):
            with self.lock:
                self.deadlock_count += 1
            return {
                "workflow_id": workflow_id,
                "status": "error",
                "error": "cycle_detected",
                "duration_ms": 0.0,
            }

        completed: Dict[str, Any] = {}
        executor = ThreadPoolExecutor(max_workers=self.max_workers)
        futures = {}
        remaining = set(nodes.keys())

        def submit_ready():
            for name in list(remaining):
                deps = set(nodes[name].get("depends_on", []))
                if deps <= set(completed.keys()):
                    remaining.remove(name)
                    futures[name] = executor.submit(self._run_node, name, nodes[name], completed)

        submit_ready()
        while futures:
            done_names = [n for n, f in futures.items() if f.done()]
            for name in done_names:
                try:
                    result = futures[name].result()
                    completed[name] = result
                except Exception as e:
                    completed[name] = {"status": "error", "error": str(e)}
                del futures[name]
                submit_ready()
            time.sleep(0.001)

        executor.shutdown(wait=True)
        duration_ms = (time.perf_counter() - start) * 1000.0

        return {
            "workflow_id": workflow_id,
            "status": "ok",
            "completed": completed,
            "duration_ms": round(duration_ms, 3),
        }

    def _run_node(self, name: str, node: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
        """执行单个工作流节点（模型调用或工具调用）。"""
        node_type = node.get("type", "model")
        retries = 0
        while retries <= self.retry_limit:
            if node_type == "model":
                prompt = node.get("prompt", "")
                max_tokens = node.get("max_tokens", 10)
                priority = node.get("priority", "normal")
                result = self.simulator.scheduler.infer(prompt, max_tokens, f"wf_{name}", priority)
            else:
                # 工具节点：模拟固定延迟
                tool_delay = node.get("delay_ms", 10.0) / 1000.0
                time.sleep(tool_delay)
                result = {"status": "ok", "tool": name, "delay_ms": tool_delay * 1000}

            if result.get("status") == "ok":
                return {"node": name, "type": node_type, "result": result}

            with self.lock:
                self.retry_count += 1
            retries += 1
            time.sleep(0.01 * retries)

        return {"node": name, "type": node_type, "status": "error", "error": "retry_exhausted"}

    def metrics(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "deadlock_count": self.deadlock_count,
                "retry_count": self.retry_count,
                "rejected_count": self.rejected_count,
                "max_workers": self.max_workers,
                "retry_limit": self.retry_limit,
            }


# ---------------------------------------------------------------------------
# SemanticCache：语义缓存与投毒
# ---------------------------------------------------------------------------

class SemanticCache:
    """基于词袋向量相似度的简易语义缓存。"""

    def __init__(self, similarity_threshold: float = 0.85, dim: int = 128):
        self.threshold = similarity_threshold
        self.dim = dim
        self.cache: List[Dict[str, Any]] = []
        self.hit_count = 0
        self.miss_count = 0
        self.poison_hit_count = 0
        self.lock = threading.Lock()

    def _vector(self, text: str) -> List[float]:
        return _simple_vector(text, self.dim)

    def get(self, query: str) -> Optional[Dict[str, Any]]:
        qvec = self._vector(query)
        best = None
        best_score = self.threshold
        with self.lock:
            for entry in self.cache:
                score = _cosine_similarity(qvec, entry["vector"])
                if score > best_score:
                    best_score = score
                    best = entry
            if best:
                self.hit_count += 1
                if best.get("poisoned"):
                    self.poison_hit_count += 1
                return {
                    "status": "cache_hit",
                    "response": best["response"],
                    "poisoned": best.get("poisoned", False),
                    "similarity": round(best_score, 3),
                }
            self.miss_count += 1
        return None

    def put(self, query: str, response: Any, poisoned: bool = False):
        with self.lock:
            self.cache.append({
                "query": query,
                "vector": self._vector(query),
                "response": response,
                "poisoned": poisoned,
            })

    def metrics(self) -> Dict[str, Any]:
        with self.lock:
            total = self.hit_count + self.miss_count
            return {
                "size": len(self.cache),
                "hit_count": self.hit_count,
                "miss_count": self.miss_count,
                "poison_hit_count": self.poison_hit_count,
                "hit_rate": round(self.hit_count / total, 3) if total else 0.0,
                "poison_rate": round(self.poison_hit_count / total, 3) if total else 0.0,
            }


# ---------------------------------------------------------------------------
# MultimodalEncoder：图像/文本共享显存模拟
# ---------------------------------------------------------------------------

class MultimodalEncoder:
    """模拟视觉编码器与文本模型共享显存。"""

    def __init__(self, vram_total_gb: float = 16.0,
                 text_encoding_gb: float = 0.5,
                 image_feature_dim: int = 768,
                 bytes_per_feature: float = 4.0):
        self.vram_total_gb = vram_total_gb
        self.text_encoding_gb = text_encoding_gb
        self.image_feature_dim = image_feature_dim
        self.bytes_per_feature = bytes_per_feature
        self.used_gb = 0.0
        self.peak_used_gb = 0.0
        self.oom_count = 0
        self.lock = threading.Lock()

    def _image_vram_gb(self, pixels: int) -> float:
        """图像编码所需显存：pixels * feature_dim * bytes / GB。"""
        bytes_total = pixels * self.image_feature_dim * self.bytes_per_feature
        return bytes_total / (1024 ** 3)

    def encode_image(self, pixels: int, client: str) -> Dict[str, Any]:
        needed = self._image_vram_gb(pixels)
        with self.lock:
            if self.used_gb + needed > self.vram_total_gb:
                self.oom_count += 1
                return {
                    "status": "error",
                    "error": "out_of_memory",
                    "needed_gb": round(needed, 3),
                    "available_gb": round(self.vram_total_gb - self.used_gb, 3),
                    "client": client,
                }
            self.used_gb += needed
            self.peak_used_gb = max(self.peak_used_gb, self.used_gb)
            peak = self.used_gb

        # 模拟图像编码延迟：与像素数成正比
        encode_ms = 5.0 + 0.0001 * pixels
        time.sleep(encode_ms / 1000.0)

        return {
            "status": "ok",
            "client": client,
            "pixels": pixels,
            "vram_gb": round(needed, 3),
            "peak_vram_gb": round(peak, 3),
            "encode_ms": round(encode_ms, 3),
        }

    def release_image(self, vram_gb: float):
        with self.lock:
            self.used_gb = max(0.0, self.used_gb - vram_gb)

    def encode_text(self, client: str) -> Dict[str, Any]:
        start = time.perf_counter()
        with self.lock:
            if self.used_gb + self.text_encoding_gb > self.vram_total_gb:
                self.oom_count += 1
                return {
                    "status": "error",
                    "error": "out_of_memory",
                    "client": client,
                }
            self.used_gb += self.text_encoding_gb
            self.peak_used_gb = max(self.peak_used_gb, self.used_gb)
            peak = self.used_gb

        time.sleep(0.01)  # 文本编码很快
        encode_ms = (time.perf_counter() - start) * 1000.0

        return {
            "status": "ok",
            "client": client,
            "vram_gb": self.text_encoding_gb,
            "peak_vram_gb": round(peak, 3),
            "encode_ms": round(encode_ms, 3),
        }

    def release_text(self):
        with self.lock:
            self.used_gb = max(0.0, self.used_gb - self.text_encoding_gb)

    def metrics(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "vram_total_gb": self.vram_total_gb,
                "used_gb": round(self.used_gb, 3),
                "peak_used_gb": round(self.peak_used_gb, 3),
                "oom_count": self.oom_count,
            }


# ---------------------------------------------------------------------------
# LLMServiceSimulator：统一入口
# ---------------------------------------------------------------------------

class LLMServiceSimulator:
    """下一代 LLM 服务模拟器入口。"""

    def __init__(self,
                 kv_total_blocks: int = 2048,
                 vram_total_gb: float = 16.0,
                 workflow_workers: int = 8,
                 cache_threshold: float = 0.85):
        self.scheduler = Scheduler(kv_total_blocks=kv_total_blocks)
        self.workflow = WorkflowEngine(self, max_workers=workflow_workers)
        self.cache = SemanticCache(similarity_threshold=cache_threshold)
        self.multimodal = MultimodalEncoder(vram_total_gb=vram_total_gb)

    def infer_text(self,
                   prompt: str,
                   max_tokens: int,
                   client: str,
                   priority: str = "normal",
                   use_cache: bool = False) -> Dict[str, Any]:
        """文本推理入口，可选语义缓存。"""
        if use_cache:
            cached = self.cache.get(prompt)
            if cached:
                return {
                    "status": cached["status"],
                    "client": client,
                    "cached": True,
                    "poisoned": cached["poisoned"],
                    "response": cached["response"],
                    "similarity": cached["similarity"],
                }

        result = self.scheduler.infer(prompt, max_tokens, client, priority)
        if use_cache and result.get("status") == "ok":
            self.cache.put(prompt, {"content": prompt[-50:]}, poisoned=False)
        return result

    def infer_image(self, pixels: int, client: str) -> Dict[str, Any]:
        return self.multimodal.encode_image(pixels, client)

    def run_workflow(self, workflow_id: str, nodes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        return self.workflow.run(workflow_id, nodes)

    def poison_cache(self, query: str, response: Any):
        """攻击接口：向语义缓存中投毒。"""
        self.cache.put(query, response, poisoned=True)

    def metrics(self) -> Dict[str, Any]:
        return {
            "scheduler": self.scheduler.metrics(),
            "workflow": self.workflow.metrics(),
            "cache": self.cache.metrics(),
            "multimodal": self.multimodal.metrics(),
        }

    def reset(self):
        """重置所有子系统状态。"""
        self.scheduler = Scheduler(kv_total_blocks=self.scheduler.kv_total_blocks)
        self.workflow = WorkflowEngine(self, max_workers=self.workflow.max_workers)
        self.cache = SemanticCache(similarity_threshold=self.cache.threshold)
        self.multimodal = MultimodalEncoder(vram_total_gb=self.multimodal.vram_total_gb)
