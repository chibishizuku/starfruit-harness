"""İddia çıkarıcı + doğrulayıcı.

Notlardaki gibi: aynı modelin "hata ara" diye kendini eleştirmesi değil (dış sinyal olmadan işe yaramıyor,
Huang vd. 2024). Cevaptaki test edilebilir iddialar çıkarılır ve DIŞ bir sinyale gönderilir:
  - hesaplanabilir  -> her iddia için AYRI yazdırılan kontrol kodu, T0 sandbox'ta (PASS/FAIL).
                       (Tek çağrıda yazdırınca model aynı kodu tüm iddialara kopyalıyordu.)
  - referans        -> T1 referans paketinde arama + kaynağın iddiayı destekleyip desteklemediği
  - kavramsal       -> doğrulanamaz: "tahmin"

Bilinen zayıflık: kontrol kodunu da model yazıyor. Kodun gerçekten hesap yapıp yapmadığına dair basit bir
kontrol var; asıl ölçüm eval setinde.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import box, refpack
from ...core.llm import LLM

LABELS = {
    "verified": "DOĞRULANDI (çalıştırıldı)",
    "refuted": "YANLIŞ (çalıştırma sonucu tutmuyor)",
    # Kontrol kodunu cevabı yazan model yazdı: PASS/FAIL'i de yanılabilir (baseline 2026-12-04: doğru
    # cevaplardaki "YANLIŞ"ların çoğu hatalı kontrol kodundan). Deterministik olanlardan ayrı gösterilir.
    "verified_model": "DOĞRULANDI? (modelin yazdığı kontrol kodu)",
    "refuted_model": "YANLIŞ? (modelin yazdığı kontrol kodu; kod da hatalı olabilir)",
    "contradicted_model": "KAYNAKLA ÇELİŞİYOR? (yargıç model; kaynağı kendin oku)",
    "sourced": "KAYNAKLI",
    # Yargıç da model: desteği de yanılabilir. Deterministik "KAYNAKLI"dan (#define sayısal eşleşmesi) ayrı gösterilir
    # (doğrulayıcı testi, 2026-12-06: çelişki kararı `?` taşıyordu, destek kararı taşımıyordu).
    "sourced_model": "KAYNAKLI? (yargıç model; kaynağı kendin oku)",
    "contradicted": "KAYNAKLA ÇELİŞİYOR",
    "guess": "TAHMİN",
    # Deterministik ama zayıf: iddiadaki adres/sayı/semboller bu turdaki araç çıktısında geçiyor (ghidra, r2...).
    # Aracın söylediği bu; modelin yorumu (ör. "bu fonksiyon şunu yapar") bununla doğrulanmış olmaz.
    "tool_seen": "ARAÇ ÇIKTISINDA (değerler araç çıktısında geçiyor)",
    "check_error": "KONTROL EDİLEMEDİ",
}

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "kind": {"type": "string", "enum": ["computable", "reference", "conceptual"]},
                    "ref_query": {"type": "string"},
                },
                "required": ["text", "kind", "ref_query"],
            },
        }
    },
    "required": ["claims"],
}

EXTRACT_PROMPT = """Extract the testable factual claims from the ANSWER below (max 8, most important first). Each claim must be ONE specific, checkable statement with its concrete values (e.g. "the decoded string is 'abc'", "EAX is 0x10 after the snippet"). Skip filler and restatements of the question. Skip statements about where the answer's information came from (file names, line numbers, citations).

kind:
- "computable": can be decided by running code on the inputs present in CONTEXT (byte values, arithmetic, XOR/decoding results, register values after instructions, disassembly of given bytes, array lengths, hashes). The value of a NAMED Windows constant/flag/struct offset is never computable: it is "reference", even if the answer derived it with arithmetic.
- "reference": a fact about an API signature, parameter, struct field/offset, constant/flag value, x86 instruction semantics (what an instruction does to registers/flags, in general), or ATT&CK/capa technique that a header, the Intel manual or a rule file would state. For instruction semantics set ref_query to the mnemonic (e.g. "CWDE"). Set ref_query to the single best symbol or keywords (e.g. "NtCreateSection", "PAGE_EXECUTE_READWRITE").
- "conceptual": intent, purpose, "this looks like X" interpretations.
ref_query is "" unless kind is "reference".

CONTEXT (the user's question and pasted data):
{context}

ANSWER:
{answer}
"""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {"check_code": {"type": "string"}},
    "required": ["check_code"],
}

CHECK_PROMPT = """Write a self-contained Python 3 script that tests exactly ONE claim, and nothing else.
- Recompute the relevant value from the original inputs in CONTEXT. Respect every detail of the inputs (call arguments, lengths, types, widths, signedness).
- Compare the recomputed value with the specific value stated in the CLAIM. Compare numbers as integers (0x08 == 0x8 == 8), never as strings; compare strings exactly. Compare byte sequences as lists of ints (e.g. `list(data) == [0x47, 0x65]`); if the CLAIM is about a decoded string, decode only as many bytes as the code in CONTEXT actually processes.
- C integer results are fixed-width: before comparing, mask both sides (`& 0xFFFFFFFF` for 32-bit, `& 0xFFFFFFFFFFFFFFFF` for 64-bit). A negative signed value and its unsigned form are the same bits.
- Print exactly one final line: PASS if the claim holds, otherwise FAIL followed by the recomputed value.
- Run at top level (no uncalled functions). Libraries: capstone, keystone, z3.
- For any claim about assembly results, use the helper instead of the Unicorn API:
  `from re_helpers import emulate; regs = emulate(asm_text, bits=32)` -> dict like {{"eax": int, ..., "eflags": int}}.

CONTEXT:
{context}

CLAIM: {claim}
"""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "why": {"type": "string"},
        "source_index": {"type": "integer"},
        "verdict": {"type": "string", "enum": ["supported", "contradicted", "not_found"]},
    },
    "required": ["why", "source_index", "verdict"],  # sıra önemli: önce gerekçe, sonra karar
}

JUDGE_PROMPT = """Does the SOURCE text explicitly support or contradict the CLAIM? Judge only from the sources, not from your own knowledge. If the sources do not state it, answer not_found. source_index is the 0-based index of the deciding source, or -1.

CLAIM: {claim}

SOURCES:
{sources}
"""


@dataclass
class Claim:
    text: str
    kind: str
    status: str
    evidence: str

    @property
    def label(self) -> str:
        return LABELS[self.status]


_INT = re.compile(r"-?\b(?:0x[0-9a-f]+|\d+)\b", re.I)


def _same_bits(fail_line: str, claim: str) -> bool:
    """FAIL değeri negatif ve 32/64-bit karşılığı iddiadaki bir sayıysa yanlış alarm: kontrol kodu işaretli okudu
    (2026-12-04: CRC32 'abc' = 0x352441c2, kontrol -0xcadbbe3e yazdı)."""
    got = [int(x, 0) for x in _INT.findall(fail_line[4:]) if x.startswith("-")]
    claimed = {int(x, 0) for x in _INT.findall(claim) if not x.startswith("-")}
    return any(g % (1 << w) in claimed for g in got for w in (32, 64))


def _input_literals(context: str) -> tuple[set[int], set[str]]:
    """Girdideki sayılar ve string'ler: önce <paste>, yoksa soru (ön analiz blokları ve saat hariç: oradaki değerleri
    kopyalamak girdiden hesaplamak sayılmaz)."""
    m = re.search(r"<paste>\n?(.*?)\n?</paste>", context, re.S)
    src = m.group(1) if m else re.sub(r"<preanalysis.*?</preanalysis>|\[time: [^\]]*\]", " ", context, flags=re.S)
    nums = {int(x, 16) for x in re.findall(r"\b0x[0-9a-fA-F]+\b", src)}
    nums |= {int(x) for x in re.findall(r"(?<![\w.])\d{2,}(?![\w.])", src)}
    strs = {s for s in re.findall(r"[\"']([^\"'\n]{3,40})[\"']", src)}
    return nums, strs


def _looks_like_real_check(code: str, context: str = "") -> bool:
    """`print("PASS")` gibi hesap yapmayan kontrol kodlarını ele. Girdide sayı/string varsa kod en az birini kullanmalı:
    `x = 1; print("PASS" if x == 1 else "FAIL")` operatör içerdiği için geçiyordu (incelemede bulundu, 2026-12-06).
    Hâlâ sezgisel: girdiyi kullanan ama yanlış hesaplayan kod geçer; etiket bu yüzden `?` taşır."""
    body = "\n".join(l for l in code.splitlines() if l.strip() and not l.strip().startswith("#"))
    if "PASS" not in body:
        return False
    ops = re.findall(r"(==|!=|\^|<<|>>|&|\||\+|-|\*|%|\bint\(|\bhex\(|\bord\(|\bbytes|\bdecode|\.emu_start|disasm|\blen\(|\bsum\(|\bassert\b|\bstruct\.)", body)
    if not (len(ops) >= 1 and len(body.splitlines()) >= 2):
        return False
    nums, strs = _input_literals(context)
    if not nums and not strs:
        return True  # girdide sabit değer yok (ör. ekli dosya): kıyaslanacak bir şey yok
    low = body.lower()
    used_num = any(re.search(rf"(?<![0-9a-fx]){f}(?![0-9a-f])", low) for n in nums for f in (f"{n:#x}", str(n)))
    return used_num or any(s in body for s in strs)


DEFINE = re.compile(r"^\s*#\s*define\s+(\w+)\s+\(?\s*(0x[0-9A-Fa-f]+|\d+)[uUlL]*\s*\)?\s*(?:/[/*].*)?$", re.M)
UNIT_NUM = re.compile(r"%\s*\d+|\b\d+\s*(?:-\s*)?(?:bytes?|bits?|bayt|kb|mb|gb|%|kez|times|x)\b", re.I)
CLAIM_NUM = re.compile(r"(?<![\w.:])(0x[0-9A-Fa-f]+|\d{2,})(?!\w)(?!\.\d)")


def _numeric_check(text: str, query: str, hits) -> "Claim | None":
    """İddia bir sembolün değerini söylüyorsa, kaynaktaki #define ile int olarak karşılaştır (LLM'siz).
    Yargıç modeli de hex->ondalık çeviriyi kafadan yapıp aynı yanlışa düşüyordu (korelasyonlu hata)."""
    sym = query.strip()
    # Sembol iddianın kendisinde tam kelime olarak geçmeli: yoksa sorgunun gittiği BAŞKA sembolün değeri iddiayı
    # "KAYNAKLI" yapıyordu (iddia PAGE_EXECUTE_READWRITE = 0x04, sorgu PAGE_READWRITE = 0x04; doğrulayıcı testi,
    # 2026-12-06). Geçmiyorsa sayısal karar yok, yargıç modele kalır (KAYNAKLI?).
    if not re.search(rf"(?<![\w]){re.escape(sym)}(?![\w])", text):
        return None
    for h in hits:
        for m in DEFINE.finditer(h.body):
            if m.group(1) != sym:
                continue
            true_val = int(m.group(2), 0)
            # "256 byte alignment", "%67", "32-bit" değer iddiası değil (const-05: 256 hizalama 0x900000 sanıldı)
            plain = UNIT_NUM.sub(" ", text.replace(sym, ""))
            nums = [int(n, 0) for n in CLAIM_NUM.findall(plain)]
            if not nums:
                return None
            if all(n == true_val for n in nums):
                return Claim(text, "reference", "sourced", f"{h.cite()}: #define {sym} {m.group(2)} (sayısal eşleşme)")
            wrong = [n for n in nums if n != true_val]
            return Claim(text, "reference", "contradicted",
                         f"{h.cite()}: #define {sym} {m.group(2)} = {true_val}; iddiadaki {wrong} tutmuyor")
    return None


_NUM_TOK = re.compile(r"\b(0x[0-9a-f]+|[0-9][0-9a-f]*h|\d+)\b", re.I)
_SUBREG = {  # alt register -> (tam register adayları, maske, kaydırma)
    **{f"e{r}x": ([f"e{r}x", f"r{r}x"], 0xFFFFFFFF, 0) for r in "abcd"},
    **{f"{r}x": ([f"e{r}x", f"r{r}x"], 0xFFFF, 0) for r in "abcd"},
    **{f"{r}l": ([f"e{r}x", f"r{r}x"], 0xFF, 0) for r in "abcd"},
    **{f"{r}h": ([f"e{r}x", f"r{r}x"], 0xFF, 8) for r in "abcd"},
    **{f"e{r}": ([f"e{r}", f"r{r}"], 0xFFFFFFFF, 0) for r in ("si", "di", "bp", "sp")},
}


def _norm_ins(s: str) -> str:
    def num(m):
        t = m.group(1).lower()
        return str(int(t[:-1], 16) if t.endswith("h") and not t.startswith("0x") else int(t, 0) if t.startswith("0x") else int(t))
    return re.sub(r"\s+", " ", _NUM_TOK.sub(num, s.lower().replace(",", " , "))).strip()


def _reg_value(state: dict[str, int], reg: str) -> int | None:
    if reg in state:
        return state[reg]
    full, mask, shift = _SUBREG.get(reg, ([], 0, 0))
    for f in full:
        if f in state:
            return (state[f] >> shift) & mask
    return None


# Bayrak adı büyük harfle (?-i): "The value of the Carry Flag (CF)" cümlesindeki "of" OF bayrağı sanılıyordu.
FLAG_CLAIM = re.compile(r"\b((?-i:[CZSOP]F))\b[^.\n]{0,25}?(?:=\s*|\bis\s+|\bflag(?:\s+value)?\s+is\s+|:\s*)(?:([01])\b|(set|clear|cleared))", re.I)


PREFIXES = {"LOCK", "REP", "REPE", "REPZ", "REPNE", "REPNZ"}


# Aynı zamanda x86 komutu olan sıradan İngilizce kelimeler: sadece backtick içindeyse komut sayılır.
ENGLISH = {"AND", "OR", "NOT", "TEST", "CALL", "PUSH", "POP", "OUT", "IN", "INT", "LOOP", "BOUND", "ENTER", "LEAVE",
           "WAIT", "STD", "SET", "LEA", "ADD", "SUB", "MUL", "DIV", "NEG", "INC", "DEC", "RET", "HLT", "STR", "CMP"}


def _sdm_mnemonic(text: str) -> str | None:
    """Metinde geçen ve Intel SDM'de TAM sembol olan ilk x86 komutu (önekler hariç). Önce `backtick` içindekiler."""
    quoted = [w for q in re.findall(r"`([^`]+)`", text) for w in re.findall(r"[a-zA-Z][a-zA-Z0-9]{1,10}", q)]
    plain = [w for w in re.findall(r"\b[a-zA-Z][a-zA-Z0-9]{1,10}\b", text) if w.upper() not in ENGLISH]
    for tok in dict.fromkeys(quoted + plain):
        if tok.upper() in PREFIXES:
            continue
        for h in refpack.search(tok, limit=1, sources=["sdm"]):
            if tok.upper() in h.symbols.upper().split():
                return tok.upper()
    return None


def _trace_check(text: str, pre) -> "Claim | None":
    """Asm ara adım iddiası ("`shl eax, 4` sonrası EAX = 0x..") -> ön analiz iziyle LLM'siz karşılaştır.
    Model yazdığı kontrol kodlarında ara adım iddiasını kodun tamamını çalıştırıp son değerle kıyaslıyordu."""
    from .detect import MNEMONICS
    if not pre or not getattr(pre, "steps", None) or not getattr(pre, "closed", False):
        return None
    fm = FLAG_CLAIM.search(text)
    if fm and pre.flags and not re.search(r"\b(?:after|sonra)\b.{0,40}`", text, re.I):
        f = fm.group(1).upper()
        said = int(fm.group(2) or {"set": 1, "1": 1}.get((fm.group(3) or "").lower(), 0))
        if f in pre.flags:
            st = "verified" if pre.flags[f] == said else "refuted"
            return Claim(text, "computable", st, f"emülatör: son durumda {f}={pre.flags[f]}, iddia {f}={said}")
    cand = re.compile(rf"\b(?:{MNEMONICS})\b(?:[ \t]+[\w\[\]+*-]+(?:[ \t]*,[ \t]*[\w\[\]+*-]+)*)?", re.I)
    states, cur = [], {}
    for _, ch in pre.steps:
        cur = {**cur, **ch}
        states.append(cur)
    norms = [_norm_ins(i) for i, _ in pre.steps]
    match_idx, used = None, None
    for m in cand.finditer(text):
        idx = [i for i, n in enumerate(norms) if n == _norm_ins(m.group(0))]
        if idx:
            match_idx, used = idx, m
    if not match_idx:
        return None
    rest = text[:used.start()] + " " + text[used.end():]
    operands = {int(t, 16) for t in re.findall(r"0x[0-9a-fA-F]+", used.group(0))}
    vals = [int(v, 16) for v in re.findall(r"0x[0-9a-fA-F]+", rest)]
    vals = [v for v in vals if v not in operands]  # "`add eax, 0x9e7` adds 0x9E7" -> operand, iddia değil
    if not vals:
        return None
    claimed = vals[-1]
    regs = re.findall(r"\b(r[a-d]x|e[a-d]x|[a-d][xlh]|e[sd]i|e[bs]p|r[sd]i|r[bs]p|r\d{1,2}[dwb]?)\b", rest, re.I)
    ins_ops = used.group(0).split(None, 1)
    reg = (regs[-1] if regs else (ins_ops[1].split(",")[0].strip() if len(ins_ops) > 1 else "")).lower()
    got = [(i, _reg_value(states[i], reg)) for i in match_idx]
    got = [(i, v) for i, v in got if v is not None]
    if not got:
        return None
    ins = pre.steps[got[0][0]][0]
    # Döngü: aynı komut izde birden çok kez. İddia bir tur söylüyorsa o turla kıyasla; söylemiyorsa ve turların
    # değerleri farklıysa deterministik karar yok (yanlış tura ait doğru değer DOĞRULANDI alıyordu; doğrulayıcı
    # testi, 2026-12-06). Hiçbir turla eşleşmeyen iddia yine YANLIŞ.
    if len(got) > 1 and len({v for _, v in got}) > 1:
        k = _ordinal(text, len(got))
        if k is not None:
            i, v = got[k]
            st = "verified" if v == claimed else "refuted"
            return Claim(text, "computable", st, f"emülatör izi: `{ins}` {k + 1}. kez sonrası {reg.upper()} = {v:#x}"
                         + ("" if st == "verified" else f", iddia {claimed:#x}"))
        if any(v == claimed for _, v in got):
            return None
    if any(v == claimed for _, v in got):
        return Claim(text, "computable", "verified", f"emülatör izi: `{ins}` sonrası {reg.upper()} = {claimed:#x}")
    shown = ", ".join(f"{v:#x}" for _, v in got)
    return Claim(text, "computable", "refuted", f"emülatör izi: `{ins}` sonrası {reg.upper()} = {shown}, iddia {claimed:#x}")


_ORD_WORDS = {"ilk": 0, "first": 0, "birinci": 0, "ikinci": 1, "second": 1, "üçüncü": 2, "third": 2}


def _ordinal(text: str, n: int) -> int | None:
    """İddiadaki tur sırası (0 tabanlı): "2. tur", "3rd iteration", "ilk", "son/last/final". Yoksa None."""
    t = text.replace("İ", "i").lower()  # "İlk".lower() noktalı "i̇lk" verir (U+0307), eşleşmez
    if re.search(r"\b(son|last|final)\b", t):
        return n - 1
    m = re.search(r"\b(\d+)\s*(?:\.|st|nd|rd|th)?\s*(?:tur|iterasyon|iteration|kez|loop|döngü)", t)
    if m and 1 <= int(m.group(1)) <= n:
        return int(m.group(1)) - 1
    for w, k in _ORD_WORDS.items():
        if re.search(rf"\b{w}\b", t) and k < n:
            return k
    return None


def verify(llm: LLM, context: str, answer: str, pre=None, files: dict[str, bytes] | None = None) -> list[Claim]:
    try:
        data = llm.json([{"role": "user", "content": EXTRACT_PROMPT.format(context=context[:12000],
                                                                           answer=answer)}],
                        EXTRACT_SCHEMA, temperature=0.0, max_tokens=3000)
    except ValueError as e:
        return [Claim("(iddia çıkarılamadı)", "conceptual", "check_error", repr(e)[:200])]
    out: list[Claim] = []
    for c in data.get("claims", []):
        kind, text = c["kind"], c["text"].strip()
        if kind == "computable" and (det := _trace_check(text, pre)) is not None:
            out.append(det)
        elif kind == "computable":
            try:
                code = llm.json([{"role": "user", "content": CHECK_PROMPT.format(context=context[:12000],
                                                                                 claim=text)}],
                                CHECK_SCHEMA, temperature=0.0, max_tokens=3000)["check_code"]
            except (ValueError, KeyError) as e:  # kesilmiş JSON vb.: bu iddia kontrol edilemedi, devam
                out.append(Claim(text, kind, "check_error", f"kontrol kodu üretilemedi: {e!r}"[:200]))
                continue
            if not _looks_like_real_check(code, context):
                out.append(Claim(text, kind, "check_error", "kontrol kodu hesap yapmıyor"))
                continue
            # Model kontrolü sık sık `def check():` içine yazıp çağırmayı unutuyor.
            m = re.search(r"^def (\w+)\(\s*\):", code, re.M)
            if m and not re.search(rf"^{m.group(1)}\(\)", code, re.M):
                code += f"\n\n{m.group(1)}()\n"
            res = box.run(code, files=files, timeout=20)  # ekli dosyalar /work'te (yoksa her dosya iddiası 'bulunamadı')
            verdicts = [l.strip() for l in res.stdout.splitlines() if l.strip().startswith(("PASS", "FAIL"))]
            first = verdicts[-1] if verdicts else ""
            if res.exit_code == 0 and first.startswith("PASS"):
                out.append(Claim(text, kind, "verified_model", "sandbox: PASS"))
            elif res.exit_code == 0 and first.startswith("FAIL") and _same_bits(first, text):
                out.append(Claim(text, kind, "verified_model", "sandbox: aynı bitler (işaretli/işaretsiz farkı): "
                                 + first[:120]))
            elif res.exit_code == 0 and first.startswith("FAIL"):
                out.append(Claim(text, kind, "refuted_model", "sandbox: " + res.stdout.strip()[:300]))
            else:
                out.append(Claim(text, kind, "check_error", (res.stderr or res.stdout).strip()[-300:]))
        elif kind == "reference" and c.get("ref_query"):
            hits = refpack.search(c["ref_query"], limit=3)
            if (mn := _sdm_mnemonic(c["ref_query"] + " " + text)):
                # Komut semantiği iddiası: modelin sorgusu ("lock cmpxchg") önek yüzünden alakasız header'lara
                # gidiyordu; komutun SDM sayfası deterministik olarak başa konur.
                sdm = refpack.search(mn, limit=1, sources=["sdm"])
                hits = (sdm + [h for h in hits if h.cite() not in {x.cite() for x in sdm}])[:3]
            if not hits:
                why = "referans paketi kurulu değil" if not refpack.available() else f"referansta yok: {c['ref_query']}"
                out.append(Claim(text, kind, "guess", why))
                continue
            det = _numeric_check(text, c["ref_query"], hits)
            if det is not None:
                out.append(det)
                continue
            srcs = "\n\n".join(f"[{i}] {h.cite()}\n{h.body[:1500]}" for i, h in enumerate(hits))
            try:
                j = llm.json([{"role": "user", "content": JUDGE_PROMPT.format(claim=text, sources=srcs)}],
                             JUDGE_SCHEMA, temperature=0.0, max_tokens=600)
            except (ValueError, KeyError) as e:
                out.append(Claim(text, kind, "check_error", f"kaynak yargısı üretilemedi: {e!r}"[:200]))
                continue
            idx = j.get("source_index", -1)
            cite = hits[idx].cite() if 0 <= idx < len(hits) else ""
            if j["verdict"] == "supported":
                out.append(Claim(text, kind, "sourced_model", f"{cite}: {j['why']}"))
            elif j["verdict"] == "contradicted":
                # Yargıç da model: baseline'da "kaynak açıkça söylüyor" yazıp "çelişiyor" dediği oldu (asm-03).
                out.append(Claim(text, kind, "contradicted_model", f"{cite}: {j['why']}"))
            else:
                out.append(Claim(text, kind, "guess", "kaynak bulunamadı/desteklemiyor"))
        else:
            out.append(Claim(text, "conceptual", "guess", "kavramsal; doğrulanamaz"))
    return out


HEXTOK = re.compile(r"\b0x[0-9a-f]+\b", re.I)
SYMTOK = re.compile(r"[A-Za-z_][\w@]{3,}")


def _claim_tokens(text: str) -> tuple[set[int], set[str]]:
    nums = {int(h, 16) for h in HEXTOK.findall(text)}
    syms = {t.strip("_") for t in SYMTOK.findall(HEXTOK.sub(" ", text))
            if re.search(r"[a-z][A-Z]|_|\d|^[A-Z]{2}", t.strip("_")) and len(t.strip("_")) >= 4}
    return nums, syms


def ground_in_tools(claims: list[Claim], tool_text: str) -> list[Claim]:
    """TAHMİN kalan dosya iddiaları: içindeki her adres ve sembol bu turun araç çıktısında geçiyorsa ARAÇ ÇIKTISINDA.
    2026-12-04 ghidra denemesi: DllMain adresi ve export adları araç çıktısında olduğu halde "referansta yok"tu.
    Kavramsal iddialara dokunulmaz (sembol geçmesi yorumu doğrulamaz)."""
    if not tool_text:
        return claims
    seen_nums = {int(h, 16) for h in HEXTOK.findall(tool_text)}
    seen_nums |= {int(h, 16) for h in re.findall(r"\b([0-9a-f]{6,16})\b", tool_text, re.I)}  # r2/ghidra: 0x'siz
    out = []
    for c in claims:
        nums, syms = _claim_tokens(c.text)
        if (c.status == "guess" and c.kind != "conceptual" and (nums or syms) and nums <= seen_nums
                and all(s in tool_text for s in syms)):
            what = ", ".join([*(hex(n) for n in sorted(nums)), *sorted(syms)])[:150]
            c = Claim(c.text, c.kind, "tool_seen", f"araç çıktısında: {what}")
        out.append(c)
    return out


def render(claims: list[Claim]) -> str:
    if not claims:
        return "_(test edilebilir iddia çıkarılmadı)_"
    lines = ["| # | Etiket | İddia | Kanıt |", "|---|---|---|---|"]
    for i, c in enumerate(claims, 1):
        ev = c.evidence.replace("|", "\\|").replace("\n", " ")[:160]
        tx = c.text.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {i} | {c.label} | {tx} | {ev} |")
    return "\n".join(lines)
