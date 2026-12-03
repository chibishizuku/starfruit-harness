"""RE paketinin araçları. Hepsi T0 (ağsız sandbox) ya da T1 (salt okunur refpack).

run_python çekirdekte; bu paket ona sadece sandbox'ta hazır olan kütüphaneleri ve yardımcıları ekler
(RUN_PYTHON_DOC). Web de çekirdekte; örnekte geçen adreslere gitmeme kuralını bu paket ayarlar (__init__.py).
"""
from __future__ import annotations

import json
from pathlib import Path

from ...core.tools import Tool, ToolContext, function_spec
from . import box, refpack, scans

HERE = Path(__file__).parent

RUN_PYTHON_DOC = (
    "Available: unicorn, capstone, keystone, z3, speakeasy, pefile, lief, yara, and a helper: "
    "`from re_helpers import emulate; emulate(asm, bits=32, registers={})` returns final "
    "register values as a dict (use it instead of the raw Unicorn API). "
    "For PE files: `from pe_triage import triage, strings, entropy, embedded_pes`; "
    "`strings(data)` returns all ascii+utf16 strings of a bytes object (filter them yourself), "
    "`triage(path)` is the summary the harness already showed you. Each run starts fresh, so keep "
    "code short and reuse these helpers instead of rewriting parsers. "
    "Use it for bytes, XOR, arithmetic, constants, string decryption, register/memory state, disassembly, emulation."
)


def _file(ctx: ToolContext, name: str) -> tuple[str, bytes | None]:
    fname = Path(name).name
    return fname, next((b for n, b in ctx.files.items() if Path(n).name == fname), None)


# ---------------------------------------------------------------- ref_search (T1)

def _ref_search(args: dict, ctx: ToolContext) -> str:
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
                   "matches for other symbols. Do not attribute their values to it; it may not exist.\n\n" + out)
    ctx.log.append({"tool": "ref_search", "query": q, "hits": [h.cite() for h in hits]})
    return out


REF_SEARCH = Tool(function_spec(
    "ref_search",
    "Search the local reference pack: Intel SDM instruction reference (x86 instruction semantics: "
    "query the mnemonic, e.g. CWDE, IMUL, ROL), phnt (undocumented NTAPI headers), mingw-w64 Windows "
    "headers (rewrite, not the official SDK), capa rules, MITRE ATT&CK. Use for API "
    "signatures, parameter order, struct layouts, flag/constant values, technique IDs. "
    "Query with an exact symbol (NtCreateSection, PAGE_EXECUTE_READWRITE, _PEB, T1055.012) "
    "or keywords.",
    {"query": {"type": "string"},
     "sources": {"type": "array", "items": {"type": "string", "enum": ["sdm", "phnt", "mingw", "capa", "attack"]}}},
    ["query"]), _ref_search)


# ---------------------------------------------------------------- emulate_x86 (T0)

def _emulate_x86(args: dict, ctx: ToolContext) -> str:
    tpl = (HERE / "emu_template.py").read_text()
    res = box.run(tpl, files={**ctx.files, "emu_input.json": json.dumps(args).encode()})
    out = res.for_model()
    ctx.log.append({"tool": "emulate_x86", "args": args, "exit": res.exit_code, "out": out})
    return out


EMULATE_X86 = Tool(function_spec(
    "emulate_x86",
    "Assemble (Keystone, Intel syntax) and execute x86/x64 code in Unicorn, inside the sandbox. "
    "Prefer this over translating assembly to Python by hand: it runs the real instruction "
    "semantics. Returns an instruction trace, changed registers and flags, and optional memory "
    "dumps. Calls/jumps outside the snippet will fail; stub them or emulate only the relevant part.",
    {"asm": {"type": "string", "description": "Intel syntax, one instruction per line"},
     "code_hex": {"type": "string", "description": "raw bytes instead of asm (optional)"},
     "bits": {"type": "integer", "enum": [32, 64]},
     "registers": {"type": "object", "description": "initial values, e.g. {\"ecx\": \"0x10\"}"},
     "memory": {"type": "array", "items": {"type": "object", "properties": {
         "address": {"type": "string"}, "hex": {"type": "string"}}}},
     "dump": {"type": "array", "items": {"type": "object", "properties": {
         "address": {"type": "string"}, "size": {"type": "integer"}}}}},
    ["bits"]), _emulate_x86)


# ---------------------------------------------------------------- capa / FLOSS (T0, yavaş, önbellekli)

def _scan_tool(tool: str):
    def run(args: dict, ctx: ToolContext) -> str:
        fname, data = _file(ctx, args.get("file", ""))
        if data is None:
            out = f"no attached file named {fname!r}; attached: {[Path(n).name for n in ctx.files]}"
        else:
            out = scans.scan(tool, fname, data, timeout=180)
        ctx.log.append({"tool": f"{tool}_scan", "file": fname, "out": out[:2000]})
        return out
    return run


FILE_ARG = {"file": {"type": "string", "description": "attached file name"}}

CAPA_SCAN = Tool(function_spec(
    "capa_scan",
    "Run capa (Mandiant) on an attached PE file: rule-based capability detection (e.g. 'encrypt data "
    "using RC4', 'create process', anti-debug), with ATT&CK ids. Deterministic, but slow: it analyses "
    "every function, about 1 minute for a small sample and much longer for large programs (time limit "
    "180s; results are cached). A capa match is evidence that code implementing the capability exists, "
    "not that it runs.", FILE_ARG, ["file"]), _scan_tool("capa"))

FLOSS_SCAN = Tool(function_spec(
    "floss_scan",
    "Run FLOSS (Mandiant) on an attached PE file to recover obfuscated strings: stack strings, tight "
    "strings and strings decoded by emulating decoding routines. Plain static strings are already in "
    "the triage. Slow like capa (time limit 180s, cached).", FILE_ARG, ["file"]), _scan_tool("floss"))


# ---------------------------------------------------------------- emulate_windows (speakeasy, T0)

def run_speakeasy(args: dict, files: dict[str, bytes], timeout: int = 90) -> str:
    tpl = (HERE / "speakeasy_template.py").read_text()
    inp = {"arch": args.get("arch", "x86"), "max_api": 150}
    send = {}
    if args.get("file"):
        fname = Path(args["file"]).name
        data = next((b for n, b in files.items() if Path(n).name == fname), None)
        if data is None:
            return f"no attached file named {fname!r}"
        inp["file"], send[fname] = fname, data
    elif args.get("code_hex"):
        inp["code_hex"] = args["code_hex"]
    else:
        return "give code_hex or file"
    send["se_input.json"] = json.dumps(inp).encode()
    return box.run(tpl, files=send, timeout=timeout, memory="3G").for_model()


def _emulate_windows(args: dict, ctx: ToolContext) -> str:
    out = run_speakeasy(args, ctx.files)
    ctx.log.append({"tool": "emulate_windows", "args": {k: str(v)[:200] for k, v in args.items()}, "out": out[:2000]})
    return out


EMULATE_WINDOWS = Tool(function_spec(
    "emulate_windows",
    "Emulate Windows code with speakeasy (Mandiant): shellcode bytes or an attached PE file. Reports "
    "the Windows API calls with arguments, process/file/registry/network events, dynamically "
    "executed code and where emulation stopped. Use it for shellcode or code that calls Windows APIs "
    "(PEB walking, API hashing, injection). It is emulation, not real Windows: unmodelled APIs can "
    "stop it early, and large programs (games, installers) will not get far.",
    {"code_hex": {"type": "string", "description": "shellcode bytes as hex"},
     "file": {"type": "string", "description": "or: name of an attached PE file"},
     "arch": {"type": "string", "enum": ["x86", "amd64"]}},
    []), _emulate_windows)

TOOLS = [REF_SEARCH, EMULATE_X86, CAPA_SCAN, FLOSS_SCAN, EMULATE_WINDOWS]
