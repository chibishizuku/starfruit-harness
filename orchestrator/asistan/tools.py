"""Model'in çağırabildiği araçlar. RE oturumunda sadece T0 (sandbox) ve T1 (referans okuma) var;
T2 (ağ) ve T3 (host shell) RE modunda kapalı (notlar: yapıştırılan içerikte prompt injection)."""
from __future__ import annotations

import json
from pathlib import Path
from dataclasses import dataclass, field

from . import refpack, sandbox, scans

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": (
                "Run Python 3.12 in an isolated sandbox (no network, fresh /work every run, 30s, 2GB). "
                "Available: unicorn, capstone, keystone, z3, speakeasy, pefile, lief, yara, and a helper: "
                "`from re_helpers import emulate; emulate(asm, bits=32, registers={})` returns final "
                "register values as a dict (use it instead of the raw Unicorn API). "
                "For PE files: `from pe_triage import triage, strings, entropy, embedded_pes`; "
                "`strings(data)` returns all ascii+utf16 strings of a bytes object (filter them yourself), "
                "`triage(path)` is the summary the harness already showed you. Each run starts fresh, so keep "
                "code short and reuse these helpers instead of rewriting parsers. "
                "User-attached files (if any) are in /work. Use this for ANY computation: bytes, XOR, "
                "arithmetic, constants, string decryption, register/memory state, disassembly, emulation. "
                "Print the results you need."
            ),
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "Python source"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ref_search",
            "description": (
                "Search the local reference pack: Intel SDM instruction reference (x86 instruction semantics: "
                "query the mnemonic, e.g. CWDE, IMUL, ROL), phnt (undocumented NTAPI headers), mingw-w64 Windows "
                "headers (rewrite, not the official SDK), capa rules, MITRE ATT&CK. Use for API "
                "signatures, parameter order, struct layouts, flag/constant values, technique IDs. "
                "Query with an exact symbol (NtCreateSection, PAGE_EXECUTE_READWRITE, _PEB, T1055.012) "
                "or keywords."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "sources": {"type": "array", "items": {"type": "string",
                                                            "enum": ["sdm", "phnt", "mingw", "capa", "attack"]}},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "emulate_x86",
            "description": (
                "Assemble (Keystone, Intel syntax) and execute x86/x64 code in Unicorn, inside the sandbox. "
                "Prefer this over translating assembly to Python by hand: it runs the real instruction "
                "semantics. Returns an instruction trace, changed registers and flags, and optional memory "
                "dumps. Calls/jumps outside the snippet will fail; stub them or emulate only the relevant part."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "asm": {"type": "string", "description": "Intel syntax, one instruction per line"},
                    "code_hex": {"type": "string", "description": "raw bytes instead of asm (optional)"},
                    "bits": {"type": "integer", "enum": [32, 64]},
                    "registers": {"type": "object", "description": "initial values, e.g. {\"ecx\": \"0x10\"}"},
                    "memory": {"type": "array", "items": {"type": "object", "properties": {
                        "address": {"type": "string"}, "hex": {"type": "string"}}}},
                    "dump": {"type": "array", "items": {"type": "object", "properties": {
                        "address": {"type": "string"}, "size": {"type": "integer"}}}},
                },
                "required": ["bits"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "capa_scan",
            "description": (
                "Run capa (Mandiant) on an attached PE file: rule-based capability detection (e.g. 'encrypt data "
                "using RC4', 'create process', anti-debug), with ATT&CK ids. Deterministic, but slow: it analyses "
                "every function, about 1 minute for a small sample and much longer for large programs (time limit "
                "180s; results are cached). A capa match is evidence that code implementing the capability exists, "
                "not that it runs."
            ),
            "parameters": {
                "type": "object",
                "properties": {"file": {"type": "string", "description": "attached file name"}},
                "required": ["file"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "floss_scan",
            "description": (
                "Run FLOSS (Mandiant) on an attached PE file to recover obfuscated strings: stack strings, tight "
                "strings and strings decoded by emulating decoding routines. Plain static strings are already in "
                "the triage. Slow like capa (time limit 180s, cached)."
            ),
            "parameters": {
                "type": "object",
                "properties": {"file": {"type": "string", "description": "attached file name"}},
                "required": ["file"],
            },
        },
    },
]


@dataclass
class ToolContext:
    files: dict[str, bytes] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)


def execute(name: str, args_json: str, ctx: ToolContext) -> str:
    try:
        args = json.loads(args_json) if args_json else {}
    except json.JSONDecodeError as e:
        return f"HATA: argümanlar JSON değil: {e}"
    if name == "run_python":
        res = sandbox.run_python(args.get("code", ""), files=ctx.files)
        out = res.for_model()
        ctx.log.append({"tool": name, "code": args.get("code", ""), "exit": res.exit_code, "out": out})
        return out
    if name == "emulate_x86":
        tpl = (Path(__file__).parent / "emu_template.py").read_text()
        files = {**ctx.files, "emu_input.json": json.dumps(args).encode()}
        res = sandbox.run_python(tpl, files=files)
        out = res.for_model()
        ctx.log.append({"tool": name, "args": args, "exit": res.exit_code, "out": out})
        return out
    if name == "ref_search":
        q = args.get("query", "")
        hits = refpack.search(q, limit=4, sources=args.get("sources"))
        out = refpack.format_hits(hits, max_body=1800)
        if refpack.IDENT.fullmatch(q.strip()):
            exact = [h for h in hits if q.strip().lower() in h.symbols.lower().split()]
            if exact:
                out = f"EXACT MATCH for {q}: found in " + ", ".join(h.cite() for h in exact) + "\n\n" + out
            else:
                out = (f"NO EXACT MATCH: the symbol {q} is NOT DEFINED anywhere in the reference pack "
                       "(phnt, mingw-w64 Windows headers, capa, ATT&CK). The results below are only keyword "
                       "matches for other symbols. Do not attribute their values to it; it may not exist.\n\n"
                       + out)
        ctx.log.append({"tool": name, "query": args.get("query"), "hits": [h.cite() for h in hits]})
        return out
    if name in ("capa_scan", "floss_scan"):
        fname = Path(args.get("file", "")).name
        data = next((b for n, b in ctx.files.items() if Path(n).name == fname), None)
        if data is None:
            out = f"no attached file named {fname!r}; attached: {[Path(n).name for n in ctx.files]}"
        else:
            out = scans.scan(name.split("_")[0], fname, data, timeout=180)
        ctx.log.append({"tool": name, "file": fname, "out": out[:2000]})
        return out
    return f"HATA: bilinmeyen araç {name}"
