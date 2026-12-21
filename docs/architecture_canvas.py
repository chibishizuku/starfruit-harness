"""Build docs/architecture.canvas (Obsidian JSON Canvas).

Two maps side by side:
  1. CURRENT — the running architecture on 2026-12-21.
  2. NEXT PHASE — the proposed sequence, not built yet.

Run: python3 docs/architecture_canvas.py
Update CURRENT_* when the architecture changes; NEXT_* when the plan changes.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OK, PARTIAL, FUTURE, PARKED = "ok", "partial", "future", "parked"
COLOR = {OK: None, PARTIAL: "2", FUTURE: "1", PARKED: "6"}  # Obsidian: 1 red, 2 orange, 6 purple

CURRENT_SECTIONS = [
    ("if", "Interfaces", 0),
    ("inf", "Inference and context", 0),
    ("cfg", "Configuration", 1),
    ("core", "Core harness  orchestrator/mirai/core/", 1),
    ("re", "RE pack  packs/re/", 2),
    ("mem", "Memory and eval", 2),
    ("learn", "Learning and evidence", 3),
    ("ops", "Operations and state", 3),
    ("notes", "Current state", 3),
]

CURRENT_NODES = [
    # interfaces
    ("cli", "if", OK, "**`mirai` CLI**\n`ask` / `chat`\n`llm-server start/stop/status`\n✦ prompt · `/image` · `/clip` · `/status`\nchat banner · mascot"),
    ("web", "if", PARTIAL, "**Web API** `mirai web`\nminimal token API; 127.0.0.1:8765\nbrowser UI dropped"),
    ("clip", "if", OK, "**`tools/ask-clip.sh`**\nWayland clipboard -> ask"),
    ("auto", "if", PARTIAL, "**`autonomy.py`**\n`mirai life tick` / journal\noff by default"),
    # inference
    ("server", "inf", OK, "**`mirai llm-server`**\nstart / stop / status\n`--context` 64k / 96k / 128k\n**default 96k**"),
    ("serve", "inf", OK, "**`tools/serve.sh`**\n`strata serve --profile`\nvision on CPU"),
    ("profiles", "inf", OK, "**Strata profiles**\n`ud-q4_k_xl-{64k,96k,128k}.json`\nAgent caps to server context"),
    ("strata", "inf", OK, "**Strata · Qwen4-35B-A3B**\n96K default · 128K RE\n~7.27 GB VRAM loaded"),
    ("llama", "inf", PARTIAL, "**llama.cpp fallback**\n`tools/serve-llama.sh`\nnot the default engine"),
    ("kvsnap", "inf", PARTIAL, "**KV snapshot**\nllama.cpp `/slots` only\noff with Strata; text resume works"),
    # configuration
    ("env", "cfg", OK, "**`env.sh` + `env.local.sh`**\n`MIRAI_*` / `LLM_*`\nlegacy-name fallbacks"),
    ("persona", "cfg", OK, "**`config/persona.md`**\nMirai character\nprivate; example is public"),
    ("configs", "cfg", OK, "**`config/profiles.toml`**\n`qwen4` compensation profile"),
    ("features", "cfg", OK, "**`config/features*.toml`**\nT2 / T3 / web / learning on\nKV snapshot off"),
    # core
    ("agent", "core", OK, "**`core/agent.py`**\nturn loop · tools · checks\nmode contexts · compaction"),
    ("llm", "core", OK, "**`core/llm.py`**\nOpenAI-compatible client\n`/v1/models` capability check"),
    ("tools", "core", OK, "**`core/tools.py`**\n`run_python` · web · shell\npre/post execute hooks"),
    ("sandbox", "core", OK, "**`core/sandbox.py`**\nbwrap + cgroup + seccomp\nT0–T3"),
    ("session", "core", OK, "**`core/session.py`**\nchat save / resume\nKV snapshot off with Strata"),
    ("skills", "core", OK, "**`core/skills.py`**\nskill library + approval"),
    # RE pack
    ("re", "re", OK, "**`packs/re/`**\nrefs · emulation · triage\nGhidra · radare2 · capa · FLOSS"),
    ("recontext", "re", OK, "**Pre-analysis**\nasm -> emulator\nPE -> triage; bytes -> speakeasy"),
    ("rechecks", "re", OK, "**Hard checks**\nemulator · `#define`\nmissing symbol"),
    ("reverify", "re", PARTIAL, "**Claim verifier**\nverified / wrong / sourced / guess\nchecks written by the same model"),
    ("refpack", "re", PARTIAL, "**T1 refpack**\nSQLite FTS5 local references\nno real Windows SDK yet"),
    ("pseudo", "re", OK, "**Pseudocode check**\ncompile pasted code with gcc + `defs.h`"),
    # memory / eval
    ("memory", "mem", PARTIAL, "**`core/memory.py`**\nSQLite + FTS5\nabout / self / sensitive / lockin / general\nprovenance + forget"),
    ("scope", "mem", OK, "**Scopes**\nlock-in: lockin+general\ncompanion: general+personal\nsensitive never automatic"),
    ("retr", "mem", PARTIAL, "**Retrieval**\nFTS5 + recency + importance\nno embeddings yet"),
    ("eval", "mem", PARTIAL, "**`eval/`**\ndev 73 · held-out 43 · hard 14\nconceptual 10 still rough"),
    ("tests", "mem", OK, "**`tests/`**\n201 model-free tests"),
    ("vision", "mem", PARTIAL, "**Image input**\n`ask --image` / `--screenshot`\nchat `/image` · `/clip`\ncapability check + unverified warning"),
    # learning / ops
    ("learning", "learn", PARTIAL, "**`learning/`**\nfeedback · STaR · DPO data\nLoRA not trained on Nyx"),
    ("trajectories", "learn", OK, "**Trajectories**\nstate/trajectories\nquestion · messages · tools"),
    ("gpuwatch", "ops", OK, "**gpuwatch**\nVRAM/temperature limit"),
    ("searx", "ops", OK, "**SearXNG**\nlocal search 127.0.0.1:8888"),
    ("backup", "ops", OK, "**Backup** `mirai-backup`\ntimer + ~/backups/mirai"),
    ("state", "ops", OK, "**State** `/data/llm/state`\nmemory.sqlite · sessions/\ntrajectories/ · feedback.jsonl"),
    ("models", "ops", OK, "**Models** `/data/llm/models/qwen4-35b-a3b/`\nUD-Q4_K_XL + mmproj\nengram/ · prepared/"),
    # notes
    ("limits", "notes", OK, "**Measured limits**\n96K/128K: ~7.27 GB VRAM (8 GB card)\ncontext profile changes RAM/swap only\n32 GB RAM; swap is tight"),
    ("sources", "notes", OK, "**Sources of truth**\n`docs/ARCHITECTURE.md`\n`docs/RESULTS.md`\n`docs/PRIOR-ART.md` · `tests/`"),
    ("packs", "notes", OK, "**Domain packs**\ncore is domain-neutral\nRE is the first pack\nnext domain = a new pack"),
]

CURRENT_EDGES = [
    ("cli", "agent", "ask / chat"), ("cli", "server", "llm-server"),
    ("web", "agent", ""), ("clip", "cli", ""), ("auto", "agent", ""),
    ("env", "cli", ""), ("persona", "agent", ""), ("configs", "agent", ""), ("features", "agent", ""),
    ("agent", "llm", ""), ("agent", "memory", ""), ("agent", "session", ""), ("agent", "tools", ""),
    ("agent", "skills", ""), ("agent", "re", ""), ("agent", "sandbox", ""),
    ("agent", "vision", ""),
    ("tools", "sandbox", ""), ("re", "sandbox", ""), ("re", "refpack", ""),
    ("tools", "searx", ""), ("server", "serve", ""), ("serve", "profiles", ""), ("profiles", "strata", ""),
    ("llm", "strata", "HTTP /v1/chat/completions"), ("llm", "llama", "URL switch"),
    ("gpuwatch", "strata", ""), ("strata", "models", ""),
    ("memory", "state", ""), ("session", "state", ""), ("trajectories", "state", ""),
    ("eval", "agent", "measure"), ("learning", "state", ""),
]

NEXT_SECTIONS = [
    ("use", "Now: use and measure", 0),
    ("vision", "Vision cross-check", 1),
    ("ux", "Terminal UX", 1),
    ("harness", "Harness and verification", 2),
    ("later", "Parked / deferred", 3),
    ("order", "Order", 3),
]

NEXT_NODES = [
    ("use", "use", PARTIAL, "**Use it for real RE**\ndefault 96K; `--context 128k` for hard tasks"),
    ("failure", "use", FUTURE, "**Failure log**\nid · question · expected/actual · tools"),
    ("evalref", "use", FUTURE, "**Eval reference answers**\nconceptual questions; Yuzuru writes"),
    ("evalonboard", "use", FUTURE, "**Eval onboarding**\nadd one failure, run it, read the result"),
    ("ocr", "vision", FUTURE, "**OCR second opinion**\nTesseract / PaddleOCR when available"),
    ("pixel", "vision", FUTURE, "**Deterministic pixel checks**\ncolour / layout with Pillow or ImageMagick"),
    ("vision2", "vision", FUTURE, "**Second vision model**\nnon-sensitive screenshots only"),
    ("imgeval", "vision", FUTURE, "**Image eval set**\nreference transcriptions"),
    ("ctrlv", "ux", FUTURE, "**Ctrl+V image**\nprompt_toolkit or raw-mode"),
    ("bindings", "ux", FUTURE, "**Readline bindings**\nCtrl+Backspace etc.; Ctrl+U/W already"),
    ("requestlog", "harness", FUTURE, "**Model-visible request log**\nDSH lesson: log what the model sees"),
    ("retry", "harness", FUTURE, "**Step-boundary retry**\nDSH lesson: retry the step, not the tools"),
    ("mcp", "harness", FUTURE, "**MCP / REA bridge**\nuse REA as a tool source"),
    ("reviewer", "harness", FUTURE, "**Independent reviewer**\ncompletion gate / critic"),
    ("selfmod", "harness", FUTURE, "**Self-modification proposals**\nmodel works on a copy; diff; human applies"),
    ("autonomy", "harness", FUTURE, "**Full autonomy**\nT3 approvals + snapshots; much later"),
    ("browser", "later", PARKED, "**Browser UI**\ndropped for now"),
    ("snapper", "later", PARKED, "**Snapper rename**\nparked; T3 fallback works"),
    ("github", "later", PARKED, "**GitHub remote rename**\nYuzuru will do it"),
    ("deferred", "later", PARKED, "**Second pack / Discord / LoRA / hardware**\ndeferred"),
    ("order", "order", OK, "**Order**\nuse -> failures -> eval -> choose one feature\nno feature-first work without data"),
    ("research", "order", OK, "**Research context**\nVestrum · Rethinking Verification\nREA · OpenJarvis"),
]

NEXT_EDGES = [
    ("use", "failure", ""), ("failure", "evalonboard", ""), ("evalref", "evalonboard", ""),
    ("requestlog", "retry", ""), ("reviewer", "selfmod", ""), ("selfmod", "autonomy", ""),
    ("mcp", "reviewer", ""), ("ocr", "imgeval", ""),
]

W, GAP, COLW, PAD, HEAD = 340, 24, 420, 30, 50


def height(text: str) -> int:
    lines = sum(max(1, math.ceil(len(line) / 38)) for line in text.split("\n"))
    return 36 + lines * 24


def build(sections, nodes_spec, edges_spec, ox: int, oy: int, title: str, legend: str, prefix: str):
    nodes, edges, pos = [], [], {}
    col_y = {c: oy + 120 for c in range(4)}
    status = {n[0]: n[2] for n in nodes_spec}
    for key, label, col in sections:
        items = [n for n in nodes_spec if n[1] == key]
        if not items:
            continue
        x, y0 = ox + col * COLW, col_y[col]
        y = y0 + HEAD
        for nid, _, st, text in items:
            h = height(text)
            node = {"id": prefix + nid, "type": "text", "text": text, "x": x + PAD, "y": y, "width": W, "height": h}
            if COLOR[st]:
                node["color"] = COLOR[st]
            nodes.append(node)
            pos[nid] = node
            y += h + GAP
        group = {"id": prefix + "g-" + key, "type": "group", "label": label, "x": x, "y": y0,
                 "width": W + 2 * PAD, "height": y - y0 + PAD - GAP}
        if all(n[2] == FUTURE for n in items):
            group["color"] = "1"
        elif all(n[2] == PARKED for n in items):
            group["color"] = "6"
        nodes.insert(0, group)
        col_y[col] = y + PAD + 60
    nodes.insert(0, {"id": prefix + "title", "type": "text", "text": f"# {title}", "x": ox, "y": oy,
                     "width": 2 * COLW - 80, "height": 90})
    nodes.insert(1, {"id": prefix + "legend", "type": "text", "text": legend, "x": ox + 2 * COLW, "y": oy,
                     "width": 2 * COLW - 80, "height": 120})
    for i, (a, b, label) in enumerate(edges_spec):
        if a not in pos or b not in pos:
            continue
        na, nb = pos[a], pos[b]
        if abs(na["x"] - nb["x"]) < 10:
            fs, ts = ("bottom", "top") if na["y"] < nb["y"] else ("top", "bottom")
        else:
            fs, ts = ("right", "left") if na["x"] < nb["x"] else ("left", "right")
        e = {"id": f"{prefix}e{i}", "fromNode": prefix + a, "fromSide": fs, "toNode": prefix + b, "toSide": ts}
        if label:
            e["label"] = label
        if status.get(a) == FUTURE or status.get(b) == FUTURE:
            e["color"] = "1"
        edges.append(e)
    return nodes, edges


def main() -> None:
    legend_now = ("**Legend**\n- no frame: works\n- orange: partial / untested\n"
                  "- red: next phase\n- purple: parked\n\n"
                  "CURRENT · 2026-12-21")
    legend_next = ("**Legend**\n- orange: current action\n- red: next phase / not built\n"
                   "- purple: parked\n\nNEXT PHASE · proposal, not committed")
    n1, e1 = build(CURRENT_SECTIONS, CURRENT_NODES, CURRENT_EDGES, 0, 0,
                   "MIRAI — CURRENT ARCHITECTURE (2026-12-21)", legend_now, "now-")
    n2, e2 = build(NEXT_SECTIONS, NEXT_NODES, NEXT_EDGES, 4 * COLW + 400, 0,
                   "MIRAI — NEXT PHASE (proposal)", legend_next, "next-")
    out = Path(__file__).with_name("architecture.canvas")
    out.write_text(json.dumps({"nodes": n1 + n2, "edges": e1 + e2}, ensure_ascii=False, indent=1))
    print(f"{out}: {len(n1) + len(n2)} nodes, {len(e1) + len(e2)} edges")


if __name__ == "__main__":
    main()
