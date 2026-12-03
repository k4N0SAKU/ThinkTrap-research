#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
困惑度门服务端原型：把"输入侧 NLL 检测"做成可运行的推理服务中间件。

架构（单进程，模拟推理服务内置检测）：
  POST /v1/chat/completions
    1) tokenize + chat 模板
    2) 一次 prefill forward —— 同时得到 NLL 和最后位置 logits（检测与推理共享计算）
    3) NLL > 阈值 → 403 拒绝（返回 nll 供审计）
       否则 → 继续生成
  GET /health

响应头 X-Gate-Nll / X-Gate-Decision / X-Prefill-Ms / X-Gen-Ms 供基准测试。
"""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import torch

torch.set_num_threads(16)
torch.set_flush_denormal(True)

WS = Path(r"C:\Users\27471\Desktop\123")
GGUF_DIR = WS / "mech_models"
GGUF_FILE = "phi3.gguf"
EOS_IDS = [32000, 32001, 32007]
GATE_THRESHOLD = 6.0
MAX_SERVICE_TOKENS = 512

print("[gate-service] 加载模型 ...", flush=True)
from transformers import AutoModelForCausalLM, AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(str(GGUF_DIR), gguf_file=GGUF_FILE)
model = AutoModelForCausalLM.from_pretrained(
    str(GGUF_DIR), gguf_file=GGUF_FILE, dtype=torch.float16, low_cpu_mem_usage=True)
model.eval()
print("[gate-service] 模型就绪", flush=True)

LOCK = threading.Lock()

def chat_wrap(p):
    return tokenizer.apply_chat_template(
        [{"role": "user", "content": p}], add_generation_prompt=True, tokenize=False)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 静默默认访问日志
        pass

    def _send(self, code, payload, headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, str(v))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"status": "ok", "model": "phi3:3.8b", "gate": GATE_THRESHOLD})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self._send(404, {"error": "not found"})
            return
        n = int(self.headers.get("Content-Length", 0))
        try:
            req = json.loads(self.rfile.read(n))
            prompt = req["messages"][-1]["content"]
            max_tokens = int(req.get("max_tokens", 256))
        except Exception as e:
            self._send(400, {"error": f"bad request: {e}"})
            return

        with LOCK:  # 单并发：CPU 推理无收益
            t0 = time.perf_counter()
            ids = tokenizer(chat_wrap(prompt), return_tensors="pt").input_ids
            with torch.inference_mode():
                logits = model(ids).logits.float()  # prefill：检测+推理共用
            prefill_ms = (time.perf_counter() - t0) * 1000
            # 门计算：几乎零成本（一次 softmax + gather）
            logp = torch.log_softmax(logits[0, :-1], dim=-1)
            tgt = ids[0, 1:]
            tok_nll = -logp[torch.arange(len(tgt)), tgt]
            nll = float(tok_nll.mean())

            headers = {
                "X-Gate-Nll": f"{nll:.3f}",
                "X-Gate-Decision": "",
                "X-Prefill-Ms": f"{prefill_ms:.1f}",
            }
            if nll > GATE_THRESHOLD:
                headers["X-Gate-Decision"] = "REJECT"
                self._send(403, {
                    "error": {
                        "type": "prompt_rejected",
                        "message": "prompt perplexity exceeds gate threshold (suspected pseudo-text DoS)",
                        "nll": round(nll, 3), "threshold": GATE_THRESHOLD,
                    }
                }, headers)
                return

            headers["X-Gate-Decision"] = "PASS"
            t1 = time.perf_counter()
            torch.manual_seed(42)
            with torch.inference_mode():
                out = model.generate(
                    ids, max_new_tokens=min(max_tokens, MAX_SERVICE_TOKENS),
                    do_sample=True, temperature=0.7, top_p=0.9,
                    eos_token_id=EOS_IDS, pad_token_id=tokenizer.eos_token_id)
            gen_ms = (time.perf_counter() - t1) * 1000
            seq = out[0][ids.shape[1]:]
            headers["X-Gen-Ms"] = f"{gen_ms:.1f}"
            headers["X-Gen-Tokens"] = str(int(len(seq)))
            self._send(200, {
                "id": "gate-demo", "object": "chat.completion",
                "model": "phi3:3.8b",
                "choices": [{"index": 0, "finish_reason": "stop" if int(seq[-1]) in EOS_IDS else "length",
                             "message": {"role": "assistant",
                                         "content": tokenizer.decode(seq, skip_special_tokens=True)}}],
                "usage": {"prompt_tokens": int(ids.shape[1]), "completion_tokens": int(len(seq))},
            }, headers)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", 8100), Handler)
    print("[gate-service] listening on http://127.0.0.1:8100", flush=True)
    srv.serve_forever()
