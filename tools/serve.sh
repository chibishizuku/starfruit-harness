#!/usr/bin/env bash
# Main inference server: Strata, foreground (127.0.0.1:8080, 128K default;
# STRATA_PROFILE selects the 64K/96K/128K run profile).
# The old llama.cpp server is kept as a fallback at tools/serve-llama.sh.
#
# Strata's run profile (state/strata/launch/ud-q4_k_xl-128k.json) is generated once by
# `strata launch ... --context 128k --vision on`; it points at the existing model files and
# the prepared trunk view. `strata serve --profile` keeps the engine in the foreground so
# systemd can own it (unlike `strata launch`, which returns after starting a background run).
set -euo pipefail
if [ -f /data/llm/strata/env.sh ]; then
  . /data/llm/strata/env.sh
fi
PROFILE=${STRATA_PROFILE:-/data/llm/strata/state/strata/launch/ud-q4_k_xl-128k.json}
if [ ! -f "$PROFILE" ]; then
  echo "Strata run profile not found: $PROFILE" >&2
  echo "Generate it with: strata launch --family qwen4-35b-a3b --model UD-Q4_K_XL --model-path /data/llm/models/qwen4-35b-a3b/UD-Q4_K_XL --context 128k --vision on --port 8080 --no-tui --yes" >&2
  exit 1
fi
exec strata serve --profile "$PROFILE" --host 127.0.0.1 --port "${LLM_PORT:-8080}" --quiet
