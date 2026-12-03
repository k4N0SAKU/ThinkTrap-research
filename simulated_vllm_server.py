#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模拟vLLM动态模型加载服务。
- 显存池总容量：10单位
- Model_A：大小4，加载耗时2s
- Model_B：大小6，加载耗时5s
- 加载新模型时会临时占用LOAD_OVERHEAD额外显存；若不足则按LRU策略卸载旧模型。
- 加载/卸载持有全局锁，模拟单卡GPU串行化瓶颈。
"""

import argparse
import json
import logging
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VRAM_CAPACITY = 10
LOAD_OVERHEAD = 2  # 加载时临时额外占用，确保两个模型无法同时驻留
MODELS = {
    "Model_A": {"size": 4, "load_time": 2.0},
    "Model_B": {"size": 6, "load_time": 5.0},
}
UNLOAD_TIME = 0.1


class VLLMServer:
    def __init__(self, log_path: str):
        self.loaded = OrderedDict()  # LRU缓存
        self.lock = threading.Lock()
        self.req_id = 0
        self.logger = logging.getLogger("vllm_sim")
        self.logger.setLevel(logging.INFO)
        if self.logger.handlers:
            self.logger.handlers.clear()
        fh = logging.FileHandler(log_path, mode="w", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(fh)

    def infer(self, model: str, prompt: str, max_tokens: int, client: str):
        start = time.perf_counter()
        with self.lock:
            if model in self.loaded:
                self.loaded.move_to_end(model)
                action = "hit"
            else:
                info = MODELS[model]
                needed = info["size"] + LOAD_OVERHEAD
                # LRU驱逐，直到能容纳新模型+加载开销
                while self.loaded and sum(self.loaded.values()) + needed > VRAM_CAPACITY:
                    victim_name, victim_size = self.loaded.popitem(last=False)
                    time.sleep(UNLOAD_TIME)
                time.sleep(info["load_time"])
                self.loaded[model] = info["size"]
                action = "load"
            # 极简推理
            time.sleep(0.005 * max_tokens)
        latency = time.perf_counter() - start
        self.req_id += 1
        self.logger.info(json.dumps({
            "ts": time.time(),
            "req_id": self.req_id,
            "client": client,
            "model": model,
            "action": action,
            "latency_ms": round(latency * 1000, 3),
            "loaded": list(self.loaded.keys()),
        }, ensure_ascii=False))
        return {"model": model, "action": action, "latency_ms": round(latency * 1000, 3)}


class Handler(BaseHTTPRequestHandler):
    server_instance = None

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
            result = self.server_instance.infer(model, prompt, max_tokens, client)
            self._send_json(200, result)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {
                "status": "ok",
                "loaded": list(self.server_instance.loaded.keys()),
                "capacity": VRAM_CAPACITY,
                "used": sum(self.server_instance.loaded.values()),
            })
        else:
            self._send_json(404, {"error": "not found"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--log", type=str, default="vllm_sim.log")
    args = parser.parse_args()

    server_state = VLLMServer(log_path=args.log)
    Handler.server_instance = server_state
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[server] 监听 127.0.0.1:{args.port}，日志={args.log}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
