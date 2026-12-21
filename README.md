# Mirai Harness

**A personal, local-first LLM harness for learning reverse engineering — and a companion built on the same rules.**

Mirai sits between me and a local model. I paste assembly, decompiler output or a binary; it
answers. Anything the CPU can compute is computed, anything a local reference can settle is
looked up, and whatever is left is labelled as a guess.

It is not an app: no GUI, no TUI, no framework. It is an experiment kept small enough that all
of it can be read, and a place to test a simple claim: a harness that makes answers harder to
get wrong also makes a better companion.

## Why

- **Learning reverse engineering is risky when the teacher is confidently wrong.** A model that
  miscomputes `cwde` or invents a Windows constant is worse than no model. The answer should be
  checked against something outside the model whenever possible.
- **Architecture before features.** Many assistant and companion projects stack behaviour on a
  prompt and a model: nothing enforced in code, nothing measured, everything tied to one model.
  I wanted to see whether the opposite makes a companion that can be trusted when something
  serious comes up.
- **To understand the system.** Building the harness myself, instead of using a framework, is
  part of the goal.

## Principles

- **Soft decisions in the model, hard limits in code.** The model chooses what to do; code
  enforces what must be true.
- **Verify, don't trust.** A claim checked against an emulator, compiler or local reference
  earns a label; an unchecked claim is marked as a guess. A failed check gets one repair turn.
- **Crutches for weak models are switches.** Model-specific fixes are evaluated by turning them
  off, not by believing they help.
- **Measure before changing.** Fixed question sets, a separate held-out set, and ablation.
- **Small and readable.** Dotfiles mindset: no framework, no bloat.

## Architecture

```mermaid
flowchart LR
  user[CLI / clipboard / web] --> agent[core/agent.py]
  agent --> memory[core/memory.py]
  agent --> packs[packs/re]
  packs --> sandbox[sandbox + tools]
  agent --> llm[core/llm.py]
  llm --> strata[Strata<br/>Qwen4-35B-A3B · 96K default / 128K RE]
  packs --> refpack[local references]
  agent --> checks[hard checks + claim labels]
```

The full diagram, the state tree and the file map are in
[docs/ARCHITECTURE.md](/data/llm/repo/docs/ARCHITECTURE.md). In short:

Obsidian canvas: [docs/architecture.canvas](/data/llm/repo/docs/architecture.canvas) —
current architecture plus the proposed next phase.
External comparison: [docs/PRIOR-ART.md](/data/llm/repo/docs/PRIOR-ART.md) — 2026-12-21
arXiv/public-repo scan against Mirai.

- **Two modes, one character.** *Lock-in* is focused work, low temperature and every claim
  checked. *Companion* is relaxed conversation. The persona is the same; accuracy is measured
  with and without it.
- **Packs.** Tools, skills, checks and evaluation questions for a domain live together. Reverse
  engineering is the first pack; a new domain should be a new pack, not a new branch in the core.
- **Memory.** Work mode keeps a one-line concept note, not sample code or indicators. Relaxed
  conversations fade into day summaries. “Forget” also removes what was derived from it.
- **Inference is replaceable.** The main engine is Strata (96K default server; 128K profile
  for lock-in/RE, vision on CPU); `tools/serve-llama.sh` is the fallback. The harness only
  speaks an OpenAI-compatible HTTP API.
- **Autonomy is bounded.** Wake-up, quiet hours, rate limits and “wait while I'm busy” live in
  code and are off by default.

## Status

**v0 — a proof of concept running on one laptop.**

| | |
|---|---|
| works | lock-in / companion, RE pack (emulation, PE/.NET triage, capa, FLOSS, Ghidra, radare2, local references), claim labels, web search, memory, skills, context compaction, image and screenshot input |
| built, off by default | autonomy loop, feedback/STaR/LoRA learning pipeline, KV snapshots (llama.cpp only; off with Strata), T2/T3 shell tiers, remote API |
| private | persona ([config/persona.md](/data/llm/repo/config/persona.md)); the template is public |
| not yet | voice, a second pack, training on the target hardware |

Results, hardware and known limits: [docs/RESULTS.md](/data/llm/repo/docs/RESULTS.md).
Context profiles change the working window and RAM/swap pressure, not the model's ~7.3 GB VRAM.

### To-do

- [ ] write the conceptual evaluation reference answers myself
- [ ] use Mirai for real RE work for a few weeks; turn every failure into an eval question
- [ ] check long-session stability at 96K companion / 128K RE context on the 8 GB laptop
- [x] capability check before image requests (DSH-inspired: read `/v1/models`, refuse images when the server says text-only)
- [x] pre/post tool hooks (DSH-inspired seams in `core/tools.py`)
- [ ] next harness improvement: model-visible request log and/or step-boundary retry
- [ ] richer `mirai chat`: `/image`, `/clip`, `/status` and the `✦` prompt are in; Ctrl+V image interception and custom readline bindings remain
- [ ] optional OCR second opinion (Tesseract/PaddleOCR) when available
- [ ] deterministic pixel checks for color/layout questions
- [ ] second vision model for non-sensitive screenshots
- [ ] image eval set with reference transcriptions
- [ ] self-modification proposals: source stays read-only (`/opt/mirai`); model works on a copy and produces a diff for human review
- [ ] companion citation checker: open the cited page and verify the claim
- [ ] a second pack to prove packs are independent
- [ ] friend beta (text Discord) after single-user stability
- [ ] LoRA once hardware and data are ready
- [ ] better hardware

## Repository map

| Path | Read this for |
|---|---|
| [orchestrator/mirai/](/data/llm/repo/orchestrator/mirai/README.md) | The Python package and its modules |
| [orchestrator/mirai/core/](/data/llm/repo/orchestrator/mirai/core/README.md) | Agent loop, model client, memory, sessions, tools, sandbox |
| [orchestrator/mirai/packs/re/](/data/llm/repo/orchestrator/mirai/packs/re/README.md) | The reverse-engineering pack |
| [orchestrator/mirai/learning/](/data/llm/repo/orchestrator/mirai/learning/README.md) | Feedback, STaR, LoRA data |
| [config/](/data/llm/repo/config/README.md) | Persona, profiles, feature switches, autonomy |
| [eval/](/data/llm/repo/eval/README.md) | Question sets and runners |
| [tests/](/data/llm/repo/tests/README.md) | Model-free tests |
| [tools/](/data/llm/repo/tools/README.md) | Server, watchdog, clipboard and backup scripts |
| [docs/](/data/llm/repo/docs/README.md) | Architecture, results, decisions, comparisons |

## Setup

Linux only; rough notes, not a polished installer. Needs Python 3.12 + [uv](https://docs.astral.sh/uv/),
[bubblewrap](https://github.com/containers/bubblewrap), systemd (user session), gcc, an inference
engine (Strata by default; a [llama.cpp](https://github.com/ggml-org/llama.cpp) build as fallback)
and a GGUF model. Optional: Ghidra (`/opt/ghidra`), radare2, a local
[SearXNG](https://github.com/searxng/searxng).

```sh
uv sync
# or, without uv: pip install -r requirements.txt
.venv/bin/python -I -m mirai.packs.re.refpack build   # local references
mirai llm-server start                                # Strata, 96K default (--context 128k for RE)
.venv/bin/mirai ask "what does this do?" < snippet.asm
.venv/bin/python -I -m pytest -q tests                # no model needed
```

The persona lives in `config/persona.md` (not tracked); copy `config/persona.example.md` to start
one. Feature defaults are in `config/features.toml`; machine-local overrides go in
`config/features.local.toml`.

Paths default to `/data/llm/...` and can be changed with `MIRAI_STATE`, `MIRAI_REFPACK`,
`MIRAI_RUNS`, `MIRAI_PY_HOME`, `MIRAI_SEARX`, `MIRAI_WINE_DIR`, `LLM_URL`, `LLM_MODEL` and
`LLM_CTX`; companion working context is `MIRAI_COMPANION_CTX` (default 98304). `STARFRUIT_*`
and `ASISTAN_*` are still read as old-name fallbacks.

## How this was built

Mirai was built with AI assistance. Claude wrote most of the code, tests and documentation
under my direction. DeepSeek (through DeepSeek Harness) helped with architecture review,
debugging, documentation and the Strata migration. The goals, architecture, decisions and final
review are mine. Changes were checked with the test suite and, where they affect model answers,
with the evaluation sets.

The long-form development log and most code comments are still in Turkish. English entry points
are this README, [docs/ARCHITECTURE.md](/data/llm/repo/docs/ARCHITECTURE.md),
[docs/RESULTS.md](/data/llm/repo/docs/RESULTS.md) and
[docs/DSH-COMPARISON.md](/data/llm/repo/docs/DSH-COMPARISON.md).

## License

[AGPL-3.0](/data/llm/repo/LICENSE).

## References

Papers, projects and the list of tools built on:
[docs/REFERENCES.md](/data/llm/repo/docs/REFERENCES.md). Reference data is not included in this
repository; each source keeps its own license.
