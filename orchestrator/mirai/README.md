# `mirai` package

The Python package behind the `mirai` command. The command-line entry point is
`mirai.cli:main`; the installed script is `.venv/bin/mirai`.

| Module | Responsibility |
|---|---|
| [cli.py](/data/llm/repo/orchestrator/mirai/cli.py) | `mirai ask/chat/mem/fb/scan/learn/life`; images and screenshots |
| [config.py](/data/llm/repo/orchestrator/mirai/config.py) | modes, persona, compensation profiles, feature switches |
| [core/](/data/llm/repo/orchestrator/mirai/core/README.md) | domain-agnostic agent loop, tools, sandbox, memory, model client |
| [packs/re/](/data/llm/repo/orchestrator/mirai/packs/re/README.md) | reverse-engineering pack: tools, checks and references |
| [learning/](/data/llm/repo/orchestrator/mirai/learning/README.md) | feedback pairs, STaR data and the LoRA path |
| [autonomy.py](/data/llm/repo/orchestrator/mirai/autonomy.py) | wake-up loop, quiet hours and message limits (off by default) |
| [web_api.py](/data/llm/repo/orchestrator/mirai/web_api.py) | optional token-protected local API for the web UI |
| [envvars.py](/data/llm/repo/orchestrator/mirai/envvars.py) | `MIRAI_*` environment variables, with old-name fallbacks |

The core must stay domain-agnostic. Everything specific to reverse engineering belongs in
`packs/re`; a new domain should be a new pack, not a new branch in the loop.
