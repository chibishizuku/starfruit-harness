"""Model'in çağırabildiği araçlar. RE oturumunda sadece T0 (sandbox) ve T1 (referans okuma) var;
T2 (ağ) ve T3 (host shell) RE modunda kapalı (notlar: yapıştırılan içerikte prompt injection)."""
from __future__ import annotations

import json
from pathlib import Path
from dataclasses import dataclass, field

from . import refpack, sandbox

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
                "Search the local reference pack: phnt (undocumented NTAPI headers), mingw-w64 Windows "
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
                                                            "enum": ["phnt", "mingw", "capa", "attack"]}},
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
    return f"HATA: bilinmeyen araç {name}"
