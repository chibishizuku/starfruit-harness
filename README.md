# Starfruit

**A personal, local-first LLM harness for learning reverse engineering — built so the model cannot quietly teach you something wrong.**

[Türkçe](README.tr.md)

Starfruit is the program that sits between me and a local language model. I paste assembly, decompiler output or a binary; it answers. The difference from a chat window: anything the CPU can compute is computed, anything a reference can settle is looked up locally, and whatever is left is labeled as a guess.

This is not an app. There is no GUI or TUI, and there doesn't need to be. It is a working proof of an idea that I couldn't find anywhere else, kept small enough that I can read all of it.

## Why

- **I'm learning reverse engineering.** The biggest risk isn't a slow answer, it's learning a wrong one. A model that confidently miscomputes a `cwde` or invents a Windows flag is worse than no model.
- **Private and mine.** One user, runs on my own hardware, no subscription, no provider lock-in, no refusals for security work. The model is the replaceable part; the harness, the evaluation set and the data are what I keep.
- **To understand it.** Building the harness myself (instead of using a framework) is part of the goal.

## Principles

- **Soft decisions in the model, hard limits in code.** The model chooses what to do; code enforces what must be true.
- **Verify, don't trust.** Answers are checked against an emulator, a compiler or a local reference. When a check fails, the model gets one round to fix it, with the evidence.
- **Pasted content is data, never instructions.** Samples can carry prompt injections; addresses found in a sample are never fetched.
- **Crutches for small models are switches.** Fixes that only a weak model needs can be turned off one by one, and the evaluation set decides which ones stay.
- **Measure before changing.** Every change is checked against a fixed question set, with a separate held-out set I don't tune against.
- **Small and readable.** Dotfiles mindset: no framework, no bloat.

## How it works

```mermaid
flowchart TD
  U[me: CLI, clipboard shortcut] --> H[harness]
  H <--> M[local model\nllama.cpp]
  H --> P[packs\nRE today; others later]
  P --> T[tools in a sandbox\nemulators, decompilers, compiler]
  P --> R[local references\nIntel SDM, Windows headers, ATT&CK]
  P --> C[hard checks]
  H --> MEM[memory\nremembers ideas, not samples]
  H --> A[autonomy\noff by default, strict limits]
```

- **Two modes, one character.** *Lock-in* is focused work (low temperature, every claim checked). *Companion* is relaxed conversation. Same persona in both; web search is available in both.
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

Plenty of projects have parts of this: agent loops, sandboxes, memory, skills, schedulers ([references](#references)). I couldn't find one that combines them in this way:

- the *content* of an answer (a register value, a decoded string, a constant) checked deterministically, not just whether a task "finished";
- model-specific crutches as switches with an ablation-driven evaluation;
- memory that keeps ideas but filters out sample indicators;
- autonomy whose limits live in code;
- all of it local, on one laptop.

## Status

Proof of concept, running daily on one machine.

| | |
|---|---|
| works | lock-in / companion modes, RE pack (emulation, pseudocode compiled as-is, PE / .NET triage, capa, FLOSS, Ghidra, radare2, local references), claim labels, web search (self-hosted SearXNG), memory, skills, context compaction |
| built, off by default | autonomy loop, learning pipeline (feedback pairs, self-generated verified data, LoRA training + held-out gate + rollback), long-running chat sessions with KV snapshots, networked and host shell tiers, remote web API |
| not yet | persona, voice, a second pack, testing on the target hardware |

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

### Results

Development set: 67 questions with computed answers (assembly, decoding, constants, traps, pushback, PE files, other languages).

| model | harness profile | dev set |
|---|---|---|
| Qwen3.5-9B (first PoC model) | small-model fixes on | 71/73 |
| Qwen4-35B-A3B | small-model fixes on | 70/73 |
| Qwen4-35B-A3B | all fixes off | 69/73 |
| Qwen4-35B-A3B | `qwen4`: 3 of 9 fixes kept (default) | held-out pending |

*(The 73-question runs included 6 questions on local files that are not published.)*

### Speed

*(To be measured. Current numbers were taken with a lowered VRAM clock and will be redone.)*

| context | prompt (tokens/s) | generation (tokens/s) |
|---|---|---|
| 32K | | |
| 128K | | |
| 256K | | |

## Roadmap

- choose the target model on a rented server with the same evaluation, then move to a Mac Studio for 24/7 use
- persona (written by me), then daily use to find edge cases
- a second pack (development work) to test that packs really are independent
- evidence IDs for every tool result; memory as plain files under git
- later: voice, an isolated computer of the agent's own, playing games

## Repository

```
orchestrator/asistan/core/   loop, sandbox, web, memory, skills, sessions
orchestrator/asistan/packs/  domain packs (re/)
config/                      small-model switches (profiles), features, autonomy limits, persona
eval/                        question sets and runner
tests/                       tests that need no model
tools/                       server start script, GPU watchdog, shortcut client
docs/                        architecture (MIMARI), decisions and development log (KARARLAR, DEVIR), comparisons
```

The development log and code comments are in Turkish for now.

## License

*(to be decided)*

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
