# Learning

The learning pipeline is model-independent and off by default. It stores evidence for later
training; it does not make the running model learn by itself.

- `state/feedback.jsonl` — explicit feedback; with `--fix` it stores a (rejected, chosen) pair
  for DPO.
- `state/star/*.jsonl` — self-generated attempts that passed a verifier, for SFT.
- `state/trajectories-clean/` — sanitised trajectories; sample indicators removed.
- `state/adapters/` — trained adapters and their metadata; the active one can be loaded by the
  fallback llama.cpp server.

Rules enforced in code: no unsanitised data, no personal data unless the local-data switches
allow it, and no silent approval. The same data can be used with a new base model; the model is
replaceable, the dataset is not. Training is currently blocked by the 8 GB VRAM laptop; the
data collection and dry-run paths work.
