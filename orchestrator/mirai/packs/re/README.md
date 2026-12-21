# Reverse-engineering pack

The first domain pack. It supplies the RE-specific tools, prompts, hard checks and local
references; the core only sees the `Pack` interface.

- **Tools:** x86 emulation (Unicorn), Windows emulation (speakeasy), PE/.NET triage, capa,
  FLOSS, Ghidra, radare2, compiler checks for pseudocode.
- **Checks:** deterministic checks compare computed claims with the emulator, compiler, parser
  or local headers. A failed check gives the model one repair turn with the evidence.
- **References:** `refpack` contains Intel SDM, Windows headers (`phnt`/mingw-w64), capa rules,
  ATT&CK and related local data. It is built separately; see [eval/README.md](/data/llm/repo/eval/README.md).
- **Evaluation:** the RE questions live in [eval/](/data/llm/repo/eval/README.md); the pack
  supplies the questions and graders for its own categories.

The rule of thumb: if it only makes sense for reverse engineering, it belongs here, not in
`core`.
