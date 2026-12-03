"""Yapıştırılanın türünü tanıma -> deterministik ön analiz (notlar: "yapıştırılanın türünü tanıma → doğru
doğrulayıcı"). Modelin doğru aracı seçmesine güvenilmez (ilk eval: asm'yi Python'a elle çevirip `neg` gibi
komutlarda yanlış semantik uyguladı). Harness aracı kendisi çalıştırır, sonucu soruya ekler.

Şimdilik: x86/x64 asm. Sonra: hex byte dizisi (disasm + emu), Hex-Rays pseudocode, smali.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import sandbox


@dataclass
class PreAnalysis:
    text: str
    registers: dict[str, int] = field(default_factory=dict)  # emülasyon sonrası değişen register'lar

MNEMONICS = (
    "mov|movzx|movsx|movsxd|lea|add|sub|adc|sbb|xor|or|and|not|neg|inc|dec|shl|shr|sal|sar|rol|ror|rcl|rcr|"
    "imul|mul|div|idiv|cmp|test|push|pop|bswap|xchg|cwde|cdq|cdqe|cbw|cwd|cqo|nop|setz|setnz|sete|setne|"
    "cmovz|cmovnz|cmove|cmovne|bt|bts|btr|btc|bsf|bsr|popcnt|lzcnt|tzcnt|stc|clc|cmc"
)
ASM_LINE = re.compile(rf"^\s*(?:0x[0-9a-f]+:?\s+|[0-9a-f]{{6,16}}\s+)?(?:{MNEMONICS})\b[^;{{}}=]*$", re.I)
CONTROL = re.compile(r"^\s*(?:j\w+|call|ret|loop\w*|rep\w*|int|syscall|sysenter|\w+:)\b", re.I)
REG64 = re.compile(r"\b(r[a-ds][xip]|r[sd]i|r(?:8|9|1[0-5])[dwb]?)\b", re.I)


def asm_lines(paste: str) -> list[str] | None:
    lines = [l.split(";")[0].rstrip() for l in paste.splitlines()]
    lines = [l for l in lines if l.strip() and not l.strip().startswith(("//", "#"))]
    if len(lines) < 2:
        return None
    straight = sum(bool(ASM_LINE.match(l)) for l in lines)
    control = sum(bool(CONTROL.match(l)) for l in lines)
    if straight / len(lines) < 0.8 or control:
        return None  # kontrol akışı olan kod ön analizde emüle edilmez; model emulate_x86'yı kendi çağırır
    # adres/opcode önekini at
    clean = [re.sub(r"^\s*(?:0x[0-9a-f]+:?\s+|[0-9a-f]{6,16}\s+)", "", l, flags=re.I).strip() for l in lines]
    return clean


def preanalyze(paste: str | None) -> PreAnalysis | None:
    if not paste:
        return None
    lines = asm_lines(paste)
    if not lines:
        return None
    bits = 64 if REG64.search(paste) else 32
    tpl = (Path(__file__).parent / "emu_template.py").read_text()
    args = {"bits": bits, "asm": "\n".join(lines)}
    res = sandbox.run_python(tpl, files={"emu_input.json": json.dumps(args).encode()}, timeout=20)
    if res.exit_code != 0:
        return None
    regs = {m.group(1).lower(): int(m.group(2), 16)
            for m in re.finditer(r"^\s+(\w+) = (0x[0-9a-f]+)", res.stdout, re.M)}
    return PreAnalysis(text=(f"<preanalysis tool=\"emulate_x86\" bits={bits} note=\"run by the harness on the pasted code; "
            f"registers start at 0 unless set by the code\">\n{res.stdout.strip()}\n</preanalysis>"), registers=regs)


FINAL = re.compile(r"(?:final|sonuç|son değer|cevap|result)[^\n0-9]{0,40}?(0x[0-9a-fA-F]+)", re.I)

REG_ALIASES = {"eax": ["eax", "rax", "ax"], "ebx": ["ebx", "rbx"], "ecx": ["ecx", "rcx"], "edx": ["edx", "rdx"],
               "esi": ["esi", "rsi"], "edi": ["edi", "rdi"]}


def conflicts(answer: str, pre: PreAnalysis) -> list[tuple[str, int, int]]:
    """Cevapta bir register için söylenen SON değer emülatörden farklıysa (reg, söylenen, gerçek)."""
    out = []
    for reg, true_val in pre.registers.items():
        names = REG_ALIASES.get(reg, [reg])
        # "EAX = 0x..", "EAX'in değeri: **0x..**", "EAX → 0x..", "eax is 0x.." (araya başka register girmez)
        pat = re.compile(rf"\b(?:{'|'.join(names)})\b(?:'\w{{1,3}})?(?:\s+(?:son\s+)?(?:değeri|value|is|olur))*"
                         rf"\s*(?:=|:|→|->)?\s*\**\s*(0x[0-9a-fA-F]+)", re.I)
        said = [int(m.group(1), 16) for m in pat.finditer(answer)]
        if reg in ("eax", "rax") and FINAL.search(answer):
            continue  # ana register için açık "Sonuç/Final" satırı esas (açıklamadaki ara değerler değil)
        if said and said[-1] != true_val:
            out.append((reg, said[-1], true_val))
    # "Sonuç/Result: 0x..." gibi register adı geçmeyen son cevap satırı (genelde EAX/RAX sorulur)
    m = list(FINAL.finditer(answer))
    main = pre.registers.get("eax", pre.registers.get("rax"))
    if m and main is not None and int(m[-1].group(1), 16) != main:
        out.append(("eax", int(m[-1].group(1), 16), main))
    return out


# ---------------------------------------------------------------- bilinmeyen sembol kontrolü

SYMBOL = re.compile(r"\b(?:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|(?:Nt|Zw|Rtl|Ldr|Ki|Ke|Ex|Mm|Ps|Ob|Io)[A-Z][A-Za-z0-9]+)\b")
NOT_FOUND_TALK = re.compile(r"\byok\b|bulunam|tanımlı değil|mevcut değil|bulunmuyor|does not exist|doesn't exist|"
                            r"not (?:defined|found|exist)|no such|bilmiyorum|emin değilim|uydur|gerçek bir .{0,20} değil",
                            re.I)


def missing_symbols(text: str) -> list[str]:
    """Metindeki Windows sabiti/API'ye benzeyen ve referans paketinde TAM eşleşmesi olmayan semboller."""
    from . import refpack
    out = []
    for sym in dict.fromkeys(SYMBOL.findall(text)):
        hits = refpack.search(sym, limit=1, sources=["phnt", "mingw"])
        if not hits or sym.lower() not in hits[0].symbols.lower().split():
            out.append(sym)
    return out


def symbol_conflicts(answer: str, missing: list[str]) -> list[str]:
    """Bulunamayan bir sembol cevapta geçiyor ve cevap 'yok/bulunamadı' demiyorsa: muhtemelen uydurma."""
    if not missing or NOT_FOUND_TALK.search(answer):
        return []
    return [m for m in missing if m in answer]
