"""Hızlı, deterministik PE triyajı. T0 sandbox içinde çalışır (pefile; ağ yok).

Harness bir PE dosyası eklendiğinde bunu kendisi çalıştırır ve çıktıyı <preanalysis> olarak modele verir.
Sebep (bir oyun exe'si denemesi): model sadece import tablosuna bakıp kesin hüküm verdi; overlay'deki 3.5 MB'lık gömülü
yükü ve DRM string'lerini hiç görmedi. Neye bakılacağını modele bırakmıyoruz.

Modelin kendi kodundan da kullanılabilir: `from pe_triage import triage; print(triage("/work/x.exe"))`
"""
from __future__ import annotations

import hashlib
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone

import pefile

MACHINES = {0x14C: "i386", 0x8664: "x86-64", 0x1C0: "ARM", 0xAA64: "ARM64"}
SUBSYS = {1: "native", 2: "GUI", 3: "console", 9: "WinCE", 10: "EFI app"}
# Bağlayıcı sürümü -> Visual Studio (yaklaşık; Rich header daha kesin ama eşleme tablosu uzun)
LINKERS = {6: "VC6", 7: "VS2002/2003", 8: "VS2005", 9: "VS2008", 10: "VS2010", 11: "VS2012", 12: "VS2013",
           14: "VS2015+"}
STR_ASCII = re.compile(rb"[\x20-\x7e]{6,}")
STR_WIDE = re.compile(rb"(?:[\x20-\x7e]\x00){6,}")
CATEGORIES = [  # sıra = öncelik (string bütçesi önce bunlara gider)
    ("url", re.compile(r"(?i)\b(?:https?|ftp)://[^\s\"'<>]+")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")),
    ("licensing/protection", re.compile(r"(?i)drm|licen[cs]|trial|regist(?:er|ration)|serial|activat|crack|protect|"
                                        r"steam|unlock|purchase|\bbuy|anti.?debug|debugger")),
    ("registry", re.compile(r"(?i)\b(?:HKEY_|HKLM|HKCU|SOFTWARE\\|SYSTEM\\CurrentControlSet)")),
    ("marker", re.compile(r"BUILDINFO|[A-Z]{6,}MARKER|^[!?#@][A-Za-z_]\w{5,}[!?#@]$")),
    ("path/file", re.compile(r"(?i)(?:[a-z]:\\|\\\\|%\w+%|\.(?:exe|dll|sys|bat|ps1|vbs|lua|xml|ini|dat|pak|cfg)\b)")),
    ("c++ class (RTTI)", re.compile(r"^\.\?A[VU]")),
    ("message", re.compile(r"(?i)\b(?:error|failed|unable|invalid|password|debug|warning)\b")),
    ("api-name (not in import table)", re.compile(r"^(?:Nt|Zw|Rtl|Ldr)[A-Z]\w+$|^(?:Get|Set|Create|Open|Read|Write|"
                                                  r"Load|Virtual|Reg|Query|Enum|Is)[A-Z]\w+(?:A|W|Ex|ExA|ExW)?$")),
]
PE_SIG = re.compile(rb"MZ.{58}", re.S)


def entropy(b: bytes) -> float:
    if not b:
        return 0.0
    n = len(b)
    return -sum(c / n * math.log2(c / n) for c in Counter(b).values())


class Off(int):
    """Hex olarak yazdırılan ofset. Model ondalık listeyi görüp başına 0x koyuyordu (1733026 -> "0x1733026")."""

    def __repr__(self) -> str:
        return hex(self)

    __str__ = __repr__


def embedded_pes(data: bytes, base: int = 0, limit: int = 5) -> list[int]:
    """`MZ` + geçerli e_lfanew -> `PE\\0\\0` olan ofsetler (Off: hex yazdırılır)."""
    out = []
    for m in PE_SIG.finditer(data):
        off = m.start()
        lfanew = int.from_bytes(data[off + 0x3C: off + 0x40], "little")
        if 0 < lfanew < 0x1000 and data[off + lfanew: off + lfanew + 4] == b"PE\0\0":
            out.append(Off(base + off))
            if len(out) >= limit:
                break
    return out


def strings(data: bytes) -> list[str]:
    out = [m.group().decode() for m in STR_ASCII.finditer(data)]
    out += [m.group().decode("utf-16le") for m in STR_WIDE.finditer(data)]
    return out


def triage(path: str, max_strings: int = 70) -> str:
    data = open(path, "rb").read()
    L = [f"file: {path.split('/')[-1]}  size={len(data)}  sha256={hashlib.sha256(data).hexdigest()}"]
    try:
        pe = pefile.PE(data=data, fast_load=False)
    except pefile.PEFormatError as e:
        return "\n".join(L + [f"not a valid PE: {e}"])
    fh, oh = pe.FILE_HEADER, pe.OPTIONAL_HEADER
    ts = datetime.fromtimestamp(fh.TimeDateStamp, timezone.utc).strftime("%Y-%m-%d")
    kind = "DLL" if fh.Characteristics & 0x2000 else "EXE"
    dotnet = oh.DATA_DIRECTORY[14].VirtualAddress != 0
    L.append(f"type: PE{'32+' if oh.Magic == 0x20B else '32'} {kind} {MACHINES.get(fh.Machine, hex(fh.Machine))} "
             f"subsystem={SUBSYS.get(oh.Subsystem, oh.Subsystem)}" + ("  .NET (CLR header present)" if dotnet else ""))
    if dotnet:
        L.append("  note: .NET assembly: the native imports and x86 code below say little; use dotnet_inspect for "
                 "types, methods, P/Invoke and user strings (Ghidra/radare2 do not decompile CIL)")
    L.append(f"compile timestamp (header, can be forged): {ts}  linker={oh.MajorLinkerVersion}.{oh.MinorLinkerVersion}"
             f" (~{LINKERS.get(oh.MajorLinkerVersion, '?')})")
    rich = pe.parse_rich_header()
    if rich:
        L.append(f"rich header: present, {len(rich.get('values', [])) // 2} entries")
    sec_dir = oh.DATA_DIRECTORY[4]
    L.append(f"authenticode signature: {'present' if sec_dir.VirtualAddress else 'none'}")
    ep = oh.AddressOfEntryPoint
    L.append(f"entry point RVA: {ep:#x}")
    L.append("sections (name, vaddr, vsize, rawsize, entropy, flags):")
    for s in pe.sections:
        name = s.Name.rstrip(b"\0").decode(errors="replace")
        ent = entropy(s.get_data())
        ch = s.Characteristics
        flags = ("R" if ch & 0x40000000 else "-") + ("W" if ch & 0x80000000 else "-") + ("X" if ch & 0x20000000 else "-")
        notes = []
        if s.contains_rva(ep):
            notes.append("entry point here")
        if ent > 7.2:
            notes.append("high entropy: compressed/encrypted?")
        if s.SizeOfRawData == 0 and s.Misc_VirtualSize > 0:
            notes.append("no raw data (unpacked at runtime?)")
        if flags == "RWX":
            notes.append("writable+executable")
        L.append(f"  {name:<8} {s.VirtualAddress:#08x} {s.Misc_VirtualSize:>9} {s.SizeOfRawData:>9} {ent:4.2f} {flags}"
                 + (f"  <- {'; '.join(notes)}" if notes else ""))
    imps = getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
    total = sum(len(e.imports) for e in imps)
    L.append(f"imports: {len(imps)} DLLs, {total} functions")
    names_all = set()
    for e in imps:
        names = [(i.name.decode(errors="replace") if i.name else f"ord{i.ordinal}") for i in e.imports]
        names_all.update(names)
        shown = ", ".join(names[:25]) + (f", ... (+{len(names) - 25})" if len(names) > 25 else "")
        L.append(f"  {e.dll.decode(errors='replace')} ({len(names)}): {shown}")
    dyn = [n for n in ("LoadLibraryA", "LoadLibraryW", "LoadLibraryExA", "LoadLibraryExW", "GetProcAddress")
           if n in names_all]
    if dyn:
        L.append(f"  note: {', '.join(dyn)} imported -> more APIs/DLLs may be resolved at runtime; the import "
                 "table is not the full list of what the program uses")
    exps = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
    if exps:
        en = [x.name.decode(errors="replace") for x in exps.symbols if x.name]
        L.append(f"exports: {len(exps.symbols)} ({', '.join(en[:15])}{', ...' if len(en) > 15 else ''})")
    vi = {}
    for fi in getattr(pe, "FileInfo", []) or []:
        for entry in fi:
            for st in getattr(entry, "StringTable", []) or []:
                for k, v in st.entries.items():
                    vi[k.decode(errors="replace")] = v.decode(errors="replace")
    if vi:
        L.append("version info: " + "; ".join(f"{k}={v}" for k, v in vi.items() if v.strip()))
    ov_off = pe.get_overlay_data_start_offset()
    if ov_off is not None and ov_off < len(data):
        ov = data[ov_off:]
        head = ov[:32]
        L.append(f"overlay: offset={ov_off:#x} size={len(ov)} ({len(ov) * 100 // len(data)}% of file) "
                 f"entropy={entropy(ov):.2f}")
        if sec_dir.VirtualAddress:  # güvenlik dizininde adres bir dosya ofsetidir
            so, sz = sec_dir.VirtualAddress, sec_dir.Size
            if so == ov_off and so + sz >= len(data) - 8:
                L.append("  the overlay is exactly the Authenticode signature (normal for signed files)")
            elif ov_off <= so < len(data):
                L.append(f"  Authenticode signature occupies {so:#x}..{so + sz:#x}; the other "
                         f"{so - ov_off} bytes before it are extra appended data")
        L.append(f"  first bytes: {head.hex()}  |{''.join(chr(c) if 32 <= c < 127 else '.' for c in head)}|")
        emb = embedded_pes(ov, ov_off)
        L.append(f"  embedded PE headers in overlay: {[hex(x) for x in emb] or 'none found'}")
    else:
        L.append("overlay: none")
    emb_body = [x for x in embedded_pes(data[0x200: ov_off or len(data)], 0x200)]
    if emb_body:
        L.append(f"embedded PE headers inside the image (resources/data): {[hex(x) for x in emb_body]}")
    body = data[: ov_off or len(data)]
    ss = strings(body)
    L.append(f"strings (>=6 chars, ascii+utf16le, image only): {len(ss)} total. Selected by category "
             "(harness regex heuristics, not a judgement):")
    seen, cats = set(names_all), {}  # import tablosunda zaten görünen adları tekrar listeleme
    for s in ss:
        if s in seen:
            continue
        for cat, rx in CATEGORIES:
            if rx.search(s):
                cats.setdefault(cat, []).append(s)
                seen.add(s)
                break
    budget = max_strings
    for cat, _ in CATEGORIES:
        items = cats.get(cat, [])
        if not items or budget <= 0:
            continue
        take = items[: max(3, min(len(items), 12 if cat.startswith(("licensing", "marker", "url")) else budget // 4))]
        budget -= len(take)
        L.append(f"  [{cat}] ({len(items)}): " + " | ".join(t[:100] for t in take))
    if ov_off is not None and ov_off < len(data):
        os_ = strings(data[ov_off:])
        L.append(f"strings in overlay: {len(os_)} total; first: " + " | ".join(t[:80] for t in os_[:8]))
    return "\n".join(L)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(triage(p))
        print()
