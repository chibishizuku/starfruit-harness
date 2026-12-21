# References

## Ideas taken from other harnesses

Ideas only, no code copied.

- [OpenClaw](https://github.com/openclaw/openclaw): memory provenance, so “forget” reaches
  derived summaries.
- [OpenCode](https://github.com/anomalyco/opencode): structured compaction summary, measured
  vs. estimated tokens, denying a command with a correction.
- [OpenJarvis](https://github.com/open-jarvis/OpenJarvis): per-category regression gate for
  learning.
- [REA](https://github.com/morluto/rea): coverage lines (“not found” ≠ “not looked at”),
  evidence records, RE tool list.
- [Odysseus](https://github.com/odysseus-dev/odysseus): evidence ledger for completion claims
  (planned).
- [Letta](https://github.com/letta-ai/letta-code): memory under git, reflection (considered).
- [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent): how small an agent loop can be.
- [smolagents](https://github.com/huggingface/smolagents): final-answer checks.
- [Agent Zero](https://github.com/agent0ai/agent-zero): agent with its own machine, memory
  consolidation.
- [Agent Skills](https://agentskills.io): skill file format.

## Papers

- Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024: why
  checks use outside signals, not self-critique.
- Park et al., *Generative Agents*, 2023: memory retrieval by relevance, recency and importance.
- Zelikman et al., *STaR: Bootstrapping Reasoning With Reasoning*, 2022: learning from one's own
  verified attempts.
- Lin et al., *Sleep-time Compute*, 2025: using idle time for memory work.


## 2026-12 final scan

The side-by-side comparison is in [PRIOR-ART.md](PRIOR-ART.md). New sources checked there:

- [Vestrum](https://arxiv.org/abs/2609.33822), [Rethinking Verification in Agent Harnesses](https://arxiv.org/abs/2610.34577),
  [VeriHarness](https://arxiv.org/abs/2610.00972), [VIGIL](https://arxiv.org/abs/2512.07094).
- [BUSTA](https://arxiv.org/abs/2610.36288), [From Binary to Source Code](https://arxiv.org/abs/2612.05213),
  [LLM Agent-Assisted RE with Quantitative Readability Metrics](https://arxiv.org/abs/2606.06838),
  [Automatically Attacking Software RE AI Agents](https://arxiv.org/abs/2605.30667).
- [OpenJarvis](https://arxiv.org/abs/2605.17172), [MemWeaver](https://arxiv.org/abs/2601.18204),
  [MemMachine](https://arxiv.org/abs/2604.04853), [MIRA](https://arxiv.org/abs/2610.25926).
- Public repos: [REA](https://github.com/morluto/rea), [Mira Harness](https://github.com/MiraWorkspace/Mira-Harness).

## 2026-12 ideas considered (not copied)

- **Vestrum** — per-component harness improvement from failure classes; planned as the model for
  human-reviewed self-modification proposals.
- **Rethinking Verification in Agent Harnesses** — verification layers and independent review;
  evaluation of a completion gate/reviewer is TODO, not an assumed win.
- **VeriHarness** — evidence-backed verification and disagreement checks; evidence IDs/pinned
  evidence are TODO.
- **VIGIL** — self-healing runtime; **not adopted** as autonomous self-modification. Human review
  of a diff is the safer policy.
- **BUSTA** — small-model inverse basic-block tasks; deferred until a small-model branch.
- **From Binary to Source Code** — obfuscated-binary benchmark; local benchmark adapter is TODO.
- **LLM Agent-Assisted RE with Quantitative Readability Metrics** — readability as a separate
  layer; TODO, after correctness.
- **Automatically Attacking Software RE AI Agents** — adversarial prompt-injection eval; TODO.
- **OpenJarvis** — local-first spec search and evaluation discipline; manual compensation profiles
  remain for now.
- **MemWeaver / MemMachine** — episode/evidence memory; preserve raw episodes/provenance now,
  graph memory only if measured need.
- **A Second Model Is Not a Second Opinion** and **Who Verifies the Verifiers?** — independence
  and correlated-error warnings; the verifier must be evaluated, not assumed independent.

## Built on

[llama.cpp](https://github.com/ggml-org/llama.cpp) · [Strata](https://github.com/Niko1221/Strata) ·
[Qwen](https://github.com/QwenLM) / [Unsloth](https://github.com/unslothai/unsloth) GGUFs ·
[Unicorn](https://github.com/unicorn-engine/unicorn) ·
[Capstone](https://github.com/capstone-engine/capstone) ·
[Keystone](https://github.com/keystone-engine/keystone) ·
[speakeasy](https://github.com/mandiant/speakeasy) ·
[capa](https://github.com/mandiant/capa) ·
[FLOSS](https://github.com/mandiant/flare-floss) ·
[Ghidra](https://github.com/NationalSecurityAgency/ghidra) ·
[radare2](https://github.com/radareorg/radare2) ·
[pefile](https://github.com/erocarrera/pefile) ·
[dnfile](https://github.com/malwarefrank/dnfile) ·
[phnt](https://github.com/winsiderss/phnt) ·
[mingw-w64](https://www.mingw-w64.org) ·
[x86doc](https://github.com/HJLebbink/x86doc) ·
[MITRE ATT&CK](https://github.com/mitre-attack/attack-stix-data) ·
[SearXNG](https://github.com/searxng/searxng) ·
[bubblewrap](https://github.com/containers/bubblewrap).

Reference data (headers, manuals, rules) is not included in this repository; each keeps its own
license.
