"""T1 referans paketi: lokal, salt okunur, SQLite FTS5.

Kaynaklar (güven sırası notlardaki gibi; küçük sayı = daha güvenilir):
  2 resmi doküman / SDK          (henüz yok; gerçek SDK sonra)
  3 phnt                         undocumented NTAPI, topluluk tarafından reverselenmiş
  4 mingw-w64 header'ları        yeniden yazım, resmi SDK değil
  - capa kuralları, MITRE ATT&CK teknik tespiti için (tier 0 = sınıflandırma verisi)

Kurulum: python -I -m asistan.packs.re.refpack build
Arama:   python -I -m asistan.packs.re.refpack search "NtCreateSection"
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from ... import envvars

ROOT = Path(envvars.get("REFPACK", "/data/llm/refpack"))
SRC = ROOT / "src"
DB = ROOT / "refpack.sqlite"

SOURCES = {
    "sdm": (2, "Intel SDM komut referansı (2017 sürümü, x86doc HTML dönüşümü)"),
    "phnt": (3, "phnt (undocumented NTAPI, topluluk tarafından reverselenmiş)"),
    "mingw": (4, "mingw-w64 header (yeniden yazım, resmi Windows SDK değil)"),
    "capa": (0, "capa kuralı (teknik tespiti)"),
    "attack": (0, "MITRE ATT&CK"),
}

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MAX_CHUNK = 6000


@dataclass
class Hit:
    source: str
    tier: int
    label: str
    path: str
    line: int
    symbols: str
    body: str

    def cite(self) -> str:
        return f"[{self.label}] {self.path}:{self.line}"


# ---------------------------------------------------------------- C header parçalama

def _strip_comments_for_scan(text: str) -> str:
    """Brace/; taraması için yorumları ve string'leri aynı uzunlukta boşlukla değiştirir."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out[i:j] = " " * (j - i)
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out[i:j] = [c if c == "\n" else " " for c in text[i:j]]
            i = j
        elif text[i] in "\"'":
            q = text[i]
            j = i + 1
            while j < n and text[j] != q and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j, n)
            out[i + 1:j] = [c if c == "\n" else " " for c in text[i + 1:j]]
            i = j + 1
        else:
            i += 1
    return "".join(out)


def _symbols_of(stmt: str) -> list[str]:
    s = _strip_comments_for_scan(stmt)
    syms: list[str] = []
    m = re.match(r"\s*#\s*define\s+([A-Za-z_]\w*)", s)
    if m:
        return [m.group(1)]
    # typedef struct _X {...} X, *PX;  -> _X, X, PX
    m = re.search(r"\b(?:struct|union|enum)\s+([A-Za-z_]\w*)", s)
    if m:
        syms.append(m.group(1))
    if "}" in s:
        tail = s[s.rfind("}") + 1:]
        syms += [t for t in IDENT.findall(tail) if t not in ("const", "volatile")]
    # fonksiyon prototipi: ( öncesindeki son tanımlayıcı
    for m in re.finditer(r"([A-Za-z_]\w*)\s*\(", s.split("{", 1)[0]):
        name = m.group(1)
        if name not in ("NTAPI", "WINAPI", "__stdcall", "__cdecl", "_Function_class_", "DECLSPEC_IMPORT",
                        "sizeof", "defined", "if", "while", "FIELD_OFFSET", "C_ASSERT"):
            syms.append(name)
    # typedef X Y;
    m = re.match(r"\s*typedef\s+[^;{(]*?\b([A-Za-z_]\w*)\s*;", s)
    if m:
        syms.append(m.group(1))
    seen, res = set(), []
    for x in syms:
        if x not in seen and not x.startswith("_In") and not x.startswith("_Out"):
            seen.add(x)
            res.append(x)
    return res


def split_header(text: str) -> list[tuple[int, str]]:
    """Header'ı üst seviye ifadelere böler: #define satırları, prototipler, struct/typedef blokları.
    Hemen önündeki yorum bloğu ifadeye eklenir (phnt'de doküman linkleri orada)."""
    scan = _strip_comments_for_scan(text)
    chunks: list[tuple[int, str]] = []
    lines = text.split("\n")
    scan_lines = scan.split("\n")
    i = 0
    depth = 0
    start = None
    pending_comment_start = None
    if_stack: list[int] = []
    while i < len(lines):
        sl = scan_lines[i].strip()
        raw = lines[i].strip()
        # Preprocessor dalları: #if/#else'in iki kolu da aynı '{'yu açabiliyor; her kolda
        # derinliği #if'teki değerden başlat ki sayaç kaymasın.
        m = re.match(r"#\s*(if|ifdef|ifndef|elif|else|endif)\b", sl)
        if m:
            kw = m.group(1)
            if kw.startswith("if"):
                if_stack.append(depth)
            elif kw in ("elif", "else") and if_stack:
                depth = if_stack[-1]
            elif kw == "endif" and if_stack:
                if_stack.pop()
            if depth != 0 or start is not None:
                i += 1
                continue
        elif depth > 0 and sl.startswith("#"):
            i += 1
            continue
        if depth == 0 and sl.startswith("#"):
            if start is not None:
                pending = "\n".join(scan_lines[start:i])
                if pending.count("(") != pending.count(")"):
                    i += 1  # prototip argümanları içinde #if: ifadeye devam
                    continue
                # noktalı virgülsüz makro çağrısı (DECLARE_HANDLE(X) gibi): kendi parçası olsun
                chunks.append((start + 1, "\n".join(lines[start:i])))
                start = None
            j = i
            while lines[j].rstrip().endswith("\\") and j + 1 < len(lines):
                j += 1
            if re.match(r"#\s*define\s+\w+[ \t(]", sl) and not re.match(r"#\s*define\s+_\w*_H_?\s*$", sl):
                s0 = pending_comment_start if pending_comment_start is not None else i
                chunks.append((s0 + 1, "\n".join(lines[s0:j + 1])))
            pending_comment_start = None
            i = j + 1
            continue
        if depth == 0 and start is None:
            if not sl:
                if raw.startswith("//") or raw.startswith("/*") or raw.startswith("*"):
                    if pending_comment_start is None:
                        pending_comment_start = i
                else:
                    pending_comment_start = None
                i += 1
                continue
            if sl in ("{", "}") or raw.startswith('extern "C"') or raw.startswith("EXTERN_C_") or raw.startswith("__BEGIN_DECLS"):
                i += 1
                continue
            start = pending_comment_start if pending_comment_start is not None else i
            pending_comment_start = None
        for ch in scan_lines[i]:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
        if start is not None and depth == 0 and sl.endswith(";"):
            chunks.append((start + 1, "\n".join(lines[start:i + 1])))
            start = None
        elif start is not None and depth == 0 and i - start > 400:
            start = None  # tanınmayan yapı; kaybolma
        i += 1
    return chunks


# ---------------------------------------------------------------- build

def _schema(db: sqlite3.Connection) -> None:
    db.executescript("""
        DROP TABLE IF EXISTS docs; DROP TABLE IF EXISTS docs_fts; DROP TABLE IF EXISTS syms;
        CREATE TABLE docs(id INTEGER PRIMARY KEY, source TEXT, tier INT, path TEXT, line INT,
                          symbols TEXT, body TEXT);
        CREATE TABLE syms(sym TEXT, doc INT);
        CREATE VIRTUAL TABLE docs_fts USING fts5(symbols, body, content='docs', content_rowid='id',
                                                tokenize="unicode61 tokenchars '_'");
    """)


def _add(db, source, path, line, symbols, body):
    tier = SOURCES[source][0]
    cur = db.execute("INSERT INTO docs(source,tier,path,line,symbols,body) VALUES(?,?,?,?,?,?)",
                     (source, tier, path, line, " ".join(symbols), body))
    db.executemany("INSERT INTO syms VALUES(?,?)", [(s.lower(), cur.lastrowid) for s in symbols])


def _index_headers(db, source, base: Path, files):
    n = 0
    for f in files:
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        rel = str(f.relative_to(base))
        for line, body in split_header(text):
            syms = _symbols_of(body)  # semboller kesmeden önce (büyük struct'ların adı sonda)
            if len(body) > MAX_CHUNK:
                body = body[:MAX_CHUNK] + "\n/* ...kesildi... */\n" + body[-800:]
            if syms:
                _add(db, source, rel, line, syms, body)
                n += 1
    return n


def _index_capa(db) -> int:
    base = SRC / "capa-rules"
    n = 0
    for f in sorted(base.rglob("*.yml")):
        if ".github" in f.parts:
            continue
        text = f.read_text(errors="replace")
        m = re.search(r"^\s+name:\s*(.+)$", text, re.M)
        name = m.group(1).strip() if m else f.stem
        attck = re.findall(r"\[(T\d{4}(?:\.\d{3})?)\]", text)
        apis = sorted(set(re.findall(r"api:\s*([\w.:]+)", text)))
        syms = [name.replace(" ", "_")] + attck + apis
        _add(db, "capa", str(f.relative_to(base)), 1, syms, text[:MAX_CHUNK])
        n += 1
    return n


def _index_attack(db) -> int:
    data = json.loads((SRC / "attack" / "enterprise-attack.json").read_text())
    n = 0
    for o in data["objects"]:
        if o.get("type") != "attack-pattern" or o.get("revoked") or o.get("x_mitre_deprecated"):
            continue
        ext = next((r for r in o.get("external_references", []) if r.get("source_name") == "mitre-attack"), None)
        if not ext:
            continue
        tid = ext["external_id"]
        tactics = ", ".join(p["phase_name"] for p in o.get("kill_chain_phases", []))
        body = f"{tid} {o['name']}\nTaktik: {tactics}\nURL: {ext.get('url','')}\n\n{o.get('description','')}"
        _add(db, "attack", f"enterprise-attack/{tid}", 1, [tid, o["name"].replace(" ", "_")], body[:MAX_CHUNK])
        n += 1
    return n


def _index_sdm(db) -> int:
    """Intel SDM cilt 2 (komut referansı), HJLebbink/x86doc HTML'inden. Her komut sayfası bir ya da birkaç parça."""
    import html as _html
    base = SRC / "x86doc" / "html"
    n = 0
    for f in sorted(base.glob("*.html")):
        raw = f.read_text(errors="replace")
        raw = re.sub(r"(?i)</(?:p|h\d|tr|li|pre|table)>|<br\s*/?>", "\n", raw)
        raw = re.sub(r"(?i)</t[dh]>", " | ", raw)
        text = _html.unescape(re.sub(r"<[^>]+>", "", raw))
        text = "\n".join(l.strip() for l in text.splitlines() if l.strip())
        mnems = [m for m in re.split(r"[_/]", f.stem) if m and m.isupper()]
        syms = mnems
        for k in range(0, len(text), MAX_CHUNK):
            _add(db, "sdm", f"{f.stem}.html", 1 + k // MAX_CHUNK, syms, text[k:k + MAX_CHUNK])
            n += 1
    return n


def build() -> None:
    tmp = DB.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    _schema(db)
    phnt = SRC / "phnt"
    counts = {"phnt": _index_headers(db, "phnt", phnt, sorted(phnt.glob("*.h")))}
    inc = SRC / "mingw-w64" / "mingw-w64-headers" / "include"
    counts["mingw"] = _index_headers(db, "mingw", inc, sorted(p for p in inc.rglob("*.h")))
    counts["sdm"] = _index_sdm(db)
    counts["capa"] = _index_capa(db)
    counts["attack"] = _index_attack(db)
    db.execute("INSERT INTO docs_fts(rowid, symbols, body) SELECT id, symbols, body FROM docs")
    db.execute("CREATE INDEX syms_i ON syms(sym)")
    db.commit()
    db.execute("VACUUM")
    db.close()
    tmp.replace(DB)
    print(json.dumps(counts))


# ---------------------------------------------------------------- arama

def _row_to_hit(r) -> Hit:
    return Hit(r[0], r[1], SOURCES[r[0]][1], r[2], r[3], r[4], r[5])


def available() -> bool:
    """Refpack kurulmamışsa (temiz klon) RE paketi çalışmaya devam eder: aramalar boş döner, sembol kontrolleri
    devre dışı kalır ("tanımsız" yanlış alarmı vermesin diye). Kurulum: `python -I -m asistan.packs.re.refpack build`."""
    return DB.exists()


NOT_INSTALLED = ("The local reference pack is not installed on this system, so nothing could be looked up. Say that "
                 "the source could not be checked; do not answer from memory as if you had looked it up.")


def search(query: str, limit: int = 5, sources: list[str] | None = None) -> list[Hit]:
    if not available():
        return []
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cols = "d.source, d.tier, d.path, d.line, d.symbols, d.body"
    src_filter = ""
    params_src: list = []
    if sources:
        src_filter = f" AND d.source IN ({','.join('?' * len(sources))})"
        params_src = list(sources)
    hits: list[Hit] = []
    seen = set()
    # 1) tam sembol eşleşmesi önce (en güvenilir kaynak önde: phnt, sonra mingw)
    q = query.strip()
    if IDENT.fullmatch(q) or re.fullmatch(r"T\d{4}(\.\d{3})?", q):
        rows = db.execute(
            f"SELECT {cols}, d.id FROM syms s JOIN docs d ON d.id = s.doc WHERE s.sym = ?{src_filter} "
            "ORDER BY CASE WHEN d.tier = 0 THEN 9 ELSE d.tier END, length(d.body) DESC LIMIT ?",
            [q.lower(), *params_src, limit]).fetchall()
        for r in rows:
            if r[6] not in seen:  # aynı parça birden çok sembolle eşleşebilir
                seen.add(r[6])
                hits.append(_row_to_hit(r))
    # 2) FTS
    if len(hits) < limit:
        terms = [t for t in re.findall(r"[\w.]+", q) if len(t) > 1]
        if terms:
            fts_q = " OR ".join(f'"{t}"' for t in terms)
            rows = db.execute(
                f"SELECT {cols}, d.id FROM docs_fts f JOIN docs d ON d.id = f.rowid "
                f"WHERE docs_fts MATCH ?{src_filter} ORDER BY bm25(docs_fts, 5.0, 1.0) LIMIT ?",
                [fts_q, *params_src, limit * 3]).fetchall()
            for r in rows:
                if r[6] not in seen and len(hits) < limit:
                    seen.add(r[6])
                    hits.append(_row_to_hit(r))
    db.close()
    return hits


def format_hits(hits: list[Hit], max_body: int = 2500) -> str:
    if not hits:
        return "Sonuç yok."
    out = []
    for h in hits:
        body = h.body if len(h.body) <= max_body else h.body[:max_body] + "\n...[kesildi]"
        out.append(f"### {h.cite()}\nsemboller: {h.symbols}\n```\n{body}\n```")
    return "\n\n".join(out)


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    elif sys.argv[1:2] == ["search"]:
        print(format_hits(search(" ".join(sys.argv[2:]))))
