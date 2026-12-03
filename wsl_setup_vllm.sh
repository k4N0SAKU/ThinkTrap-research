#!/usr/bin/env bash
# WSL2 vLLM-CPU 后台安装流水线 (孤立KVCache真实系统验证准备)
set -x
exec > /home/setup_vllm.log 2>&1
echo "=== vLLM CPU setup start $(date) ==="

sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip build-essential cmake ninja-build git

python3 -m venv ~/vllm-env
source ~/vllm-env/bin/activate
pip install --upgrade pip wheel setuptools -i https://pypi.tuna.tsinghua.edu.cn/simple

# CPU torch: 主源=清华PyPI镜像(依赖), extra=阿里云pytorch-wheels/cpu(轮子)
pip install torch -i https://pypi.tuna.tsinghua.edu.cn/simple \
  --extra-index-url https://mirrors.aliyun.com/pytorch-wheels/cpu/ || { echo TORCH_FAIL; exit 1; }

# vLLM 源码 (浅克隆, 幂等: 已存在则跳过; 失败走代理镜像)
if [ ! -d ~/vllm-src ]; then
  git clone --depth 1 https://github.com/vllm-project/vllm ~/vllm-src \
    || git clone --depth 1 https://ghproxy.net/https://github.com/vllm-project/vllm ~/vllm-src \
    || { echo CLONE_FAIL; exit 1; }
fi

cd ~/vllm-src
# vLLM CPU 构建锁定精确 torch==X+cpu: 直接按 requirements/cpu.txt 安装
# 主源=阿里云pytorch轮子镜像(+cpu本地版本), 备源=清华PyPI(其余依赖)
if [ -f requirements/cpu.txt ]; then
  pip install -r requirements/cpu.txt \
    -i https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.tuna.tsinghua.edu.cn/simple || { echo TORCH_FAIL; exit 1; }
fi
pip install setuptools-rust wheel ninja cmake -i https://pypi.tuna.tsinghua.edu.cn/simple || echo DEP_WARN
# 解析 pyproject.toml [build-system] requires 全量预装, 免打地鼠
BUILD_REQ=$(python3 -c "
import tomllib
with open('pyproject.toml','rb') as f:
    d = tomllib.load(f)
print(' '.join('\"'+r+'\"' for r in d['build-system']['requires']))
")
echo "BUILD_REQ=$BUILD_REQ"
pip install $BUILD_REQ -i https://pypi.tuna.tsinghua.edu.cn/simple || echo BUILDREQ_WARN
VLLM_TARGET_DEVICE=cpu PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
  pip install -v . --no-build-isolation || { echo BUILD_FAIL; exit 1; }

# 预下载小模型 (hf-mirror)
pip install -q huggingface_hub
HF_ENDPOINT=https://hf-mirror.com huggingface-cli download Qwen/Qwen2.5-0.5B-Instruct \
  --local-dir ~/models/qwen2.5-0.5b --local-dir-use-symlinks False || echo MODEL_WARN

python3 -c "import vllm; print('VLLM_VERSION', vllm.__version__)"
touch ~/vllm_setup_done
echo "=== setup DONE $(date) ==="
