# Design lessons from DeepSeek Harness (2026-12-21)

Inspected installation: DeepSeek Harness (DSH) **0.3.0-rc.4**, `web` profile. Sources:
`$DSH_INSTALL_DIR/docs/architecture.md` and the package READMEs under
`node_modules/@deepseek-ai/`. This note is not about copying DSH; it records which ideas fit Mirai.

## Why DSH is built this way

- **Everything is a plugin.** The model adapter, tool registry, session log, agent loop and
  interfaces are all Cordis plugins; there is no privileged core. Registrations are effects that
  unwind when the plugin unloads.
- **Profile + bundle = composition.** A running DSH is a plugin tree built from ordered layers.
  The user can patch any row through `cordis.patch.yml`; some changes apply through HMR without a
  restart.
- **Seam design.** A capability is a service definition, a provider and a consumer. Filesystem,
  sandbox, model adapter and subagent provider all sit behind interfaces; replacing a provider
  moves the whole product without forking callers.
- **The session log is the source of truth.** “Model-visible ⟺ logged”: everything the model sees
  is derivable from the durable session log, and the message list is a projection of it. Fork,
  resume, retry, compaction, transcripts and telemetry all come from the same events.
- **Turn/step split.** A *step* is one model request plus the tools it calls; a *turn* is zero or
  more steps. Events exist at each boundary: `agent/pre-step`, `agent/request`, `llm/stream`,
  `tools/pre-execute`, `tools/post-execute`, `agent/turn-stopping`. Policies and observation hook
  there.
- **Tool pipeline.** Arguments are frozen/logged first; `tools/pre-execute` can allow, deny or ask;
  monotonic guards keep a denial permanent; timeout/budget wrappers surround `tools/execute`;
  `tools/post-execute` can inspect or rewrite the result. Cancellation still produces proper tool
  results.
- **Provider-neutral model contract.** The `llm` package defines messages and chunks; adapters
  translate wire formats. Model capabilities (context, output limit, images, reasoning, system
  prompt updates) are checked before a request. Retry is a separate plugin at the agent-step
  boundary.
- **Interfaces are plugins too.** Web/desktop, client slots, themes and settings are separate
  plugins; RPC and streaming sit between host and UI. “Model-visible” is distinct from
  “visible in the UI”.
- **Decision and catalogue discipline.** Architecture notes (`.agents/notes/...`), generated
  config/persistence catalogues, typed acknowledgement procedures, tests and migration chains.

## Five things Mirai can take from it

1. **Model-visible ⟺ logged.** Trajectories and memory are already good, but the full model
   context (persona, mode, pack, tool schemas, memory block) should be reconstructable from one
   durable record. This matters for debugging and for answering “why did it say that?”.
2. **A tool-policy pipeline.** `pre-execute` (allow/deny/ask) + monotonic guard + `post-execute`
   inspection adds a thin supervision layer above the existing T0–T3 tiers and pack checks. Freeze
   and log arguments before execution instead of changing them after.
3. **Provider/model seam.** Treat the `LLM` client as one contract (messages/chunks/tool calls) plus
   adapters; Strata, llama.cpp and an OpenAI-compatible remote API should plug into the same
   contract. Capability checks (context, images, tools) belong before the request.
4. **Retry/cancellation boundary.** Retrying a model request is not the same as retrying an agent
   step. DSH makes retry a separate plugin at the step boundary; Mirai's error policy in `_loop`
   can be simplified along that line.
5. **Decision records.** DSH's “why” notes stop the next session from relitigating the same design.
   Mirai's `DECISIONS/HANDOFF/ARCHITECTURE` habit already does this; keeping the current
   architecture in one place (as in this file and `ARCHITECTURE.md`) is worth continuing.

## What not to copy

- The Cordis plugin tree, dozens of packages, the RPC/stream protocol and the desktop/web/telemetry
  layers: they would break the “small and readable” goal of a personal harness.
- An event-sourced session store and migration chain: too heavy unless fork/resume/replay are real
  requirements.
- Making everything a plugin: Mirai's `core + packs` split is enough; a new domain is a new pack.

The lesson is not “build a framework”. It is: **keep seams explicit, log what the model sees, run
tools through a policy pipeline, and keep the provider replaceable.**

Implemented so far (2026-12-21): a small capability check in `core/llm.py` (`GET /v1/models`;
the CLI refuses image requests when the server declares image input unsupported) and
pre/post tool hooks in `core/tools.py` (`ToolContext.pre_execute` / `post_execute`). The
larger items above (request log, a full policy/guard layer, step-boundary retry) remain
candidates, not committed changes.
