#!/usr/bin/env bash
# Qwen4-35B-A3B (MoE, 3B aktif) yerleşimi. Ayrıntı: docs/KARARLAR.md 2026-12-05.
#   engram (n-gram tablosu, ~20 GiB Q8_0) -> NVMe: --ple + --lazy-mode on (satırlar istendikçe okunur, RAM'de tutulmaz)
#   her tokende kullanılanlar (attention, shared expert, router, MTP) + KV cache -> VRAM (-ngl 999)
#   routed expert'ler -> ilk LLM_CPU_MOE (36) katmanınınki RAM'de, kalan 5 katman VRAM'de
#   -ub 4096: büyük batch'te RAM'deki expert'ler GPU'ya kopyalanıp toplu işlenir (pp 187 -> 560 t/s, 2026-12-05 ölçüm)
#   MTP (--spec-type draft-mtp) şimdilik kapalı: kabul %41, gen 29.3 -> 30.5 t/s, +1.2 GB VRAM
# KV RAM'e konmaz: 10/41 katmanda ve 4x sıkıştırılmış (~2.5 KB/token), CPU'ya almak sadece yavaşlatır.
# Uzun context (2026-12-05 ölçüm):
#   LLM_CTX=262144 LLM_CPU_MOE=41 LLM_UB=1024 -> gen 28.2 t/s, pp 278 t/s, VRAM 7.7 GB (sınırda)
#   LLM_CTX=131072 LLM_CPU_MOE=41 LLM_UB=1024 -> gen 28.5 t/s, pp 266 t/s, VRAM 5.3 GB
#   400K: q8 KV 4.25 GB, sığmıyor; q4_0 KV CUDA "not supported" ile çöküyor; KV RAM'de (--no-kv-offload) 2.2 t/s.
set -euo pipefail
D=/data/llm/models/qwen4-35b-a3b
export LLM_MODEL=${LLM_MODEL:-$D/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf}
export LLM_ALIAS=${LLM_ALIAS:-qwen4-35b}
export LLM_BIN=${LLM_BIN:-/data/llm/llama.cpp-new/build/bin}  # Qwen4 desteği (#33626) b12932 sonrası
export LLM_LORA=${LLM_LORA:-none}   # uncensored LoRA istek başına (ileride); sunucu düzeyinde kapalı
exec /data/llm/repo/tools/serve.sh \
  --ple "${LLM_PLE:-$D/engram/Qwen4-35B-A3B-engram-Q8_0.gguf_file}" --lazy-mode on \
  --n-cpu-moe "${LLM_CPU_MOE:-36}" -t "${LLM_THREADS:-8}" -ub "${LLM_UB:-4096}" -b "${LLM_UB:-4096}" "$@"
