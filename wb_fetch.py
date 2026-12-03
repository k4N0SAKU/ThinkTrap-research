# -*- coding: utf-8 -*-
"""
方向2 · 阶段0：并行分块模型下载器（ModelScope 主源 + hf-mirror 回退）

背景：huggingface_hub 的两个问题——
  1) 0.36 默认走 Xet，hf-mirror 不代理，大权重会挂在 0 字节 .incomplete（用 HF_HUB_DISABLE_XET=1 规避）
  2) 镜像按 IP 限速，单连接 0.3~3 MB/s；huggingface_hub 的顺序/少量连接模式跑满带宽很慢
本脚本改用 Range 并行分块 + 断点续传（状态文件记录已完成 chunk），实测可稳定越过限速点。

用法：
    python wb_fetch.py qwen3_06b gemma3_1b phi3_mini
    python wb_fetch.py --workers 6 phi3_mini
"""
import argparse
import json
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "curl/8"}
MS_URL = "https://modelscope.cn/api/v1/models/{mid}/repo?Revision=master&FilePath={path}"
HF_URL = "https://hf-mirror.com/{mid}/resolve/main/{path}"
MS_FILES = "https://modelscope.cn/api/v1/models/{mid}/repo/files?Revision=master&Root="

# tag -> (ModelScope repo id, hf-mirror repo id)
REGISTRY = {
    "qwen3_06b": ("Qwen/Qwen3-0.6B", "Qwen/Qwen3-0.6B"),
    "gemma3_1b": ("LLM-Research/gemma-3-1b-it", "unsloth/gemma-3-1b-it"),
    "phi3_mini": ("LLM-Research/Phi-3-mini-4k-instruct", "microsoft/Phi-3-mini-4k-instruct"),
}

SKIP_SUFFIX = (".md", ".gitattributes", "LICENSE", ".bin", ".gguf", ".onnx")
CHUNK = 8 << 20  # 8 MiB


def list_files(ms_id):
    r = urllib.request.urlopen(
        urllib.request.Request(MS_FILES.format(mid=ms_id), headers=UA), timeout=30
    )
    files = json.load(r)["Data"]["Files"]
    out = []
    for f in files:
        name = f["Name"]
        if f.get("Type") != "blob" or name.endswith(SKIP_SUFFIX):
            continue
        out.append((name, int(f["Size"])))
    return out


def fetch_chunk(urls, start, end, retries=4):
    """按 Range 取 [start, end]，依次尝试各源。"""
    last = None
    for attempt in range(retries):
        for base in urls:
            try:
                req = urllib.request.Request(
                    base, headers=dict(UA, Range="bytes=%d-%d" % (start, end))
                )
                r = urllib.request.urlopen(req, timeout=60)
                buf = r.read()
                if len(buf) == end - start + 1:
                    return buf
                last = "short read %d != %d" % (len(buf), end - start + 1)
            except Exception as e:  # noqa: BLE001
                last = type(e).__name__ + ": " + str(e)
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("chunk %d-%d failed: %s" % (start, end, last))


def download_file(name, size, urls, dest_dir, workers):
    dest = os.path.join(dest_dir, name)
    state_path = os.path.join(dest_dir, ".state", name + ".json")
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) == size:
        print("[skip] " + name + " (already complete)", flush=True)
        return True

    n_chunks = (size + CHUNK - 1) // CHUNK
    done = set()
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as f:
                st = json.load(f)
            if st.get("size") == size:
                done = set(st.get("done", []))
        except Exception:
            done = set()

    mode = "r+b" if os.path.exists(dest) else "wb"
    with open(dest, mode) as f:
        f.truncate(size)

    todo = queue.Queue()
    for i in range(n_chunks):
        if i not in done:
            todo.put(i)

    total_left = todo.qsize()
    if total_left == 0:
        print("[skip] " + name + " (all chunks done)", flush=True)
        return True

    lock = threading.Lock()
    counter = {"n": 0}
    t0 = time.time()
    errors = []

    def worker():
        fh = open(dest, "r+b")
        while True:
            try:
                i = todo.get_nowait()
            except queue.Empty:
                break
            start = i * CHUNK
            end = min(start + CHUNK, size) - 1
            try:
                buf = fetch_chunk(urls, start, end)
                fh.seek(start)
                fh.write(buf)
                fh.flush()
                with lock:
                    done.add(i)
                    counter["n"] += 1
                    if counter["n"] % 8 == 0:
                        with open(state_path, "w", encoding="utf-8") as sf:
                            json.dump({"size": size, "done": sorted(done)}, sf)
                        got = counter["n"] * CHUNK / 1e6
                        el = time.time() - t0
                        print(
                            "      " + name + " %.1f/%.1f MB  %.2f MB/s"
                            % (got, total_left * CHUNK / 1e6, got / max(el, 0.01)),
                            flush=True,
                        )
            except Exception as e:  # noqa: BLE001
                with lock:
                    errors.append(str(e))
            finally:
                todo.task_done()
        fh.close()

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with open(state_path, "w", encoding="utf-8") as sf:
        json.dump({"size": size, "done": sorted(done)}, sf)

    ok = len(done) == n_chunks and os.path.getsize(dest) == size
    el = time.time() - t0
    print(
        "[%s] %s  %d/%d chunks  %.1f MB  %.1fs  %.2f MB/s"
        % (
            "ok" if ok else "partial",
            name,
            len(done),
            n_chunks,
            size / 1e6,
            el,
            size / 1e6 / max(el, 0.01),
        ),
        flush=True,
    )
    if not ok and errors:
        print("       last error: " + errors[-1], flush=True)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tags", nargs="+")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--root", default="wb_models")
    args = ap.parse_args()

    for tag in args.tags:
        if tag not in REGISTRY:
            print("[skip] unknown tag " + tag, flush=True)
            continue
        ms_id, hf_id = REGISTRY[tag]
        dest_dir = os.path.join(args.root, tag)
        os.makedirs(dest_dir, exist_ok=True)
        print("\n=== " + tag + "  <- " + ms_id + " ===", flush=True)
        try:
            files = list_files(ms_id)
        except Exception as e:  # noqa: BLE001
            print("[fail] list files: " + type(e).__name__ + ": " + str(e), flush=True)
            continue
        total = sum(s for _, s in files)
        print(
            "[files] %d files, %.2f GB" % (len(files), total / 1e9), flush=True
        )
        for name, size in files:
            urls = [
                MS_URL.format(mid=ms_id, path=name),
                HF_URL.format(mid=hf_id, path=name),
            ]
            sub = os.path.dirname(name)
            out_dir = os.path.join(dest_dir, sub) if sub else dest_dir
            os.makedirs(out_dir, exist_ok=True)
            try:
                download_file(name, size, urls, out_dir, args.workers)
            except Exception as e:  # noqa: BLE001
                print("[fail] " + name + ": " + str(e), flush=True)
    print("\n[done]", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
