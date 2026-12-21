# Mirai — architecture (2026-12-21)

This is the architecture of the running installation. `ARCHITECTURE-HISTORY.md` and
`HANDOFF.md` are historical Turkish notes from the llama.cpp/Qwen3.5-9B period; the engine,
the CLI name and the context size have changed since.

## Overview

```mermaid
flowchart TD
  subgraph IF["Interfaces"]
    ZSH["~/.zshrc · mirai()"]
    CLI["mirai CLI<br/>.venv/bin/mirai"]
    CLIP["tools/ask-clip.sh"]
    WEB["web_api.py<br/>127.0.0.1:8765"]
    AUTO["autonomy.py<br/>mirai life tick / journal"]
  end

  subgraph CFG["Configuration"]
    ENV["env.sh + env.local.sh<br/>MIRAI_* / LLM_*"]
    PERSONA["config/persona.md<br/>Mirai"]
    PROFILES["config/profiles.toml<br/>qwen4"]
    FEATURES["config/features.toml<br/>+ features.local.toml"]
    AUTOCFG["config/autonomy.toml"]
  end

  subgraph CORE["Core harness (Python · orchestrator/mirai)"]
    AGENT["core/agent.py<br/>agent loop · modes · tools<br/>content checks · compaction"]
    LLM["core/llm.py<br/>OpenAI-compatible client<br/>ContextBudgetError"]
    MEM["core/memory.py<br/>SQLite + FTS5<br/>about / self / sensitive / re / general"]
    SESSION["core/session.py<br/>chat sessions · KV snapshots"]
    SKILLS["core/skills.py<br/>skill library"]
    SANDBOX["core/sandbox.py + seccomp<br/>T0 / T1 / T2 / T3"]
    PACK["packs/re/<br/>emulator · triage · refpack<br/>claim verification"]
    LEARNING["learning/<br/>feedback · STaR · LoRA data"]
    EVAL["eval/run.py + *.jsonl"]
  end

  subgraph INF["Inference"]
    SYSTEMD["systemd --user<br/>llm-server"]
    SERVE["tools/serve.sh<br/>strata serve --profile"]
    PROFILE["strata .../launch/<br/>ud-q4_k_xl-128k.json"]
    STRATA["Strata 0.2.36<br/>strata-q4-lite 0.1.84<br/>Qwen4-35B-A3B"]
    LLAMA["tools/serve-llama.sh<br/>llama.cpp fallback"]
  end

  subgraph ST["State and data (/data/llm)"]
    STATE["state/<br/>memory.sqlite · sessions/ · slots/<br/>trajectories/ · feedback.jsonl"]
    MODELS["models/qwen4-35b-a3b/<br/>UD-Q4_K_XL (shard 1+2) · mmproj<br/>engram/ · prepared/"]
    REFPACK["refpack/refpack.sqlite"]
    RUNS["runs/"]
    STRATADIR["strata/<br/>terminal · engine · state · config"]
  end

  subgraph EXT["External"]
    SEARX["SearXNG<br/>127.0.0.1:8888"]
    GPUWATCH["llm-gpuwatch<br/>temperature limit"]
    REMOTE["DeepSeek API<br/>(optional reference; LLM_URL)"]
  end

  ZSH --> CLI
  CLIP --> CLI
  WEB --> AGENT
  AUTO --> AGENT
  CLI --> AGENT
  ENV -.-> CLI
  PERSONA --> AGENT
  PROFILES --> AGENT
  FEATURES --> AGENT
  AUTOCFG --> AUTO

  AGENT --> LLM
  AGENT --> MEM
  AGENT --> SESSION
  AGENT --> SKILLS
  AGENT --> PACK
  AGENT --> SANDBOX
  PACK --> SANDBOX
  LEARNING --> STATE

  ZSH -->|"mirai llm-server start/stop"| SYSTEMD
  SYSTEMD --> SERVE
  SERVE --> PROFILE
  SERVE --> STRATA
  STRATA --> MODELS
  STRATA --> STRATADIR
  LLM -->|"HTTP /v1/chat/completions"| STRATA
  LLM -.->|"if LLM_URL changes"| LLAMA
  LLM --> SEARX
  LLM -.->|"test / reference"| REMOTE
  GPUWATCH -.-> STRATA

  MEM --> STATE
  SESSION --> STATE
  PACK --> REFPACK
  EVAL --> AGENT
  EVAL --> RUNS
  LEARNING --> RUNS
```

## What is where

| Layer | Path | Role |
|---|---|---|
| Command | `~/.zshrc` → `mirai()` | Loads `env.sh`, runs `.venv/bin/mirai`; context is chosen per mode |
| Command | [pyproject.toml](/data/llm/repo/pyproject.toml) | `mirai = mirai.cli:main` |
| CLI | [orchestrator/mirai/cli.py](/data/llm/repo/orchestrator/mirai/cli.py) | `mirai ask/chat/mem/fb/scan/...`; `--image`, `--screenshot` |
| Main engine | [tools/serve.sh](/data/llm/repo/tools/serve.sh) | `strata serve --profile $STRATA_PROFILE` (default 96K); vision on |
| Fallback engine | [tools/serve-llama.sh](/data/llm/repo/tools/serve-llama.sh) | Old llama.cpp server; run with matching `LLM_CTX` |
| Strata environment | `/data/llm/strata/env.sh` | Strata binary, data dir, port; profile controls context |
| Strata profiles | `/data/llm/strata/state/strata/launch/ud-q4_k_xl-{64k,96k,128k}.json` | Model paths, `--max-context`, vision, port |
| Model | `/data/llm/models/qwen4-35b-a3b/UD-Q4_K_XL/` | Two Unsloth GGUF shards + `mmproj-BF16.gguf` symlink |
| Model | `/data/llm/models/qwen4-35b-a3b/engram/` | Q8_0 n-gram table for the llama.cpp fallback |
| Model | `/data/llm/models/qwen4-35b-a3b/prepared/` | Strata's `trunk40.gguf` + expert profile (rebuildable, ~23 GB) |
| Core | [core/agent.py](/data/llm/repo/orchestrator/mirai/core/agent.py) | Turn loop, tools, hard checks, compaction, image/budget guards |
| LLM | [core/llm.py](/data/llm/repo/orchestrator/mirai/core/llm.py) | `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`; OpenAI-compatible calls |
| Memory | [core/memory.py](/data/llm/repo/orchestrator/mirai/core/memory.py) | `state/memory.sqlite`; FTS5, scopes, `self`/`about`/`sensitive` |
| Sessions | [core/session.py](/data/llm/repo/orchestrator/mirai/core/session.py) | `state/sessions/`, `state/slots/`, `--resume` |
| Pack | [packs/re/](/data/llm/repo/orchestrator/mirai/packs/re/__init__.py) | RE tools, triage, verification, refpack |
| Sandbox | [core/sandbox.py](/data/llm/repo/orchestrator/mirai/core/sandbox.py) | bwrap + cgroup + seccomp; T0–T3 |
| Learning | [learning/data.py](/data/llm/repo/orchestrator/mirai/learning/data.py) | `state/feedback.jsonl`, `state/star/`, `state/trajectories-clean/` |
| Eval | [eval/run.py](/data/llm/repo/eval/run.py) | `eval/*.jsonl`; target engine via `LLM_URL` |
| Config | `config/persona.md`, `config/profiles.toml`, `config/features*.toml`, `config/autonomy.toml` | Character, compensation profile, switches, autonomy |
| Service | `mirai llm-server start|stop|status [--context ...]` → systemd → `tools/serve.sh` | Main engine lifecycle |

## One question, end to end

1. `mirai ask "..."` → `mirai.cli:main` → `Agent`.
2. `Agent` builds the system prompt: persona (`Mirai`) + mode + pack + skill index. The prefix is stable.
3. If needed, `memory.recall` selects notes and appends them to the user message.
4. `LLM` → `http://127.0.0.1:8080/v1/chat/completions` → Strata → Qwen4-35B-A3B.
5. If the model calls a tool, `packs/re` + sandbox run it; the result goes back into the loop.
6. After the answer, `packs/re` verifiers and `core/agent` checks run; an objection gets one repair turn.
7. `memory.record_turn` writes the summary/note; the CLI stores the trajectory in `state/trajectories/`.

## Notes

- **Main engine is Strata at 96K by default; 128K for lock-in/RE.** The llama.cpp code is kept as
  `tools/serve-llama.sh`. The active Strata profile sets the server ceiling; `Agent` caps its
  working context to that ceiling.
- **Per-mode working context:** lock-in uses 128K; companion uses 96K (override with
  `MIRAI_COMPANION_CTX=65536` if needed). The server profile can be started at 64K/96K/128K
  with `mirai llm-server start --context ...`.
- **Sessions:** text sessions resume from `state/sessions/`. The optional KV snapshot path is
  llama.cpp-specific (`/slots`); it is disabled for the Strata profile.
- **Vision:** Strata runs the vision encoder on CPU (`vision.gpu: false`); llama.cpp loads `mmproj`
  automatically and can disable it with `LLM_MMPROJ=none`.
- **Command is `mirai`.** The old `starfruit` shell function is gone; the Python package is now also
  `mirai`. `MIRAI_*` environment variables are primary; `STARFRUIT_*` and `ASISTAN_*` remain as
  read fallbacks for old machine-local scripts.
- **Model changes, data stays:** memory, trajectories, feedback and STaR data are model-independent;
  retraining a new base on the same data is handled by `learning/`.
