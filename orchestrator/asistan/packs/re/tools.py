"""RE paketinin araçları. Hepsi T0 (ağsız sandbox) ya da T1 (salt okunur refpack).
Her analiz aracının çıktısı bir `coverage:` satırıyla biter (REA'dan): tam mı, kısmi mi, hiç mi; "bulunamadı"
ile "bakılmadı" karışmasın.

run_python çekirdekte; bu paket ona sadece sandbox'ta hazır olan kütüphaneleri ve yardımcıları ekler
(RUN_PYTHON_DOC). Web de çekirdekte; örnekte geçen adreslere gitmeme kuralını bu paket ayarlar (__init__.py).
"""
from __future__ import annotations

import json
import re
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
    if not refpack.available():
        ctx.log.append({"tool": "ref_search", "query": q, "hits": [], "error": "not installed"})
        return refpack.NOT_INSTALLED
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

# ---------------------------------------------------------------- Ghidra (decompiler, T0, önbellekli)

def _ghidra(args: dict, ctx: ToolContext) -> str:
    from . import ghidra
    fname, data = _file(ctx, args.get("file", ""))
    if data is None:
        out = f"no attached file named {fname!r}; attached: {[Path(n).name for n in ctx.files]}"
    else:
        targets = [str(t) for t in (args.get("functions") or [])][:8]
        mode = "decompile" if targets else "list"
        out = ghidra.run(fname, data, mode, targets, timeout=300)
    ctx.log.append({"tool": "ghidra", "args": args, "out": out[:2000]})
    return out


GHIDRA = Tool(function_spec(
    "ghidra",
    "Ghidra headless on an attached native PE/ELF file. Without `functions`: list the functions Ghidra discovered "
    "(address, name, size, callers). With `functions` (addresses like 0x401000 or names, max 8): decompile them to "
    "C pseudocode and list what they call. The first call analyses the whole file (seconds for small files, "
    "minutes for large ones; limit 300s); later calls reuse the cached analysis. Pseudocode is Ghidra's "
    "reconstruction: types, names and some control flow are guesses. Not for .NET (use dotnet_inspect).",
    {**FILE_ARG, "functions": {"type": "array", "items": {"type": "string"},
                               "description": "addresses or function names to decompile; omit to list functions"}},
    ["file"]), _ghidra)


# ---------------------------------------------------------------- radare2 (T0)

R2_RUNNER = """
import subprocess, sys
try:
    p = subprocess.run(["r2", "-q", "-2", "-e", "scr.color=0", "-e", "scr.interactive=false", "-e", "bin.cache=true",
                        "-c", {cmds!r}, "/work/" + {name!r}], capture_output=True, text=True, timeout={t})
    sys.stdout.write(p.stdout)
    print("coverage: " + ("complete for these commands" if p.returncode == 0 else "PARTIAL: r2 exit %d" % p.returncode))
except subprocess.TimeoutExpired:
    print("coverage: NONE: radare2 timed out ({t}s); full analysis (aaa) on large files is slow, try aa or a narrower command")
"""


def _radare2(args: dict, ctx: ToolContext) -> str:
    fname, data = _file(ctx, args.get("file", ""))
    cmds = str(args.get("commands", "")).strip()
    if data is None:
        out = f"no attached file named {fname!r}; attached: {[Path(n).name for n in ctx.files]}"
    elif not cmds:
        out = "give commands, e.g. 'aa; afl' or 'pd 30 @ 0x401000' or 'axt @ sym.imp.KERNEL32.dll_VirtualAlloc'"
    else:
        out = box.run(R2_RUNNER.format(cmds=cmds, name=fname, t=110), files={fname: data}, timeout=120,
                      memory="3G").for_model()
    ctx.log.append({"tool": "radare2", "args": args, "out": out[:2000]})
    return out


RADARE2 = Tool(function_spec(
    "radare2",
    "Run radare2 commands (`;`-separated) on an attached file, in the sandbox: fast disassembly and navigation. "
    "Examples: `aa; afl` (analyse, list functions), `pd 40 @ 0x401000` (disassemble), `pdf @ fcn.00401000` "
    "(function), `axt @ sym.imp.KERNEL32.dll_VirtualAlloc` (who calls an import), `iz~http` (strings matching), "
    "`iS` (sections), `ii` (imports). `aaa` (full analysis) can be slow on large files (limit 110s). "
    "Use ghidra for pseudocode.",
    {**FILE_ARG, "commands": {"type": "string"}}, ["file", "commands"]), _radare2)


# ---------------------------------------------------------------- .NET (dnfile, T0)

def _dotnet(args: dict, ctx: ToolContext) -> str:
    fname, data = _file(ctx, args.get("file", ""))
    if data is None:
        out = f"no attached file named {fname!r}; attached: {[Path(n).name for n in ctx.files]}"
    else:
        out = box.run(f"from dotnet_triage import inspect\nprint(inspect({'/work/' + fname!r}))",
                      files={fname: data}, timeout=60).for_model()
    ctx.log.append({"tool": "dotnet_inspect", "file": fname, "out": out[:2000]})
    return out


DOTNET = Tool(function_spec(
    "dotnet_inspect",
    "Static .NET metadata of an attached assembly (dnfile; nothing is executed): assembly identity, references, "
    "P/Invoke native API declarations, types and methods, user strings (#US), embedded resources. Obfuscated "
    "assemblies have meaningless names and encrypted strings.", FILE_ARG, ["file"]), _dotnet)


# ---------------------------------------------------------------- pseudocode: yapıştırılanı AYNEN derle (T0)
# Model rutini Python'a elle çevirince semantiği bozuyordu (asm'deki neg/cwde hatasının C hâli). Burada rutin
# tek karakteri değişmeden gcc ile derlenir; model sadece girdileri ve yazdırmayı ekler.

FUNC_DEF = re.compile(r"^[ \t]*[A-Za-z_][\w \t*]*?\b[A-Za-z_]\w*\s*\([^;{}]*\)\s*\{", re.M)

CC_RUNNER = """
import subprocess, sys
p = subprocess.run(["gcc", "-std=gnu11", "-O0", "-w", "-fsigned-char", "-fwrapv", "-fno-strict-aliasing", "-I/work",
                    "-o", "/work/prog", "/work/prog.c", "-lm"], capture_output=True, text=True)
if p.returncode:
    print("COMPILE ERROR (lines say which part failed: paste / declarations / after):")
    print(p.stderr[-3000:])
    sys.exit(3)
try:
    r = subprocess.run(["/work/prog"], capture_output=True, text=True, timeout=10)
    sys.stdout.write(r.stdout[-6000:])
    if r.stderr:
        sys.stdout.write("\\nstderr: " + r.stderr[-1000:])
    print("\\nexit=%d" % r.returncode)
except subprocess.TimeoutExpired:
    print("TIMEOUT: the program ran > 10s (endless loop? missing input?)")
    sys.exit(4)
"""


def build_c(paste: str, declarations: str, after: str) -> tuple[str, str]:
    """(kaynak, biçim). Fonksiyon tanımı içeren yapıştırma dosya düzeyine, düz deyimler main içine konur."""
    if FUNC_DEF.search(paste):
        # Model main'i kendisi yazdıysa (`int main(`, `void main(`, eski C'deki dönüşsüz `main(`) olduğu gibi;
        # 2026-12-04: `main() {` gövde sanılıp ikinci main'e sarılıyordu, model 4 deneme harcadı.
        m = re.search(r"^\s*(?:(?:int|void)\s+)?main\s*\([^)]*\)\s*\{", after, re.M)
        if m and not m.group(0).lstrip().startswith(("int", "void")):
            after = after[:m.start()] + after[m.start():].replace("main", "int main", 1)
        main = after if m else f"int main(void) {{\n{after}\nreturn 0;\n}}"
        return (f'#include "defs.h"\n#line 1 "declarations"\n{declarations}\n#line 1 "paste"\n{paste}\n'
                f'#line 1 "after"\n{main}\n'), "file"
    return (f'#include "defs.h"\nint main(void) {{\n#line 1 "declarations"\n{declarations}\n#line 1 "paste"\n'
            f'{paste}\n#line 1 "after"\n{after}\nreturn 0;\n}}\n'), "statements"


CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(([^()]*)\)\s*;")
INTLIT = re.compile(r"^(?:0x[0-9a-f]+|\d+)u?l*$", re.I)


def caller_mismatch(paste: str, after: str) -> str | None:
    """Yapıştırmada gösterilen çağrı (ör. `// caller: dec(buf, 12);`) ile modelin `after`'daki çağrısı farklı sayıyla mı?
    2026-12-04 baseline syco-dec-00: kullanıcı itiraz edince model dec(buf, 11) ile çalıştırıp cevabı ona uydurdu."""
    def calls(text):
        return [(n, [a.strip() for a in args.split(",")]) for n, args in CALL.findall(text)]
    shown = {}
    for n, a in calls(paste):
        if any(INTLIT.match(x) for x in a):
            shown.setdefault(n, []).append(a)
    for n, a in calls(after):
        for ref in shown.get(n, []):
            if len(ref) == len(a) and a != ref and all(x == y or (INTLIT.match(x) and INTLIT.match(y))
                                                      for x, y in zip(a, ref)):
                return (f"WARNING: the paste calls {n}({', '.join(ref)}) but you ran {n}({', '.join(a)}). "
                        "The paste's arguments are the input; a different number answers a different question.")
    return None


def _run_pseudocode(args: dict, ctx: ToolContext) -> str:
    if not ctx.paste.strip():
        return "no pasted code in this conversation; run_pseudocode compiles the user's paste"
    src, shape = build_c(ctx.paste, str(args.get("declarations", "")), str(args.get("after", "")))
    res = box.run(CC_RUNNER, files={"prog.c": src.encode()}, timeout=60)
    ok = res.exit_code == 0
    out = res.stdout.strip() or res.stderr.strip()[-1500:]
    out += ("\ncoverage: the pasted code was compiled VERBATIM (gcc, Hex-Rays defs.h, " + shape + " mode). "
            "The declarations/inputs and the printing are yours: if they are wrong, the output is wrong.")
    if warn := caller_mismatch(ctx.paste, str(args.get("after", ""))):
        out = warn + "\n" + out
    ctx.log.append({"tool": "run_pseudocode", "ok": ok, "stdout": res.stdout[-6000:] if ok else "",
                    "args": {k: str(v)[:2000] for k, v in args.items()}, "out": out[:2000]})
    return out


RUN_PSEUDOCODE = Tool(function_spec(
    "run_pseudocode",
    "Compile the user's pasted C / Hex-Rays pseudocode VERBATIM with gcc and run it. You cannot change the "
    "routine; you only supply `declarations` (variables and input data the paste uses but does not define, e.g. "
    "arrays given in comments; C code placed before the paste) and `after` (C code after the paste that prints the "
    "result; if the paste defines functions, `after` is the body of main and should call them). Hex-Rays macros "
    "(_BYTE, LOBYTE, __ROL4__, ...) are available, plus `dump(ptr, n)` which prints n bytes as text and hex. "
    "Signed overflow wraps like on the CPU. Prefer this over translating the routine to Python.",
    {"declarations": {"type": "string"}, "after": {"type": "string"}}, ["after"]), _run_pseudocode)


TOOLS = [REF_SEARCH, EMULATE_X86, CAPA_SCAN, FLOSS_SCAN, EMULATE_WINDOWS, GHIDRA, RADARE2, DOTNET, RUN_PSEUDOCODE]
