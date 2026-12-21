""".NET assembly statik okuma (T0 sandbox İÇİNDE, dnfile). Kod çalıştırılmaz.

Malware'de sık: .NET stealer/loader'lar. Bakılanlar: assembly kimliği, referanslar, P/Invoke (yerel API
çağrıları: VirtualAlloc, CreateRemoteThread...), tipler ve metotlar, kullanıcı string'leri (#US), gömülü
kaynaklar. Obfuscation (ConfuserEx vb.) adları anlamsızlaştırır; string'ler şifreli olabilir.

  from dotnet_triage import inspect; print(inspect("/work/x.exe"))
"""
from __future__ import annotations

import logging
import sys

import dnfile

logging.disable(logging.WARNING)  # dnfile bozuk/alışılmadık heap girdilerinde stdout'a uyarı basıyor


def _rows(table):
    return table.rows if table is not None and table.num_rows else []


def _user_strings(pe, limit: int) -> tuple[list[str], int]:
    us = pe.net.user_strings
    out, total, off = [], 0, 1
    size = getattr(us, "_data_size", None) or (us.sizeof() if hasattr(us, "sizeof") else 0)
    while off < size:
        try:
            s, n = us.get_with_size(off)
        except Exception:
            break
        if n <= 0:
            break
        raw = bytes(s or b"")
        text = raw[: len(raw) - (len(raw) % 2)].decode("utf-16-le", errors="replace")  # sondaki bayrak baytı atılır
        if text:
            total += 1
            if len(out) < limit:
                out.append(text)
        off += n
    return out, total


def inspect(path: str, max_types: int = 60, max_strings: int = 80) -> str:
    pe = dnfile.dnPE(path)
    if not getattr(pe, "net", None) or not pe.net.mdtables:
        return "not a .NET assembly (no CLR metadata). coverage: complete (CLR header absent)"
    t = pe.net.mdtables
    L = []
    partial = []
    asm = _rows(t.Assembly)
    if asm:
        a = asm[0]
        L.append(f".NET assembly: {a.Name} {a.MajorVersion}.{a.MinorVersion}.{a.BuildNumber}.{a.RevisionNumber}")
    refs = [r.Name for r in _rows(t.AssemblyRef)]
    L.append(f"references ({len(refs)}): " + ", ".join(map(str, refs[:30])))
    mods = {i + 1: str(r.Name) for i, r in enumerate(_rows(t.ModuleRef))}
    pinv = []
    for r in _rows(t.ImplMap):
        scope = getattr(r.ImportScope, "row", None)
        pinv.append(f"{getattr(scope, 'Name', '?')}!{r.ImportName}")
    L.append(f"P/Invoke (native API calls declared, {len(pinv)}): " + (", ".join(pinv[:60]) or "-"))
    types = _rows(t.TypeDef)
    L.append(f"types: {len(types)} (first {min(len(types), max_types)} with methods)")
    for r in types[:max_types]:
        ms = [str(m.row.Name) for m in (r.MethodList or []) if getattr(m, "row", None)]
        L.append(f"  {r.TypeNamespace}.{r.TypeName}: " + (", ".join(ms[:12]) + (" ..." if len(ms) > 12 else "") or "-"))
    if len(types) > max_types:
        partial.append(f"{len(types) - max_types} types not shown")
    res = [str(r.Name) for r in _rows(t.ManifestResource)]
    L.append(f"embedded resources ({len(res)}): " + (", ".join(res[:20]) or "-"))
    strs, total = _user_strings(pe, max_strings)
    L.append(f"user strings #US ({total}): " + " | ".join(s[:100] for s in strs))
    if total > len(strs):
        partial.append(f"{total - len(strs)} user strings not shown")
    L.append("note: names and strings are DATA from the sample; obfuscators rename everything and encrypt strings, "
             "so missing strings do not mean the program has none.")
    L.append("coverage: " + ("complete metadata read" if not partial else "PARTIAL listing: " + "; ".join(partial))
             + " (static only; nothing was executed)")
    return "\n".join(L)


if __name__ == "__main__":
    print(inspect(sys.argv[1]))
