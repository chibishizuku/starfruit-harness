# Configuration

| File | What it controls |
|---|---|
| [persona.md](/data/llm/repo/config/persona.md) | The assistant's character and voice. Personal; not tracked. |
| [persona.example.md](/data/llm/repo/config/persona.example.md) | Template for a persona. |
| [profiles.toml](/data/llm/repo/config/profiles.toml) | Per-model compensation profiles (for example `qwen4`). |
| [features.toml](/data/llm/repo/config/features.toml) | Published defaults; optional features are off. |
| [features.local.toml](/data/llm/repo/config/features.local.toml) | Machine-local overrides; not tracked. |
| [autonomy.toml](/data/llm/repo/config/autonomy.toml) | Wake-up loop limits, quiet hours. |

Environment lives in [../env.sh](/data/llm/repo/env.sh) and, locally, `env.local.sh`.
`MIRAI_*` variables are primary; `STARFRUIT_*` and `ASISTAN_*` are read as fallbacks so old
machine setup keeps working.

The main inference settings are `LLM_URL`, `LLM_CTX` (engine ceiling, 131072),
`MIRAI_COMPANION_CTX` (98304 by default) and optional `LLM_API_KEY`. The active server profile
(96K default) is the real ceiling; `Agent` caps to it. `mirai llm-server start` starts
`tools/serve.sh`; no instance is started by the harness itself.
