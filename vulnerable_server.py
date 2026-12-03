#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模拟具备“动态模型加载”能力的 LLM 推理服务。
每次请求到达时：
  1) 检查当前 GPU 显存中是否已加载目标模型；
  2) 若未加载，则模拟卸载旧模型 + 加载新模型（耗时 LOAD_DELAY）；
  3) 执行极简推理并返回结果。

加载/卸载过程持有全局锁，因此并发请求会被串行化排队，
这正是“模型加载风暴”能够造成队列拥塞的根因。
"""

import argparse
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ModelLoadServer:
    def __init__(self, load_delay: float, log_path: str):
        self.load_delay = load_delay
        self.log_path = log_path
        self.current_model = None          # 当前已加载到“显存”的模型
        self.lock = threading.Lock()       # 模拟单卡 GPU 加载串行化
        self.request_count = 0

        # 配置日志：每条请求一行 JSON，方便后续自动分析
        self.logger = logging.getLogger("model_load_server")
        self.logger.setLevel(logging.INFO)
        if self.logger.handlers:
            self.logger.handlers.clear()
        fh = logging.FileHandler(self.log_path, mode="w", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(fh)

    def infer(self, model: str, prompt: str, max_tokens: int, client: str):
        start = time.perf_counter()
        with self.lock:
            # 关键逻辑：模型未命中则触发加载/卸载
            if self.current_model != model:
                if self.current_model is not None:
                    time.sleep(0.1)        # 模拟卸载旧模型
                time.sleep(self.load_delay)  # 模拟加载新模型（耗时）
                self.current_model = model
                action = "load"
            else:
                action = "hit"
            # 极简推理：max_tokens=1 时几乎不消耗计算
            time.sleep(0.005 * max_tokens)
        latency = time.perf_counter() - start
        self.request_count += 1
        self.logger.info(json.dumps({
            "ts": time.time(),
            "req_id": self.request_count,
            "client": client,
            "model": model,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "action": action,
            "latency_ms": round(latency * 1000, 3)
        }, ensure_ascii=False))
        return {"model": model, "tokens": list(range(min(max_tokens, 1))), "latency_ms": round(latency * 1000, 3)}


class Handler(BaseHTTPRequestHandler):
    server_instance = None

    def log_message(self, format, *args):
        # 关闭默认控制台访问日志，避免污染输出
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
            model = payload.get("model", "default")
            prompt = payload.get("prompt", "")
            max_tokens = int(payload.get("max_tokens", 1))
            client = payload.get("client", "unknown")
            result = self.server_instance.infer(model, prompt, max_tokens, client)
            self._send_json(200, result)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "loaded_model": self.server_instance.current_model})
        else:
            self._send_json(404, {"error": "not found"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--load-delay", type=float, default=2.5, help="模型切换加载耗时（秒）")
    parser.add_argument("--log", type=str, default="experiment.log")
    args = parser.parse_args()

    server_state = ModelLoadServer(load_delay=args.load_delay, log_path=args.log)
    Handler.server_instance = server_state

    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[server] 监听 127.0.0.1:{args.port}，模型切换延迟={args.load_delay}s，日志={args.log}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        print("[server] 已关闭")


if __name__ == "__main__":
    main()
