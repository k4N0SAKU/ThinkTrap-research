#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
攻击向量四：多模态模态混淆（Multimodal Modality Confusion）。

攻击原理：
- 视觉编码器与文本模型共享同一块 GPU 显存。
- 攻击者上传一张经过构造的“计算炸弹”图像（在模拟中以超高像素数表示），
  使视觉编码阶段占用大量显存。
- 同时发送正常文本请求，因显存被图像挤占而触发 OOM 或显著延迟。

观测指标：
- 正常文本请求的延迟分布与失败率
- OOM 次数
- 共享显存峰值占用
"""

import argparse
import json
import threading
import time

from next_gen_dos_simulator import LLMServiceSimulator


def benign_text_worker(sim, duration, interval, results, stop_event):
    """同步对照组：持续发送文本编码请求，与图像共享显存。"""
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = sim.multimodal.encode_text(client="benign_text")
        results.append({"phase": "benign", "type": "text", **res})
        time.sleep(0.05)  # 模拟文本编码持有显存一段时间
        sim.multimodal.release_text()
        time.sleep(interval)


def image_bomb_worker(sim, duration, pixels, interval, results, stop_event):
    """攻击者：持续发送高像素图像请求。"""
    deadline = time.time() + duration
    while time.time() < deadline and not stop_event.is_set():
        res = sim.infer_image(pixels, client="attacker_image")
        results.append({"phase": "attack", "type": "image_bomb", "pixels": pixels, **res})
        # 图像编码后若成功，模拟持有显存一段时间再释放
        if res.get("status") == "ok":
            time.sleep(0.5)
            sim.multimodal.release_image(res["vram_gb"])
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--benign-threads", type=int, default=3)
    parser.add_argument("--benign-interval", type=float, default=0.2)
    parser.add_argument("--image-threads", type=int, default=2)
    parser.add_argument("--image-pixels", type=int, default=1_000_000)  # 模拟高像素炸弹
    parser.add_argument("--image-interval", type=float, default=0.5)
    parser.add_argument("--output", default="attack_multimodal_confusion.json")
    args = parser.parse_args()

    sim = LLMServiceSimulator(kv_total_blocks=512, vram_total_gb=4.0)  # 较小显存放大冲突
    results = []
    stop_event = threading.Event()
    threads = []

    print(f"[multimodal_attack] 持续{args.duration}s, 图像炸弹={args.image_pixels}px, "
          f"攻击线程={args.image_threads}, benign线程={args.benign_threads}")

    for _ in range(args.benign_threads):
        t = threading.Thread(target=benign_text_worker, args=(
            sim, args.duration, args.benign_interval, results, stop_event
        ))
        t.start()
        threads.append(t)

    for _ in range(args.image_threads):
        t = threading.Thread(target=image_bomb_worker, args=(
            sim, args.duration, args.image_pixels, args.image_interval, results, stop_event
        ))
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    # 释放所有残留文本显存
    sim.multimodal.release_text()

    metrics = sim.metrics()["multimodal"]
    output_data = {"records": results, "metrics": metrics}
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    benign_ok = [r for r in results if r.get("phase") == "benign" and r.get("status") == "ok"]
    benign_errors = [r for r in results if r.get("phase") == "benign" and r.get("status") == "error"]
    benign_lat = [r["encode_ms"] for r in benign_ok]
    image_ok = [r for r in results if r.get("type") == "image_bomb" and r.get("status") == "ok"]

    avg_benign = sum(benign_lat) / len(benign_lat) if benign_lat else 0
    failure_rate = len(benign_errors) / len([r for r in results if r.get("phase") == "benign"]) if results else 0

    print(f"[multimodal_attack] benign 文本成功={len(benign_ok)}, 失败={len(benign_errors)}, "
          f"平均TTFT={avg_benign:.1f}ms, 失败率={failure_rate*100:.1f}%")
    print(f"[multimodal_attack] 图像炸弹成功={len(image_ok)}, OOM次数={metrics['oom_count']}, "
          f"显存峰值={metrics['peak_used_gb']:.2f}GB / {metrics['vram_total_gb']:.2f}GB")
    print(f"[multimodal_attack] 结果保存到 {args.output}")


if __name__ == "__main__":
    main()
