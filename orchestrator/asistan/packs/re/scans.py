"""Yavaş deterministik RE araçları: capa (yetenek tespiti) ve FLOSS (gizlenmiş string'ler). T0'da çalışır.

İkisi de vivisect ile tam analiz yapıyor; küçük örneklerde dakika altı, oyun exe'si gibi büyük dosyalarda
çok dakika sürüyor. Bu yüzden:
- sonuç dosyanın sha256'sına göre `state/cache/` altında saklanır;
- araç olarak çağrılınca zaman sınırı var (aşarsa model `starfruit scan` önerir);
- `starfruit scan DOSYA` sınırsız (30 dk) çalışıp önbelleği doldurur; önbellekte sonuç varsa triyaja eklenir.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

from ...core import sandbox
from ... import envvars

REFPACK = Path(envvars.get("REFPACK", "/data/llm/refpack")) / "src"
CAPA_RULES = REFPACK / "capa-rules"
CAPA_SIGS = REFPACK / "capa-sigs"
CACHE = Path(envvars.get("STATE", "/data/llm/state")) / "cache"
BIN = sandbox.VENV / "bin"

_RUNNER = """
import subprocess, sys
p = subprocess.run({cmd!r}, capture_output=True, text=True)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr[-2000:])
sys.exit(p.returncode)
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _cache_path(data: bytes, tool: str) -> Path:
    return CACHE / f"{_sha(data)}.{tool}.json"


def cached(data: bytes, tool: str) -> dict | None:
    p = _cache_path(data, tool)
    return json.loads(p.read_text()) if p.exists() else None


def _run(tool: str, name: str, data: bytes, timeout: int) -> tuple[dict | None, str]:
    """(json sonuç, hata/durum metni)."""
    if (c := cached(data, tool)) is not None:
        return c, "cached"
    base = Path(name).name
    if tool == "capa":
        cmd = [str(BIN / "capa"), "-q", "-j", "-r", str(CAPA_RULES), "-s", str(CAPA_SIGS), f"/work/{base}"]
        binds = (str(CAPA_RULES), str(CAPA_SIGS))
    else:  # floss: statik string'leri triyaj zaten veriyor; burada sadece gizlenmiş olanlar
        cmd = [str(BIN / "floss"), "-q", "-j", "--only", "stack", "tight", "decoded", "--", f"/work/{base}"]
        binds = ()
    res = sandbox.run_python(_RUNNER.format(cmd=cmd), files={base: data}, timeout=timeout, memory="6G",
                             cpu_quota="100%", ro_binds=binds, clip=False)
    if res.timed_out:
        return None, f"TIMEOUT after {timeout}s"
    try:
        doc = json.loads(res.stdout)
    except json.JSONDecodeError:
        return None, f"exit={res.exit_code} {res.stderr.strip()[-600:]}"
    CACHE.mkdir(parents=True, exist_ok=True)
    _cache_path(data, tool).write_text(json.dumps(doc))
    return doc, "ok"


def summarize_capa(doc: dict, limit: int = 60) -> str:
    groups: dict[str, list[str]] = defaultdict(list)
    for name, r in doc.get("rules", {}).items():
        meta = r.get("meta", {})
        ns = meta.get("namespace") or "(no namespace)"
        if meta.get("lib") or ns.startswith("internal") or meta.get("is_subscope_rule"):
            continue
        attack = ", ".join(a.get("id", "") for a in meta.get("attack", []) if a.get("id"))
        n = len(r.get("matches", []))
        groups[ns.split("/")[0]].append(f"{name} [{ns}]" + (f" ATT&CK {attack}" if attack else "") +
                                         (f" ({n} matches)" if n > 1 else ""))
    lines, total = [], sum(len(v) for v in groups.values())
    for top in sorted(groups):
        for item in sorted(groups[top]):
            if len(lines) >= limit:
                break
            lines.append("  " + item)
    head = (f"capa: {total} capabilities matched (rules: capa-rules, library functions excluded). A match means code "
            "with that pattern exists somewhere in the file, often in statically linked libraries (CRT, zlib, "
            "image codecs) or in ordinary features; it does not show intent and does not show that the code runs. "
            "Judge each one against the other evidence before calling anything suspicious.")
    return head + ("\n" + "\n".join(lines) if lines else "") + \
        (f"\n  ... (+{total - len(lines)} more)" if total > len(lines) else "")


def summarize_floss(doc: dict, limit: int = 60) -> str:
    st = doc.get("strings", {})
    out = []
    for key, label in (("decoded_strings", "decoded"), ("stack_strings", "stack"), ("tight_strings", "tight")):
        items = st.get(key, [])
        vals = [i.get("string", "") for i in items if i.get("string")]
        out.append(f"  {label} ({len(vals)}): " + (" | ".join(v[:80] for v in vals[: limit // 3]) or "-"))
    return "FLOSS (obfuscated strings only; static strings are in the triage):\n" + "\n".join(out)


def scan(tool: str, name: str, data: bytes, timeout: int) -> str:
    doc, status = _run(tool, name, data, timeout)
    if doc is None:
        hint = (" The file is probably too large for interactive analysis; the user can run "
                f"`starfruit scan {Path(name).name}` in the background and ask again.") if "TIMEOUT" in status else ""
        return (f"{tool} did not finish: {status}.{hint}\ncoverage: NONE: nothing was analysed, so 'no capability' "
                "or 'no hidden strings' cannot be concluded from this")
    text = summarize_capa(doc) if tool == "capa" else summarize_floss(doc)
    return text + ("\n  (cached result)" if status == "cached" else "") + "\n" + COVERAGE[tool]


COVERAGE = {
    "capa": "coverage: run finished over every function vivisect found. A missing capability only means no capa rule "
            "matched: rules do not cover everything, and packed or runtime-decrypted code is not seen.",
    "floss": "coverage: run finished (stack, tight and emulated-decoder strings). FLOSS finds decoders by heuristics; "
             "strings decoded by code it did not emulate are missed.",
}


def cached_summaries(data: bytes) -> list[str]:
    out = []
    if (c := cached(data, "capa")) is not None:
        out.append(summarize_capa(c) + "\n" + COVERAGE["capa"])
    if (f := cached(data, "floss")) is not None:
        out.append(summarize_floss(f) + "\n" + COVERAGE["floss"])
    return out
