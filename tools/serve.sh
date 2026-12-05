#!/usr/bin/env bash
# PoC inference sunucusu. Sadece 127.0.0.1. Model ve ayarlar env ile değiştirilebilir.
set -euo pipefail
B=${LLM_BIN:-/data/llm/llama.cpp/build/bin}  # yeni llama.cpp denemesi: LLM_BIN=/data/llm/llama.cpp-new/build/bin
MODEL=${LLM_MODEL:-/data/llm/models/qwen3.5-9b/Qwen3.5-9B-Q4_K_M.gguf}
CTX=${LLM_CTX:-32768}
# LoRA (öğrenme hattı): LLM_LORA=yol, ya da etkinleştirilmiş adapter (state/adapters/ACTIVE). LLM_LORA=none: yok.
LORA=${LLM_LORA:-}
if [ -z "$LORA" ] && [ -f /data/llm/state/adapters/ACTIVE ]; then LORA=$(cat /data/llm/state/adapters/ACTIVE); fi
[ "$LORA" = "none" ] && LORA=""
exec "$B/llama-server" \
  -m "$MODEL" --alias "${LLM_ALIAS:-poc}" \
  --host 127.0.0.1 --port "${LLM_PORT:-8080}" \
  -ngl 99 -c "$CTX" -np 1 -fa on \
  -ctk q8_0 -ctv q8_0 \
  --jinja --reasoning-format deepseek \
  --slot-save-path /data/llm/state/slots \
  ${LORA:+--lora "$LORA"} \
  --metrics "$@"
