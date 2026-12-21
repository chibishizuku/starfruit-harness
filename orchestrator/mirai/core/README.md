# Core

The core does not know what a PE file is. It knows how to run a model, call tools through
permission levels, keep state and enforce checks.

| File | Responsibility |
|---|---|
| [agent.py](/data/llm/repo/orchestrator/mirai/core/agent.py) | turn loop, modes, prompt assembly, compaction, tool loop, image/budget guards |
| [llm.py](/data/llm/repo/orchestrator/mirai/core/llm.py) | OpenAI-compatible `/v1/chat/completions` client; `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`; `ContextBudgetError` |
| [memory.py](/data/llm/repo/orchestrator/mirai/core/memory.py) | SQLite + FTS5; scopes `about`, `self`, `sensitive`, `re`, `general`; forget reaches derived data |
| [session.py](/data/llm/repo/orchestrator/mirai/core/session.py) | chat session files, `--resume`, optional KV snapshots (llama.cpp only; off with Strata) |
| [tools.py](/data/llm/repo/orchestrator/mirai/core/tools.py) | tool definitions and dispatch; T0–T3 boundaries; pre/post execute hooks |
| [sandbox.py](/data/llm/repo/orchestrator/mirai/core/sandbox.py) | bubblewrap + cgroup isolation for T0/T1; host namespaces are separate |
| [seccomp.py](/data/llm/repo/orchestrator/mirai/core/seccomp.py) | seccomp denylist for the sandbox |
| [web.py](/data/llm/repo/orchestrator/mirai/core/web.py) | SearXNG search and guarded GET fetches (private addresses, redirects, DNS rebinding) |
| [framing.py](/data/llm/repo/orchestrator/mirai/core/framing.py) | neutralises harness tags inside untrusted tool output |
| [sanitize.py](/data/llm/repo/orchestrator/mirai/core/sanitize.py) | removes indicators from trajectories before learning data |
| [skills.py](/data/llm/repo/orchestrator/mirai/core/skills.py) | skills loaded on demand; drafts require approval |
| [pack.py](/data/llm/repo/orchestrator/mirai/core/pack.py) | the small interface every domain pack implements |

Data and model are separate: the same core runs against Strata (default), the llama.cpp
fallback, or an OpenAI-compatible remote model for evaluation.
