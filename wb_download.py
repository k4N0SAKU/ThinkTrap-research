# -*- coding: utf-8 -*-
"""
方向2 · 阶段0：白盒模型权重下载（走 hf-mirror，适配国内网络）

下载清单（按体积从小到大顺序，避免带宽争抢）：
  1. Qwen/Qwen2.5-0.5B-Instruct      ~1.0 GB  冒烟/管线验证
  2. unsloth/gemma-3-1b-it           ~2.0 GB  对照组（含 QK-norm）
  3. unsloth/Llama-3.2-1B-Instruct   ~2.5 GB  llama 系（GQA，无 QK-norm）
  4. microsoft/Phi-3-mini-4k-instruct~7.6 GB  主靶（对应 Ollama phi3:3.8b）

用法：
    python wb_download.py            # 全部
    python wb_download.py 1 2        # 只下 1、2 号
"""
import os
import sys
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
# hf-mirror 不代理 Xet 传输：大权重文件会挂在 0 字节的 .incomplete，必须回退经典 HTTP
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import snapshot_download  # noqa: E402

MODELS = [
    ("qwen05", "Qwen/Qwen2.5-0.5B-Instruct"),        # 已完成：冒烟 + 无 QK-norm 参照
    ("llama32_1b", "unsloth/Llama-3.2-1B-Instruct"),  # ~8.5 MB/s
    ("phi3_mini", "microsoft/Phi-3-mini-4k-instruct"),  # 主靶 ~8.9 MB/s
    ("qwen3_06b", "Qwen/Qwen3-0.6B"),                # QK-norm 对照组（快）
    ("gemma3_1b", "unsloth/gemma-3-1b-it"),          # QK-norm 对照（冷门仓库，best-effort）
]

# 只取推理所需文件，跳过 gguf/onnx/original 等冗余
ALLOW = [
    "*.json", "*.safetensors", "*.model", "*.txt", "tokenizer*",
    "vocab*", "merges.txt", "chat_template*",
]
IGNORE = ["*.gguf", "*.pth", "*.bin", "*.onnx", "*.h5", "original/*", "*.md"]


def main():
    wanted = sys.argv[1:] or [str(i + 1) for i in range(len(MODELS))]
    endpoint = os.environ["HF_ENDPOINT"]
    print(f"[env] HF_ENDPOINT={endpoint}", flush=True)
    for idx, (tag, repo) in enumerate(MODELS, start=1):
        if str(idx) not in wanted:
            continue
        t0 = time.time()
        print(f"\n[{idx}/{len(MODELS)}] {tag} <- {repo} ...", flush=True)
        try:
            path = snapshot_download(
                repo_id=repo,
                allow_patterns=ALLOW,
                ignore_patterns=IGNORE,
                max_workers=4,
            )
            size = sum(
                os.path.getsize(os.path.join(dp, f))
                for dp, _, fn in os.walk(path)
                for f in fn
            )
            print(
                f"[ok] {tag}: {size / 1e9:.2f} GB in {time.time() - t0:.0f}s -> {path}",
                flush=True,
            )
        except Exception as e:  # noqa: BLE001
            print(f"[fail] {tag}: {type(e).__name__}: {e}", flush=True)


if __name__ == "__main__":
    main()
