# Tools

| Script | Purpose |
|---|---|
| [serve.sh](/data/llm/repo/tools/serve.sh) | Main inference: `strata serve` with the 128K Qwen4 profile, foreground (systemd-friendly). |
| [serve-llama.sh](/data/llm/repo/tools/serve-llama.sh) | Old llama.cpp server; kept as a fallback. |
| [ask-clip.sh](/data/llm/repo/tools/ask-clip.sh) | Wayland clipboard shortcut that opens a terminal and runs `mirai ask --clip`. |
| [gpuwatch.py](/data/llm/repo/tools/gpuwatch.py) | Stops the GPU run above the temperature/VRAM limit. |
| [searx.sh](/data/llm/repo/tools/searx.sh) | Local SearXNG for `web_search`. |
| [backup.sh](/data/llm/repo/tools/backup.sh) | State, reports and untracked files to a separate disk. |

`mirai llm-server start|stop|status [--context 64k|96k|128k]` wraps the systemd user unit
around `serve.sh`. The old `on|off` spelling and the shell function were retired. The default
starts the 96K profile; use `--context 128k` for RE or `--context 64k` for the lightest load.

The Strata install lives outside the repo at `/data/llm/strata`; its profile is
`/data/llm/strata/state/strata/launch/ud-q4_k_xl-128k.json`. The model files are under
`/data/llm/models/qwen4-35b-a3b`.
