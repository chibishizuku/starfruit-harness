# Evaluation

The evaluation measures the model and the harness together. The sets are in JSONL; the runner
is [run.py](/data/llm/repo/eval/run.py). The detailed Turkish notes are in
[NOTES.tr.md](/data/llm/repo/eval/NOTES.tr.md).

Sets:

- `auto.jsonl` — development set: computed answers (assembly, decoding, constants, traps,
  pushback, PE files, other languages).
- `heldout.jsonl` — held out; do not tune on it.
- `hard.jsonl` — questions the pre-analysis does not answer for the model.
- `manual.jsonl` — conceptual questions with reference answers; `approved: true` only.
- `companion.jsonl`, `concede.jsonl`, `persona.jsonl`, `local.jsonl` — companion behaviour,
  pushback, identity drift and machine-local questions.

```sh
LLM_URL=http://127.0.0.1:8080 LLM_CTX=131072 .venv/bin/python -I eval/run.py --set hard --tag run1
.venv/bin/python -I eval/run.py --help
```

The target engine is chosen by `LLM_URL`; the same command can measure Strata, the llama.cpp
fallback, or a remote OpenAI-compatible model. Results and known limits are in
[../docs/RESULTS.md](/data/llm/repo/docs/RESULTS.md).
