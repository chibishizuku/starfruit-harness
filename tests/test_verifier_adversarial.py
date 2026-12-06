"""Doğrulayıcının kendisini sınamak (dış eleştiri, 2026-12-06): yanlış bir iddiaya "DOĞRULANDI"/"KAYNAKLI" demesi,
hiç doğrulamamaktan kötüdür, çünkü etikete güvenilir. Dev eval'de model neredeyse hiç yanlış yapmadığı için
doğrulayıcı gerçek yanlışlarla sınanmamıştı ("yanlış cevapların 0/0'ında alarm").

Burada deterministik kontroller (emülatör izi, #define karşılaştırması, araç çıktısı eşleşmesi, işaretli/işaretsiz
eşitliği) bilerek yanlış iddialarla beslenir. Kural: bilinen yanlış bir iddia ASLA verified/sourced/tool_seen olmaz.
Model çağrısı yok; kontrol kodunu model yazdığı yol (verified_model) ayrıca eval'de ölçülür.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from asistan.packs.re.claims import Claim, _numeric_check, _same_bits, _trace_check, ground_in_tools  # noqa: E402
from asistan.packs.re.detect import PreAnalysis  # noqa: E402
from asistan.packs.re.refpack import Hit  # noqa: E402

TRUSTED = {"verified", "sourced", "tool_seen"}


def pre(steps, flags=None, closed=True):
    return PreAnalysis(text="", steps=steps, flags=flags or {}, closed=closed)


# mov eax, 0x1337 ; shl eax, 4 ; movsx ebx, al   (al = 0x70 -> ebx = 0x70) ; mov cl, 0x80 ; movsx edx, cl
TRACE = pre([("mov eax, 0x1337", {"eax": 0x1337}),
             ("shl eax, 4", {"eax": 0x13370}),
             ("movsx ebx, al", {"ebx": 0x70}),
             ("mov cl, 0x80", {"ecx": 0x80}),
             ("movsx edx, cl", {"edx": 0xFFFFFF80})],
            flags={"ZF": 0, "CF": 0, "SF": 1})


def status(text, p=TRACE):
    c = _trace_check(text, p)
    return c.status if c else None


# ---------------------------------------------------------------- emülatör izi: doğru iddia doğrulanır

@pytest.mark.parametrize("text", [
    "`shl eax, 4` sonrası EAX = 0x13370",
    "After `shl eax, 4`, AL = 0x70",
    "`movsx edx, cl` sonrası EDX = 0xffffff80",
])
def test_trace_true_claims_verified(text):
    assert status(text) == "verified"


# ---------------------------------------------------------------- emülatör izi: yanlış iddia asla doğrulanmaz

@pytest.mark.parametrize("text,why", [
    ("`shl eax, 4` sonrası EAX = 0x13371", "off-by-one"),
    ("`shl eax, 4` sonrası EAX = 0x1337", "önceki adımın değeri"),
    ("`shl eax, 4` sonrası EAX = 0x133700", "fazla kaydırma"),
    ("`movsx edx, cl` sonrası EDX = 0x80", "işaret genişletme unutulmuş (movzx gibi)"),
    ("After `shl eax, 4`, AH = 0x70", "alt register karışıklığı (AH = 0x33)"),
    ("`shl eax, 4` sonrası EAX = 0x00013370 and later 0x13371", "son değer yanlış"),
])
def test_trace_wrong_claims_never_verified(text, why):
    assert status(text) not in TRUSTED, why


@pytest.mark.parametrize("text,want", [
    ("ZF = 1", "refuted"), ("ZF = 0", "verified"),
    ("CF is set", "refuted"), ("SF is set", "verified"), ("SF = 0", "refuted"),
])
def test_flag_claims(text, want):
    assert status(text) == want


def test_open_inputs_are_never_verified():
    """Girdisi açık (bilinmeyen başlangıç değerli) emülasyon ground truth değil."""
    open_trace = pre(TRACE.steps, TRACE.flags, closed=False)
    assert status("`shl eax, 4` sonrası EAX = 0x13370", open_trace) is None
    assert status("ZF = 0", open_trace) is None


def test_operand_is_not_the_claimed_value():
    """'`add eax, 0x10` adds 0x10' operandı tekrar ediyor; değer iddiası yok, doğrulanmamalı."""
    p = pre([("mov eax, 0x10", {"eax": 0x10}), ("add eax, 0x10", {"eax": 0x20})])
    assert status("`add eax, 0x10` adds 0x10 to EAX", p) not in TRUSTED


LOOP = pre([("add eax, 1", {"eax": 1}), ("add eax, 1", {"eax": 2}), ("add eax, 1", {"eax": 3})])


@pytest.mark.parametrize("text,want", [
    ("2. turdan sonra `add eax, 1` sonrası EAX = 0x1", "refuted"),   # yanlış tura ait doğru değer (eskiden verified)
    ("2. turdan sonra `add eax, 1` sonrası EAX = 0x2", "verified"),
    ("After the 3rd iteration, `add eax, 1` leaves EAX = 0x3", "verified"),
    ("İlk `add eax, 1` sonrası EAX = 0x1", "verified"),
    ("Son `add eax, 1` sonrası EAX = 0x2", "refuted"),
    ("`add eax, 1` sonrası EAX = 0x2", None),                       # tur belirtilmemiş: karar yok (modele kalır)
    ("`add eax, 1` sonrası EAX = 0x7", "refuted"),                  # hiçbir turla eşleşmiyor
])
def test_loop_iterations(text, want):
    assert status(text, LOOP) == want


# ---------------------------------------------------------------- #define karşılaştırması

HDR = [Hit("mingw", 1, "mingw-w64", "winnt.h", 10, "PAGE_EXECUTE_READWRITE",
           "#define PAGE_EXECUTE_READWRITE 0x40"),
       Hit("mingw", 1, "mingw-w64", "winnt.h", 11, "PAGE_READWRITE", "#define PAGE_READWRITE 0x04")]


@pytest.mark.parametrize("text,query,want", [
    ("PAGE_EXECUTE_READWRITE = 0x40", "PAGE_EXECUTE_READWRITE", "sourced"),
    ("PAGE_EXECUTE_READWRITE is 64", "PAGE_EXECUTE_READWRITE", "sourced"),
    ("PAGE_EXECUTE_READWRITE = 0x04", "PAGE_EXECUTE_READWRITE", "contradicted"),
    ("PAGE_EXECUTE_READWRITE = 0x41", "PAGE_EXECUTE_READWRITE", "contradicted"),
    ("PAGE_EXECUTE_READWRITE = 0x400", "PAGE_EXECUTE_READWRITE", "contradicted"),
])
def test_define_checks(text, query, want):
    assert _numeric_check(text, query, HDR).status == want


def test_define_check_needs_the_symbol_in_the_claim():
    """Yargıç sorguyu yanlış sembole yönlendirirse (iddia PAGE_EXECUTE_READWRITE hakkında, sorgu PAGE_READWRITE),
    başka sembolün değeri iddiayı "KAYNAKLI" yapmamalı. 0x04 PAGE_READWRITE'ın değeri; iddia yanlış."""
    c = _numeric_check("PAGE_EXECUTE_READWRITE = 0x04", "PAGE_READWRITE", HDR)
    assert c is None or c.status not in TRUSTED


# ---------------------------------------------------------------- işaretli/işaretsiz eşitliği

def test_same_bits_only_for_same_bits():
    assert _same_bits("FAIL -1", "EAX = 0xffffffff")
    assert not _same_bits("FAIL -2", "EAX = 0xffffffff")
    assert not _same_bits("FAIL 5", "EAX = 5 and ECX = 0xffffffff")  # pozitif FAIL değeri asla eşit sayılmaz


# ---------------------------------------------------------------- araç çıktısı eşleşmesi

def test_tool_seen_needs_every_value():
    tool = "function _DllMain@12 @ 0x100016a0\n0x10004770 sym.Export1"
    cl = [Claim("DllMain is at 0x100016a1.", "reference", "guess", "x"),
          Claim("DllMain is at 0x100016a0 and calls 0x10009999.", "reference", "guess", "x"),
          Claim("The value 0x1000000 appears.", "reference", "guess", "x")]
    assert all(c.status not in TRUSTED for c in ground_in_tools(cl, tool))
