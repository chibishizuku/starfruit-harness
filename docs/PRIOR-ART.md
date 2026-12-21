# Prior art and external comparison

Date: 2026-12-21. This is a final web scan, not an exhaustive survey. arXiv papers and public
repositories are treated as claims from outside this project; none of this code has been
copied, and no external result has been reproduced here.

The older, more detailed Turkish comparison is [OPEN-SOURCE.md](OPEN-SOURCE.md) (2026-12-05).
This page updates it for the current Mirai state and the latest arXiv/harness releases.

## Public harnesses and repositories

| Work | What it is | Relation to Mirai |
|---|---|---|
| [REA](https://github.com/morluto/rea) — Reverse Engineer Anything | MIT. MCP server plus CLI for native binaries, JavaScript/Electron, websites, .NET, Android, firmware and recorded runtime/network activity. Returns evidence, states the limits of what it examined, and can use Hopper/Ghidra/IDA/Kuna, Frida, GDB or Rizin. | Closest on **RE tooling**. It is much broader and is built for coding agents through MCP; it is not a local-model harness with memory, checks, eval and a character. The obvious integration is to use REA as a tool source later. |
| [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) · [paper](https://arxiv.org/abs/2605.17172) | Apache-2.0 local-first personal AI stack from Stanford Hazy Research. Five typed primitives (Intelligence, Engine, Agents, Tools & Memory, Learning); evaluates accuracy, cost and latency; LLM-guided spec search closes the local/cloud gap. | Closest on **local-first optimization**. Our compensation profiles plus ablation eval are a small manual version of its spec search. It is a general research platform, not RE-specific, and has no deterministic RE checks. |
| [Mira Harness](https://github.com/MiraWorkspace/Mira-Harness) · [site](https://miraworkspace.github.io/) | MIT Electron desktop workbench: local-first files/terminal/browser/computer tools, multi-provider models, approvals, subagents, plugins/MCP, Skills/Hooks, workflows, optional LAN access. | Different product scope (desktop UI and general work), but useful for approval/Session/UI patterns. The similar name is now a real discovery problem. |
| [OpenClaw](https://github.com/openclaw/openclaw), [Agent Zero](https://github.com/agent0ai/agent-zero), [OpenCode](https://github.com/anomalyco/opencode), [Letta](https://github.com/letta-ai/letta-code), [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent), [smolagents](https://github.com/huggingface/smolagents), [Odysseus](https://github.com/odysseus-dev/odysseus) | The 2026-12-05 scan's main comparisons: provenance/forget, own-machine agents, compaction/permissions, memory under git, small loops, final-answer checks, evidence ledgers. | None is RE-specific and none combines local RE checks with memory scopes, T0–T3 and held-out eval. Parts of their patterns are already in Mirai; see `OPEN-SOURCE.md`. |
| DeepSeek Harness (DSH) | The current agent environment; plugin/profile composition, session log, provider abstraction, capability checks, tool policy and hooks. | Design reference, not an RE peer. Mirai already copied the capability check and pre/post tool hooks; the model-visible request log and step-boundary retry remain candidates. See [DSH-COMPARISON.md](DSH-COMPARISON.md). |

## arXiv: harnesses and verification

| Paper | Claim / contribution | Relation to Mirai |
|---|---|---|
| [Vestrum (2026)](https://arxiv.org/abs/2609.33822) | Improves an existing agent harness component by component from a handful of long raw traces. States failures as recognisable classes and changes the component where the error arose (self-verification, retrieval, decomposition, memory). Reports gains on Claude Code/Terminal-Bench, a slide-analysis task and memory systems. Notes that late auditors that re-examined every finished answer repaired fewer correct answers than they broke. | The closest work to Mirai's **compensation profiles + eval**. Mirai is manual and model-specific; Vestrum learns from long episodes. Its warning against late auditing matches our preference for early, deterministic checks. A human-reviewed self-modification loop is the natural middle ground. |
| [Rethinking Verification in Agent Harnesses (2026)](https://arxiv.org/abs/2610.34577) | Treats verification as test-time scaling across initial instructions, mid-turn reminders, completion gates and independent review; compares 17 designs. Independent review gives the best accuracy/cost trade-off in their experiments; completion gates cost more. | Mirai has hard domain checks, claim labels and one repair turn, but no independent reviewer. This is the clearest missing verification layer. It also suggests not adding review rounds blindly: measure them. |
| [VeriHarness (2026)](https://arxiv.org/abs/2610.00972) | Turns a generator model into an agentic verifier with a workspace, evidence tools and reusable verification skills; a disagreement resolver and consensus challenger test claims against environmental evidence. Verification skills self-improve from failure feedback. | Our claim verifier uses tools/refpack but is one pass by the same model. Independent evidence and disagreement checks could reduce correlated errors; the 26k-rollout scale is far beyond a laptop. |
| [VIGIL (2025)](https://arxiv.org/abs/2512.07094) | Reflective runtime for self-healing agents: behaves as a sibling supervisor, reads behavioural logs, maintains persistent memory, diagnoses failures and emits guarded prompt updates and read-only code proposals. | The closest to Mirai's planned **self-modification proposal loop**. VIGIL is more autonomous; Mirai's rule is deliberately stronger: source stays read-only, model works on a copy, Yuzuru reviews the diff. |
| [BUSTA (2026)](https://arxiv.org/abs/2610.36288) | Fine-tunes small models (Qwen3-1.7B, Nemotron-3-Nano) for inverse basic-block execution: given a block and output register state, predict the inputs. Reports 73.2→85.3% and 63.3→95.2% for knowable registers; frontier models still lead. | Directly relevant to **small local models for RE**. Mirai uses an emulator plus a harness; BUSTA uses training. Inverse basic-block tasks are a good future eval/training target; our emulator could supply labels. |

## arXiv: RE capability, readability, attacks and memory

| Paper | Claim / contribution | Relation to Mirai |
|---|---|---|
| [From Binary to Source Code (2026)](https://arxiv.org/abs/2612.05213) | GPT-5.5 with Ghidra/Binary Ninja through MCP reconstructs functionally equivalent programs for up to 91.7% of 40 obfuscated C programs; virtualization reduces pass rate to 78.8%; Ghidra used up to 59.7% more tokens than Binary Ninja. | Strong external benchmark for **frontier LLM + decompiler MCP**. Mirai has no comparable obfuscated-binary benchmark and its local Qwen4 score is unknown. The token-cost observation is also relevant to our 8 GB setup. |
| [LLM Agent-Assisted RE with Quantitative Readability Metrics (2026)](https://arxiv.org/abs/2606.06838) | Uses Ghidra MCP and a composite readability score to guide decompiled-code cleanup; shows agents can optimise metrics in unintended ways. | Our RE checks focus on correctness (emulation, constants, symbols), not readability. A readability metric is a possible later addition, but only with a correctness gate. |
| [Automatically Attacking Software RE AI Agents (2026)](https://arxiv.org/abs/2605.30667) | Genetic prompt generation hides instructions in extraneous string assignments that an LLM sees through a disassembler/decompiler, deceiving GhidraMCP-style analysis. | A direct threat model for any RE agent. Mirai already wraps pasted/tool content as untrusted and uses T0–T3, but it has no adversarial prompt-injection eval. This should be added before claiming robustness. |
| [MemWeaver (2026)](https://arxiv.org/abs/2601.18204) | Hybrid graph/experience/passage memory for traceable long-horizon reasoning; >95% context reduction on LoCoMo versus long-context baselines. | Stronger than Mirai's SQLite+FTS5 memory. Mirai's compensating features are provenance and forget semantics, plus IOC/sensitive scopes; it does not have graph/evidence memory. |
| [MemMachine (2026)](https://arxiv.org/abs/2604.04853) | Ground-truth-preserving memory that stores episodes and uses adaptive retrieval; reports strong LoCoMo/LongMemEval trade-offs with fewer input tokens. | The right direction if Mirai's memory grows beyond a personal assistant. Current Mirai is cheaper/smaller and keeps a single-user scope design. |
| [MIRA / MIRA-Harness (2026)](https://arxiv.org/abs/2610.25926) | Multimodal illustrated deep-research agent and harness; Qwen3.6-35B-A3B; contracts, evidence collection, revision, reports. | Not an RE system, but another name collision: **MIRA-Harness**. |

## Critical and negative results

Not every plausible result survived scrutiny in this scan:

- **Huang et al. (2024)** already showed that LLMs cannot reliably self-correct reasoning without an
  external signal. Mirai's deterministic checks are stronger than a same-model critique.
- **Vestrum's own negative result:** late auditors that re-examined every finished answer broke more
  correct answers than they fixed in its development data. Do not add a second review pass blindly.
- **[A Second Model Is Not a Second Opinion](https://zenodo.org/records/23022346)** (Zenodo preprint,
  2026; not peer-reviewed): a second model is not necessarily an independent signal. Common-mode and
  correlated errors remain; independence is a variable that must be measured. Different model family,
  different evidence channel, non-neural verifier and **blind commit-reveal** can help, but are not
  guaranteed. This is a synthesis, not a new benchmark.
- **[Who Verifies the Verifiers?](https://arxiv.org/abs/2610.33587)** (arXiv 2026): assessors from the
  same model family can fail together, and majority voting over outputs is not sound. Astral pins
  assessors to one evidence snapshot and requires a 2f+1 quorum with challenges; its cost is coverage.
  This argues for **pinned evidence + abstention**, not for adding more voters.
- **Rethinking Verification** is a large study, but 2026 work; completion gates are costly and
  independent review's benefit depends on the critic and context. **VeriHarness** uses frontier-scale
  budgets (26k rollouts, ~$100k) that a laptop harness cannot copy directly.
- **BUSTA** and **From Binary to Source Code** evaluate different models and benchmarks; their
  numbers are not Mirai's numbers. **MemWeaver/MemMachine** evaluate conversational memory, not
  single-user RE notes.

No independent replication of these 2026 results was found in this scan. Treat them as strong
directions and design evidence, not as proven universal laws.

## What Mirai adopts now, later, or not

| Source idea | Decision in Mirai |
|---|---|
| Vestrum: failure classes, per-component fixes | Use as the model for human-reviewed self-modification; do not automate harness rewrites yet. |
| Rethinking Verification: independent review / completion gate | Plan an independent reviewer and measure cost/benefit; do not label a second same-model pass "independent" without a verifier eval. |
| VeriHarness: evidence-backed verification, disagreement checks | Add evidence IDs / pinned evidence later; start with the claim verifier eval. |
| VIGIL: self-healing, self-rewriting runtime | **Not adopted** as autonomous self-edit. Source stays read-only; model proposes a copy/diff; human applies. |
| BUSTA: small-model binary-execution training | Deferred; current model is 35B, small-model training is a later branch. |
| From Binary to Source Code: obfuscated-binary benchmark | Add a local benign benchmark adapter; compare raw model vs harness; do not claim replication. |
| QRS readability metrics | Add a separate readability layer after correctness; TODO. |
| Attacking RE agents: prompt injection through strings | Add adversarial eval; existing untrusted framing/T0–T3 are not enough without a test. |
| OpenJarvis: spec search | Keep manual compensation profiles + ablation for now; borrow the measure-every-change discipline. |
| MemWeaver/MemMachine: graph/evidence memory | Keep SQLite+FTS5 + provenance/forget; preserve raw episodes and evidence links; graph memory later if measured need. |
| REA: MCP reverse-engineering tool source | Add TODO for a possible MCP bridge; not a core dependency. |

## What is still distinctive

The space is crowded for **generic agent harnesses**, **local-first personal AI** and **RE tool
servers**. Mirai is not first in any of those categories. The narrow combination in this scan
that is not covered by one system is:

1. a local, small-model, single-user **RE harness** rather than a general desktop platform;
2. **domain-specific deterministic checks** (emulator output, exact decompile, `#define`,
   missing symbol, pseudocode compilation) with claim labels and a repair turn;
3. **hand-written compensation profiles** measured by ablation on dev/held-out sets;
4. explicit **scoped memory** (`lockin`, `general`, `personal`, `sensitive`, `about`, `self`) with
   provenance, forget semantics and IOC removal;
5. T0–T3 sandbox with local model, with no cloud requirement; and
6. a companion mode sharing the same persona and memory.

That is a defensible niche. "First" would be too strong: the scan is not exhaustive and the
individual components all have prior art.

## Gaps the literature makes obvious

- **No independent reviewer.** Rethinking Verification and VeriHarness both point at a second
  evidence-based check; Mirai's verifier is the same model that wrote the answer.
- **No adversarial RE eval.** The prompt-injection paper is a concrete threat; add hostile
  binaries/strings and check that tool output stays data.
- **No MCP/REA bridge.** REA is the strongest public RE tool source; our harness can only use
  its own pack today.
- **No learned harness adaptation.** Vestrum/OpenJarvis do automatic component or spec search;
  Mirai has manual profiles and ablation. Start with the human-reviewed self-mod proposal loop
  before automating it.
- **No comparable RE benchmark.** The obfuscated-binary benchmark is a useful external target;
  current hard/held-out sets are small and close to the ceiling.
- **Image/OCR reliability is not covered by the literature here.** Screenshots need the
  cross-check plan in [VISION.md](VISION.md).
- **Memory is modest.** MemWeaver/MemMachine are ahead; provenance and sensitive scopes are
  Mirai's reason to keep its simpler design for now.

## What to borrow, and what not to

Borrow: REA as an MCP tool source; failure-class-driven, per-component improvements; independent
review/completion gates measured on the hard set; evidence-backed verification; inverse
basic-block eval tasks; external obfuscated-binary benchmark; adversarial prompt-injection
tests.

Do not borrow: autonomous self-rewrite without human approval, cloud-first tool loops, large
desktop product scope, or lossy memory extraction without a ground-truth path. Mirai's value is
the small, inspectable, verification-first RE loop, not becoming a platform.

## Name collision update

The name is more crowded than it looked earlier: [Mira Harness](https://github.com/MiraWorkspace/Mira-Harness)
is a public desktop workbench, [MIRA-Harness](https://arxiv.org/abs/2610.25926) is a research
harness, and **Mirai** is the name of the 2016 IoT botnet. "Mira Harness" and "MIRA-Harness" are
different from "Mirai Harness", but a search will mix them. If Mirai is released publicly, the
name should be reconsidered before release; keeping the character as Mirai and using a more
distinct harness name is the least disruptive option.

## Bottom line

The literature supports the current direction: verification, harness adaptation, local-first
optimization, evidence-grounded memory and small-model RE are active. It also shows that Mirai
should not compete as a general harness. Its best claim is a **local, verification-first RE
harness** with explicit compensations and held-out evaluation. The next phase should still be
real use + eval data; then choose one missing layer from the gaps above, not all at once.
