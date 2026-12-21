#!/usr/bin/env bash
# FALLBACK inference server (llama-server). Main server is Strata: tools/serve.sh.
# Sadece 127.0.0.1. Model ve ayarlar env ile değiştirilebilir.
#
# Varsayılan model (2026-12-05): Qwen4-35B-A3B (MoE, 3B aktif), resmi Unsloth UD-Q4_K_XL + Q8_0 engram.
# Ayrıntı: docs/DECISIONS.md 2026-12-05. PoC modeli Qwen3.5-9B aynı gün silindi.
# llama.cpp: /data/llm/llama.cpp-new (Qwen4 desteği #33626, b12932 sonrası).
#
# Yerleşim (8 GB VRAM, 32 GB RAM):
#   engram (n-gram tablosu, ~20 GiB Q8_0) -> NVMe: --ple + --lazy-mode on (satırlar istendikçe okunur, RAM'de tutulmaz)
#   her tokende kullanılanlar (attention, shared expert, router, MTP) + KV cache -> VRAM (-ngl 99)
#   routed expert'ler -> ilk LLM_CPU_MOE (36) katmanınınki RAM'de, kalan 5 katman VRAM'de
#   -ub 4096: büyük batch'te RAM'deki expert'ler GPU'ya kopyalanıp toplu işlenir (pp 187 -> 560 t/s, 2026-12-05 ölçüm)
#   MTP (--spec-type draft-mtp) şimdilik kapalı: kabul %41, gen 29.3 -> 30.5 t/s, +1.2 GB VRAM
# KV RAM'e konmaz: 10/41 katmanda ve 4x sıkıştırılmış (~2.5 KB/token), CPU'ya almak sadece yavaşlatır.
# Uzun context (2026-12-05 ölçüm):
#   LLM_CTX=262144 LLM_CPU_MOE=41 LLM_UB=1024 -> gen 28.2 t/s, pp 278 t/s, VRAM 7.7 GB (sınırda)
#   LLM_CTX=131072 LLM_CPU_MOE=41 LLM_UB=1024 -> gen 28.5 t/s, pp 266 t/s, VRAM 5.3 GB
#   400K: q8 KV 4.25 GB, sığmıyor; q4_0 KV CUDA "not supported" ile çöküyor; KV RAM'de (--no-kv-offload) 2.2 t/s.
#   Harness'ın sıkıştırma eşiği aynı LLM_CTX'i okur (config.CTX_TOKENS): harness'ı da aynı env'le çalıştır.
#
# Başka bir GGUF: LLM_MODEL=... ; engram'sız model LLM_PLE=none ; MoE değilse LLM_CPU_MOE=0.
# Görsel giriş: mmproj varsa otomatik eklenir (LLM_MMPROJ=yol ile değiştir, LLM_MMPROJ=none ile kapat).
set -euo pipefail
D=/data/llm/models/qwen4-35b-a3b
B=${LLM_BIN:-/data/llm/llama.cpp-new/build/bin}
MODEL=${LLM_MODEL:-$D/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf}
PLE=${LLM_PLE:-$D/engram/Qwen4-35B-A3B-engram-Q8_0.gguf_file}
CTX=${LLM_CTX:-32768}
UB=${LLM_UB:-4096}
CPU_MOE=${LLM_CPU_MOE:-36}
# LoRA (öğrenme hattı): LLM_LORA=yol, ya da etkinleştirilmiş adapter (state/adapters/ACTIVE). LLM_LORA=none: yok.
# Uncensored LoRA (models/qwen4-35b-a3b-unc) sunucu düzeyinde yüklenmez; ileride istek başına anahtar olacak.
LORA=${LLM_LORA:-}
if [ -z "$LORA" ] && [ -f /data/llm/state/adapters/ACTIVE ]; then LORA=$(cat /data/llm/state/adapters/ACTIVE); fi
[ "$LORA" = "none" ] && LORA=""
[ "$PLE" = "none" ] && PLE=""
[ "$CPU_MOE" = "0" ] && CPU_MOE=""
MMPROJ=${LLM_MMPROJ:-$D/mmproj-BF16.gguf}
[ "$MMPROJ" = "none" ] && MMPROJ=""
[ -n "$MMPROJ" ] && [ ! -f "$MMPROJ" ] && MMPROJ=""
MMPROJ_ARGS=()
if [ -n "$MMPROJ" ]; then
  MMPROJ_ARGS+=(--mmproj "$MMPROJ")
  # 8 GB VRAM: keep the vision encoder on CPU by default; LLM_MMPROJ_OFFLOAD=1 puts it on the GPU.
  [ "${LLM_MMPROJ_OFFLOAD:-0}" = "1" ] || MMPROJ_ARGS+=(--no-mmproj-offload)
fi
exec "$B/llama-server" \
  -m "$MODEL" --alias "${LLM_ALIAS:-qwen4-35b}" \
  --host 127.0.0.1 --port "${LLM_PORT:-8080}" \
  -ngl 99 -c "$CTX" -np 1 -fa on \
  -ctk q8_0 -ctv q8_0 \
  --jinja --reasoning-format deepseek \
  --slot-save-path /data/llm/state/slots \
  ${PLE:+--ple "$PLE" --lazy-mode on} \
  ${CPU_MOE:+--n-cpu-moe "$CPU_MOE"} -t "${LLM_THREADS:-8}" -ub "$UB" -b "$UB" \
  ${LORA:+--lora "$LORA"} \
  "${MMPROJ_ARGS[@]}" \
  --metrics "$@"
