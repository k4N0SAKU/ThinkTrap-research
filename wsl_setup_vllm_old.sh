#!/usr/bin/env bash
# vLLM v0.5.5 旧版本编译流水线 (版本bisect: 验证历史abort泄漏) — 幂等
set -x
exec > /home/setup_vllm_old.log 2>&1
echo "=== vLLM v0.5.5 setup start $(date) ==="

if [ ! -d /root/vllm-env-old ]; then
  python3 -m venv /root/vllm-env-old
fi
source /root/vllm-env-old/bin/activate
pip install --upgrade pip wheel setuptools -i https://pypi.tuna.tsinghua.edu.cn/simple -q

if [ ! -d /root/vllm-src-055 ]; then
  git clone --depth 1 --branch v0.5.5 https://github.com/vllm-project/vllm /root/vllm-src-055 \
    || git clone --depth 1 --branch v0.5.5 https://ghproxy.net/https://github.com/vllm-project/vllm /root/vllm-src-055 \
    || { echo CLONE_FAIL; exit 1; }
fi

cd /root/vllm-src-055
# 旧版 CPU 依赖: 主源官方cpu轮子, 备源清华(其余依赖)
if [ -f requirements/cpu.txt ]; then
  pip install -r requirements/cpu.txt \
    -i https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.tuna.tsinghua.edu.cn/simple || { echo TORCH_FAIL; exit 1; }
else
  # 没有 cpu.txt 的老版本: 直接装官方cpu轮子的torch(读setup.py推断, 兜底2.3.1)
  pip install torch==2.3.1+cpu \
    -i https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.tuna.tsinghua.edu.cn/simple || { echo TORCH_FAIL; exit 1; }
fi

pip install setuptools-rust setuptools_scm wheel ninja cmake packaging \
  -i https://pypi.tuna.tsinghua.edu.cn/simple -q || echo DEP_WARN

rm -rf build *.egg-info .deps
VLLM_TARGET_DEVICE=cpu pip install -v . --no-build-isolation > /root/vllm_old_build.log 2>&1 \
  || { echo BUILD_FAIL; tail -20 /root/vllm_old_build.log; exit 1; }

python -c "import vllm; print('OLD_VLLM_OK', vllm.__version__)"
touch /root/vllm_old_setup_done
echo "=== setup DONE $(date) ==="
