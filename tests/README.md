# Tests

The suite is model-free: only the language model is faked, while the sandbox, emulator,
reference pack and SQLite are real.

```sh
.venv/bin/python -I -m pytest -q tests
```

At the time of writing: **201 passed**. Requirements: bubblewrap, the refpack, and the sandbox
libraries from `uv sync` (`sandbox` group). No GPU or running model server is needed.

Coverage includes hard checks, claim labels, memory and forget, session/KV behaviour, sandbox
isolation, network-tier guards, SSRF/redirect handling, framing/injection, sanitisation,
evaluation graders and the image/context-budget paths.
