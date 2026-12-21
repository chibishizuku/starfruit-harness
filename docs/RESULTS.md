# Results, hardware and limits

Snapshot: 2026-12-21. The target is a personal laptop; published numbers are model + harness
together, not a model benchmark.

## Evaluation

Development set: 67 published questions with computed answers. Held-out: 43 questions from the
same generators with a different seed and new traps, not used while tuning.

| model | harness profile | dev (67) | held-out (43) |
|---|---|---:|---:|
| Qwen3.5-9B (first PoC) | small-model fixes on | 65 | |
| Qwen4-35B-A3B | small-model fixes on | 64 | |
| Qwen4-35B-A3B | all fixes off | 63 | |
| Qwen4-35B-A3B | `qwen4`: 3 of 9 fixes kept (default) | | 43 |

Reading the numbers:

- They measure the harness and model together. For assembly, shellcode and PE questions the
  harness runs the emulator or parser first; a high score mainly shows the pipeline works and
  the model does not override it.
- Every number is a single run. With this many questions one question is about 1.5 points.
- Conceptual questions (the riskiest part for learning) have no published result yet.
- The hard set (`eval/hard.jsonl`, 14 questions, run with `--set hard`) is **14/14**; its
  questions are not answered by the pre-analysis.
- Error injection (`eval/inject.py`): 84/84 caught and 0/75 false alarms on the five answer
  templates after fixes; with the real model in the repair turn, 83/84 ended on the right
  answer. The set was used to make the fixes, so it is optimistic.
- The same hard set through OpenCode was also 14/14, about 9x slower (309 s vs 34 s per question
  in one comparison).
- A small smoke test on 2026-12-21, same harness/profile/question set (5 hard questions, 32K,
  thinking on): Strata 5/5 at 9 s average; llama.cpp 5/5 at 16 s average. This is a smoke test,
  not a benchmark verdict.

The detailed eval rules and sets are in [../eval/README.md](/data/llm/repo/eval/README.md) and
[../eval/NOTES.tr.md](/data/llm/repo/eval/NOTES.tr.md).

## Hardware

| | |
|---|---|
| machine | Acer Nitro ANV15-41 laptop |
| CPU | AMD Ryzen 7 7735HS (8 cores / 16 threads) |
| GPU | NVIDIA GeForce RTX 4060 Laptop, 8 GB |
| RAM | 32 GB |
| storage | NVMe SSD (the n-gram table is read on demand) |
| OS | Arch Linux |
| model | Qwen4-35B-A3B (MoE, 3B active), Unsloth UD-Q4_K_XL |
| main engine | Strata 0.2.36 / `strata-q4-lite` 0.1.84, 96K default / 128K RE profiles, vision on CPU |

### Context profile memory (2026-12-21, one loaded instance)

| server context | VRAM used | RAM used | swap used |
|---|---:|---:|---:|
| 64K | 7271 MiB | 29 GiB | 5.4 GiB |
| 96K | 7269 MiB | 28 GiB | 7.0 GiB |
| 128K | 7271 MiB | 28 GiB | 7.9 GiB |

The VRAM is the model itself, not the context: all three profiles sit at ~7.27 GB of the
8 GB card. A lower context profile helps the RAM/swap side somewhat, not VRAM. The harness's
96K companion limit is a working-window limit; it does not lower the loaded model's VRAM.
Starting the server with `--context 96k` also leaves VRAM essentially unchanged.

What changes with better hardware:

| | now (laptop, 8 GB VRAM) | later (server / Mac Studio) |
|---|---|---|
| LoRA training | data collected; 35B does not fit for training | train locally; dev-set gate and rollback |
| model | Qwen4-35B-A3B, experts in RAM, 96K/128K profiles | larger model, chosen by the same sets |
| Windows headers | mingw-w64 rewrite | real Windows SDK headers |
| "tested on real Windows" tier | none | Windows VM with snapshots |
| the model's own machine | sandboxed home on the same laptop | microVM or separate PC on its own VLAN |

## Known limits

- Conceptual claims are labelled as guesses; nothing verifies them yet.
- A check can be written by the same model that wrote the answer when the emulator/compiler
  cannot decide; those labels carry a `?`.
- The sandbox is Linux-only (bubblewrap + systemd + a seccomp denylist). It is for the model's
  own code, not for running malware; real samples belong in a separate VM.
- The published scores are close to the ceiling, so they no longer separate harness variants
  well.
- Everything has been run on one machine with one model.
- At 64K/96K/128K the loaded model uses about 7.3 GB of 8 GB VRAM and nearly all 32 GB
  RAM/swap. The context profile changes RAM/swap pressure a little, not VRAM. Lower the
  server context if RAM/swap pressure is the problem; a smaller model/quant is needed for
  VRAM headroom.
