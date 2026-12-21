# Starfruit

**A personal, local-first LLM harness for learning reverse engineering: an experiment in making it harder for a model to quietly teach you something wrong.**

Starfruit is the program that sits between me and a local language model. I paste assembly, decompiler output or a binary; it answers. The difference from a chat window: anything the CPU can compute is computed, anything a reference can settle is looked up locally, and whatever is left is labeled as a guess.

This is not an app. There is no GUI or TUI, and there doesn't need to be. It is an experiment: a working version of an idea I didn't find in the projects I looked at, kept small enough that all of it can be read.

## Why

- **More trustworthy reverse engineering.** I'm learning reverse engineering. The biggest risk isn't a slow answer, it's learning a wrong one: a model that confidently miscomputes a `cwde` or invents a Windows flag is worse than no model.
- **Architecture first, for the companion side too.** Many open-source assistant and companion projects I looked at stack features on a prompt and a model with little attention to architecture: nothing enforced in code, nothing measured, everything tied to one model. I wanted to test whether building it the other way around makes a better companion as well. A companion that is confidently wrong can't be trusted the moment something serious comes up, so the same rules about accuracy apply there; only the tone changes.
- **To understand it.** Building the harness myself (instead of using a framework) is part of the goal.

## Principles

- **Soft decisions in the model, hard limits in code.** The model chooses what to do; code enforces what must be true.
- **Verify, don't trust.** Where it can be, an answer is checked against an emulator, a compiler or a local reference; when a check fails, the model gets one round to fix it, with the evidence. Conceptual claims (what a routine is for, whether a file is malicious) can't be checked this way and are labeled as guesses.
- **Crutches for small models are switches.** Fixes that only a weak model needs can be turned off one by one, and the evaluation set decides which ones stay.
- **Measure before changing.** Changes to how the model is prompted or checked are measured on a fixed question set, with a separate held-out set I don't tune against.
- **Small and readable.** Dotfiles mindset: no framework, no bloat.

## How it works

```mermaid
flowchart TD
  U[me: CLI, clipboard shortcut] --> H[harness]
  H <--> M[local model\nStrata]
  H --> P[packs\nRE today; others later]
  P --> T[tools in a sandbox\nemulators, decompilers, compiler]
  P --> R[local references\nIntel SDM, Windows headers, ATT&CK]
  P --> C[hard checks]
  H --> MEM[memory\nremembers ideas, not samples]
  H --> A[autonomy\noff by default, strict limits]
```

- **Two modes, one character.** *Lock-in* is focused work (low temperature, every claim checked). *Companion* is relaxed conversation. Same persona in both; web search is available in both.
  The order matters: lock-in is where facts get settled, and it is the reason the project exists. Companion is where they get talked about, connected to everyday things, or questioned. It is also where the character lives (curiosity, its own slowly formed preferences, later a group chat), but it never becomes a source: nothing said there is written back as a fact for lock-in, and an analogy has to say where it stops holding. Accuracy is measured with and without the persona, so the character can't quietly cost correctness.
- **Packs.** Everything domain-specific lives in a pack: tools, procedures (skills), hard checks and evaluation questions. Reverse engineering is the first pack; adding a new domain shouldn't touch the core.
- **Memory.** In work mode only a one-line note about the *concept* is kept ("looked at a lock-free CAS loop"), never code or indicators from a sample. Relaxed conversations fade into daily summaries. "Forget" also removes everything derived from what was forgotten.
- **Autonomy.** The model can wake on its own to think, research or send a rare message. Quiet hours, message limits and "don't run while I'm busy" are enforced in code.

A single question, roughly:

```mermaid
flowchart LR
  Q[question + paste] --> PRE[harness runs the right tool first\nemulate asm, compile pseudocode, triage a PE]
  PRE --> L[model answers, may call tools]
  L --> CHK{does the answer match\nthe tool / the source?}
  CHK -- no --> FIX[model sees the evidence,\ncorrects once]
  FIX --> CHK
  CHK -- yes --> LAB[claims labeled:\nverified, sourced, contradicted, guess]
```

## What's different

Plenty of projects have parts of this: agent loops, sandboxes, memory, skills, schedulers ([references](#references)). Among the ones I reviewed, I didn't find one that combines them in this way:

- the *content* of an answer (a register value, a decoded string, a constant) checked deterministically, not just whether a task "finished";
- model-specific crutches as switches with an ablation-driven evaluation;
- memory that keeps ideas but filters out sample indicators;
- autonomy whose limits live in code;
- all of it local, on one laptop.

## Why it's built this way

Home "Jarvis" projects tend to fall into the same traps. Each design choice here is an answer to one of them:

| trap | here |
|---|---|
| putting every rule in the prompt and hoping the model follows it | rules that matter are enforced in code; the prompt only guides |
| trusting the model's answer | computable claims are computed, references are looked up, the rest is labeled a guess |
| no measurement, so "it feels smarter" | a fixed question set plus a held-out set; crutches are tested by turning them off (single runs so far) |
| welding the system to one model | small-model fixes are switches; switching models took a day and the numbers showed what was still needed |
| dumping everything into context and memory | memory keeps one-line ideas, filters sample indicators, and "forget" reaches derived data |
| unbounded autonomy that chases engagement | quiet hours, message limits and "wait while I'm busy" live in code |
| avatar and voice before function | function first; voice and embodiment are later, optional |
| a framework too big to understand | about 7,000 lines, meant to be read end to end |

## Status

**v0.** Proof of concept, running on one machine.

| | |
|---|---|
| works | lock-in / companion modes, RE pack (emulation, pseudocode compiled as-is, PE / .NET triage, capa, FLOSS, Ghidra, radare2, local references), claim labels, web search (self-hosted SearXNG), memory, skills, context compaction |
| built, off by default | autonomy loop, learning pipeline (feedback pairs, self-generated verified data, LoRA training + eval gate on the dev set + rollback), long-running chat sessions with KV snapshots, networked and host shell tiers, remote web API |
| private | persona (a first version exists; it is personal, so it stays out of the repo: `config/persona.example.md` is the template) |
| not yet | voice, a second pack, testing on the target hardware |

### Tests

- **Model-free tests** (`pytest tests`, no GPU): 161, all passing. The sandbox, emulator, reference pack and SQLite are real; only the model is faked. They cover the hard checks, the claim labels (including deliberately wrong claims), memory and "forget", sandbox isolation (network tiers, seccomp, source view), web fetching (private addresses, DNS rebinding, redirects to sample addresses, tag injection) and the eval graders.
- **Evaluation sets** (with the model): dev, held-out, hard, conceptual, companion, persona and "the user is right". Results below.

### Recently done (2026-12-06)

- full review of code, notes and docs; fixes: published defaults vs. machine-local feature switches (`config/features.local.toml`), redirects could reach addresses from the sample, data could imitate the harness's own tags (`</untrusted>`, `<harness_check>`), checks from an earlier question leaking into a later one in long chats, RE-specific prompts moved out of the core into the pack
- seccomp filter for the sandbox
- hard evaluation set and an OpenCode runner (same model, same questions, same grader)
- CLI command is `mirai`, with full `--help`

### To-do

- [x] run the hard set: 14/14 with this harness (answers read by hand: "it depends on ECX" with the right expression; misleading comments ignored)
- [x] the same set through OpenCode: also 14/14, but about 9x slower (309 s vs 34 s per question: without an emulator it simulates the assembly in Python itself). Same accuracy here; the difference is the RE tools, not the architecture
- [x] error injection with the model in the repair turn (`eval/inject.py --model`): 84/84 caught, 0/75 false alarms (on the five answer templates the detector was then fixed for, so this is template coverage, not a real-world catch rate), and after the alarm the model came back to the right answer in 83/84. The one it didn't: it insisted `cwde` turns 0x6BBA into 0xFFFF6BBA (bit 15 is 0, so it doesn't) and called the emulator wrong; the harness can't stop that, but it appends a visible warning to the answer instead of letting it pass silently
- [ ] three-way comparison: OpenCode, OpenCode with our tools over MCP, this harness (needs an MCP server for the RE tools). Without it, the OpenCode comparison only measures "with RE tools vs. without"
- [x] re-run dev after this round of changes: 71/73, every value correct; the two misses were English questions answered in Turkish. Not caused by this round: with 3 repeats it happens with the persona off too. The `answer_language_hint` compensation had been turned off for Qwen4 after one clean run; with repeats it drifts in 2/6, with the hint on 0/6, so it is back on. The same repeats showed the Japanese rewrite never working: asked to "rewrite in Japanese" at the end of the full chat, the model repeated its English answer word for word. The rewrite is now a separate, context-free translation request, and a failed rewrite is noted instead of passing silently. With both fixes, lang ×3: 12/12 (the Japanese rewrite fired 4 times and worked every time)
- [ ] lesson from the above: decide on a compensation from repeated runs (`--repeat 3`), not from one run
- [ ] conceptual questions: I read them and write the reference answers myself
- [ ] known gap: a follow-up question *without* a new paste is still compared against the previous paste's emulation (needed for pushback turns; there is no deterministic way yet to tell an unrelated follow-up from a pushback)
- [ ] citation checker for companion: when the model writes "X [URL]", the harness opens the page and checks that X is there (today there is only a "cite your source" rule, nothing checks it)
- [ ] persona in daily use; weekly identity-drift run
- [ ] a second pack (development work) to prove packs are independent
- [ ] better hardware: see below

### Known limits

- Conceptual claims are only labeled as guesses; nothing verifies them yet.
- When the emulator or compiler can't decide a claim, the check code is written by the same model that wrote the answer, so their mistakes can be correlated. Those labels carry a `?`.
- The sandbox (bubblewrap + systemd + a seccomp denylist) is Linux-only. The seccomp filter blocks nested namespaces, mount, ptrace, bpf, io_uring and similar kernel surface; it is a denylist, not an allowlist. The sandbox is meant for the model's own code, not for running malware; real samples belong in a separate VM.
- The published scores are close to the ceiling, so they no longer separate harness variants well. A harder set (below) measures what the pipeline does *not* hand to the model.
- Everything has been run on one machine with one model.

### Hardware

| | |
|---|---|
| machine | Acer Nitro ANV15-41 laptop |
| CPU | AMD Ryzen 7 7735HS (8 cores / 16 threads) |
| GPU | NVIDIA GeForce RTX 4060 Laptop, 8 GB |
| RAM | 32 GB |
| storage | NVMe SSD (model's n-gram table is read from disk on demand) |
| OS | Arch Linux |
| model | Qwen4-35B-A3B (MoE, 3B active), Unsloth UD-Q4_K_XL; experts mostly in RAM |

What changes with better hardware (the code is ready unless noted; I turn things on in `config/features.local.toml` when the machine can handle them):

| | now (laptop, 8 GB VRAM) | later (server / Mac Studio) |
|---|---|---|
| LoRA training (STaR, feedback pairs) | data is collected and checked (`learn train --dry-run`); a 35B model doesn't fit for training | train locally, dev-set gate + rollback (held-out only for the final decision) |
| model | Qwen4-35B-A3B, experts in RAM, 32K-256K context | larger model, chosen by the same evaluation sets |
| Windows headers | mingw-w64 rewrite | real Windows SDK headers (not built yet) |
| "tested on real Windows" source tier | none | a Windows VM with snapshots for small test programs (not built yet) |
| the model's own machine | sandboxed home on the same laptop | microVM or separate PC on its own VLAN (not built yet) |
| speed numbers | not published (lowered VRAM clock) | measured |

### Results

Development set: 67 published questions with computed answers (assembly, decoding, constants, traps, pushback, PE files, other languages). Held-out set: 43 questions from the same generators with a different seed and new traps, not looked at while tuning.

| model | harness profile | dev (67) | held-out (43) |
|---|---|---|---|
| Qwen3.5-9B (first PoC model) | small-model fixes on | 65 | |
| Qwen4-35B-A3B | small-model fixes on | 64 | |
| Qwen4-35B-A3B | all fixes off | 63 | |
| Qwen4-35B-A3B | `qwen4`: 3 of 9 fixes kept (default) | | 43 |

How to read this:

- These numbers measure **the harness and the model together**, not the model alone. For assembly, shellcode and PE questions the harness runs the emulator or the parser first and shows the result to the model; a high score mainly shows that this pipeline works and that the model doesn't override it.
- Every number is a **single run**; with this many questions one question is about 1.5 points, so small differences are noise.
- **Conceptual questions** (the riskiest part for learning) are not in these sets yet. A small hand-checked set exists but has no published result.
- **Error injection** (`eval/inject.py`): a good model rarely gets these sets wrong, so the hard checks never fire and the scores say nothing about them. Here the model's first answer is replaced by a deliberately wrong one (off by one, one bit, byte order, skipped last instruction, sign extension; written as a `Sonuç:` line, a sentence, `1234h` or decimal) and the rest is real. The first run caught 29/84: snippets with `call`/`ret` had no pre-analysis, and `h`-suffixed, decimal and sentence-form values were not read. After the fixes: 84/84 caught, 0/75 false alarms; with the real model in the repair turn, 83/84 ended on the right answer (the last one keeps a visible harness warning). That set was used to make the fixes, so it is optimistic: it shows the five answer templates are read, not how often real wrong answers are caught (that needs real wrong answers, collected from use). On 235 earlier *real* correct answers there were 2 alarms: one was a real catch (a wrong intermediate value in the explanation), the other a known limit (the model mentions a "value before the add"; a regex can't tell that apart).
- **Hard set** (`eval/hard.jsonl`, 14 questions, new seed, nothing tuned on it; run it with `--set hard`; 14/14): assembly with an in-snippet `call`/`ret` (no pre-analysis: the model has to run the emulator itself), code that depends on an input missing from the paste (the right answer is "it depends on ECX", not the number the emulator gives for a zero input), and pastes whose comment claims a wrong result.
- Questions on local files (e.g. commercial software) are not published.

### Speed

Not published yet: the current numbers were taken with a lowered VRAM clock and will be redone on the next hardware.

## Where it's going

Near term:

- persona (written by me), then daily use to find edge cases
- run the learning loop and the autonomy loop for real and measure whether they help
- a second pack (development work) to prove that packs are really independent
- compare against a general harness (OpenCode) with the same model, the same questions and the same grader (`eval/opencode_run.py`, ready; not run yet)

Longer term, and not the focus (the RE pack comes first): toward a general assistant. The model is the biggest lever; the harness can make it use what it knows, catch its mistakes, and give it tools, knowledge and time:

- **verification beyond RE:** tests for code, solvers for math, a citation checker that opens the cited page and confirms the claim is there, and best-of-n wherever a verifier exists
- **visual input:** screenshots, documents, diagrams (the model already reads images)
- **general tools:** file editing, search, documents, a real browser; an MCP client to reuse existing tools instead of rewriting them
- **long tasks:** planning, sub-agents with fresh context, background jobs
- **thinking by difficulty:** low effort for easy questions, more for hard or uncertain ones
- **memory and personal knowledge:** semantic retrieval, long-term facts and goals, my own notes
- **a general evaluation set:** research, multi-step reasoning, code, multiple languages
- **a fast layer** (a small policy or a V-JEPA-style world model) for reflex tasks like games and screen control: the language model sets the intent, the fast layer acts, a deterministic judge checks the result

What must not change: crutches stay switches, the sandbox and permission tiers stay, data is never instructions, and new features go into packs so the core stays small.

Questions I hope it helps answer along the way (side goals, not promises; it won't settle whether a model "really understands"):

- How much of a character comes from the prompt, and how much from the weights?
- How much does memory create a sense of continuity, and how much does the model invent when memory is empty?
- Does a self-training loop teach skills, or only memorization?
- With the same model, how much does the harness change the result?
- Given its own harness code, how well can the model explain its own behavior?

## Setup

*Rough notes, not a polished installer. Linux only.*

Needs: Python 3.12 + [uv](https://docs.astral.sh/uv/), [bubblewrap](https://github.com/containers/bubblewrap), systemd (user session), gcc, an inference engine (Strata by default; a [llama.cpp](https://github.com/ggml-org/llama.cpp) build is the fallback), and a GGUF model. Optional: Ghidra (`/opt/ghidra`), radare2, a local [SearXNG](https://github.com/searxng/searxng) for web search.

```sh
uv sync                                          # harness + sandbox libraries into .venv
.venv/bin/python -I -m asistan.packs.re.refpack build   # local references, see below
tools/serve.sh                                   # Strata; 128K profile (tools/serve-llama.sh is the fallback)
.venv/bin/mirai ask "what does this do?" < snippet.asm
.venv/bin/python -I -m pytest -q tests           # no model needed (needs bubblewrap and the refpack)
```

The reference pack is built from sources you download yourself into `$STARFRUIT_REFPACK/src/`: `phnt/` ([phnt](https://github.com/winsiderss/phnt)), `mingw-w64/` ([mingw-w64](https://www.mingw-w64.org) source, headers under `mingw-w64-headers/include`), `x86doc/` ([x86doc](https://github.com/HJLebbink/x86doc), Intel SDM as HTML), `capa-rules/` and `capa-sigs/` ([capa](https://github.com/mandiant/capa)), `attack/enterprise-attack.json` ([ATT&CK STIX](https://github.com/mitre-attack/attack-stix-data)).

The persona lives in `config/persona.md`, which is not tracked; copy `config/persona.example.md` to start one.

Everything in `config/features.toml` is off by default. To turn something on for one machine, put the override in `config/features.local.toml` (not tracked), e.g. `[t2]` and `enabled = true` under it; `mirai features` shows the result.

Paths default to `/data/llm/...` and can be changed with environment variables: `STARFRUIT_STATE`, `STARFRUIT_REFPACK`, `STARFRUIT_RUNS`, `STARFRUIT_PY_HOME`, `STARFRUIT_SEARX`, `STARFRUIT_WINE_DIR`, `LLM_URL`, `LLM_MODEL`, `LLM_CTX`. Without the reference pack the RE pack still runs, but nothing can be looked up.

## Repository

```
orchestrator/asistan/core/   loop, sandbox, web, memory, skills, sessions
orchestrator/asistan/packs/  domain packs (re/)
config/                      small-model switches (profiles), features, autonomy limits, persona
eval/                        question sets and runner
tests/                       tests that need no model
tools/                       server start script, GPU watchdog, shortcut client
docs/                        architecture, decisions and development log, comparisons
```

The development log and code comments are in Turkish for now.

## How this was built

Starfruit was built with AI assistance. Most of the code, tests and documentation were written by Claude under my direction: the goals, the architecture, the decisions and the review are mine. Changes were checked with the test suite and, for anything that affects the model's answers, with the evaluation sets above.

## License

[AGPL-3.0](LICENSE).

## References

**Ideas taken from other harnesses.** Ideas only, no code copied.

- [OpenClaw](https://github.com/openclaw/openclaw): memory provenance, so "forget" reaches derived summaries
- [OpenCode](https://github.com/anomalyco/opencode): structured compaction summary, measured vs. estimated tokens, denying a command with a correction
- [OpenJarvis](https://github.com/open-jarvis/OpenJarvis): per-category regression gate for learning
- [REA](https://github.com/morluto/rea): coverage lines ("not found" ≠ "not looked at"), evidence records, list of RE tools
- [Odysseus](https://github.com/odysseus-dev/odysseus): evidence ledger for completion claims (planned)
- [Letta](https://github.com/letta-ai/letta-code): memory under git, reflection (planned / considered)
- [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent): how small an agent loop can be
- [smolagents](https://github.com/huggingface/smolagents): final-answer checks
- [Agent Zero](https://github.com/agent0ai/agent-zero): agent with its own machine, memory consolidation
- [Agent Skills](https://agentskills.io): skill file format

**Papers.**

- Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024: why checks use outside signals, not self-critique
- Park et al., *Generative Agents*, 2023: memory retrieval by relevance, recency, importance
- Zelikman et al., *STaR: Bootstrapping Reasoning With Reasoning*, 2022: learning from one's own verified attempts
- Lin et al., *Sleep-time Compute*, 2025: using idle time for memory work

**Built on.**

[llama.cpp](https://github.com/ggml-org/llama.cpp) · [Qwen](https://github.com/QwenLM) / [Unsloth](https://github.com/unslothai/unsloth) GGUFs · [Unicorn](https://github.com/unicorn-engine/unicorn) · [Capstone](https://github.com/capstone-engine/capstone) · [Keystone](https://github.com/keystone-engine/keystone) · [speakeasy](https://github.com/mandiant/speakeasy) · [capa](https://github.com/mandiant/capa) · [FLOSS](https://github.com/mandiant/flare-floss) · [Ghidra](https://github.com/NationalSecurityAgency/ghidra) · [radare2](https://github.com/radareorg/radare2) · [pefile](https://github.com/erocarrera/pefile) · [dnfile](https://github.com/malwarefrank/dnfile) · [phnt](https://github.com/winsiderss/phnt) · [mingw-w64](https://www.mingw-w64.org) · [x86doc](https://github.com/HJLebbink/x86doc) (Intel SDM) · [MITRE ATT&CK](https://github.com/mitre-attack/attack-stix-data) · [SearXNG](https://github.com/searxng/searxng) · [bubblewrap](https://github.com/containers/bubblewrap)

Reference data (headers, manuals, rules) is not included in this repository; each keeps its own license.
