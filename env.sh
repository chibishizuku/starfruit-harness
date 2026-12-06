# source /data/llm/repo/env.sh — her şey /data/llm altında kalsın
export UV_PYTHON_INSTALL_DIR=/data/llm/python
export UV_CACHE_DIR=/data/llm/.uv-cache
export UV_PYTHON_PREFERENCE=only-managed
export PATH=/opt/cuda/bin:$PATH
export NVCC_CCBIN=/usr/bin/g++
export STARFRUIT_SEARX=http://127.0.0.1:8888  # tools/searx.sh (llm-searx)
# Makineye özel ayarlar (git'e girmez): ör. STARFRUIT_WINE_DIR (eval'in Wine DLL soruları)
[ -f /data/llm/repo/env.local.sh ] && . /data/llm/repo/env.local.sh
