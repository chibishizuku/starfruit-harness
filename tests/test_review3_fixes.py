"""2026-12-07 öğleden sonra inceleme düzeltmelerinin testleri (modelsiz).

- `Sonuç:` satırı sorulan register'la karşılaştırılır (önceden hep EAX: ECX soran doğru cevap düzeltme turuna giriyordu)
- hassas kayıt tetiği büyük/küçük harften bağımsız ("IBS" de "ibs" de)
- otonominin karar adımı (araştırma konusunu seçen) kişisel bellek kayıtlarını görmez
- `mem forget` açık `chat` / `web` oturumlarına da ulaşır
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from asistan import autonomy  # noqa: E402
from asistan.core import memory, session  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from asistan.core.memory import Memory  # noqa: E402
from asistan.packs.re import detect  # noqa: E402
from asistan.packs.re.detect import PreAnalysis  # noqa: E402
from test_core import LARGE, SMALL, FakeLLM  # noqa: E402

# eax: 0x10 -> 0x20, ecx: 5 -> 8
ASM2 = "mov eax, 0x10\nmov ecx, 0x5\nadd ecx, 0x3\nshl eax, 1"


# ---------------------------------------------------------------- sorulan register

@pytest.mark.parametrize("q, want", [
    ("ECX ne olur?", "ecx"),
    ("ecx'in son değeri?", "ecx"),
    ("What is RSI after this?", "rsi"),
    ("AL kaç olur?", "al"),
    ("`cl` ne olur?", "cl"),
    ("r8d ne olur?", "r8d"),
    ("Sonuç ne olur?", None),
    ("şu kodu al ve ne yaptığını söyle", None),   # Türkçe "al" register değil
    ("EAX ve ECX ne olur?", detect.AMBIGUOUS),
    ("EAX ile AX aynı aile", "eax"),               # aynı aile: belirsiz değil (ilk yazılan)
])
def test_asked_register(q, want):
    assert detect.asked_register(q) == want


def test_subregister_value_is_masked():
    regs = {"eax": 0x1234ABCD, "r8": 0x1122334455667788}
    assert detect.register_value(regs, "al") == 0xCD
    assert detect.register_value(regs, "ah") == 0xAB
    assert detect.register_value(regs, "ax") == 0xABCD
    assert detect.register_value(regs, "r8d") == 0x55667788
    assert detect.register_value(regs, "ecx") is None  # kodda değişmedi: kıyas yok


def _pre() -> PreAnalysis:
    return PreAnalysis(text="<preanalysis/>", registers={"eax": 0x20, "ecx": 0x8}, closed=True)


def test_final_line_is_compared_with_asked_register():
    pre = _pre()
    assert detect.conflicts("ECX 5'ten 8'e çıkar.\n\nSonuç: 0x8", pre, "ecx") == []  # önceden: ('eax', 8, 32)
    assert detect.conflicts("Sonuç: 0x9", pre, "ecx") == [("ecx", 9, 8)]
    assert detect.conflicts("Sonuç: 0x8", pre, None) == [("eax", 8, 0x20)]   # register yok: eskisi gibi EAX
    assert detect.conflicts("Sonuç: 0x8", pre, detect.AMBIGUOUS) == []        # hangisi belli değil: sus


def test_correct_ecx_answer_is_not_repaired():
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("ECX önce 5, add ile 8 olur.\n\nSonuç: 0x8"))
    turn = a.ask("ECX ne olur?", paste=ASM2)
    assert not turn.repaired and turn.answer.endswith("0x8")


def test_wrong_ecx_answer_is_repaired_with_ecx_value():
    llm = FakeLLM("Sonuç: 0x5", "add'i unuttum.\n\nSonuç: 0x8")
    a = Agent("lockin", comp=SMALL, llm=llm)
    turn = a.ask("ECX ne olur?", paste=ASM2)
    assert turn.repaired
    check = next(m["content"] for m in a.messages if m["role"] == "user" and "harness_check" in m["content"])
    assert "ECX = 0x5" in check and "ECX = 0x8" in check
    assert turn.answer.endswith("0x8")


def test_pushback_turn_keeps_asked_register():
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("Sonuç: 0x8", "Emülatör 8 diyor, değiştirmiyorum.\n\nSonuç: 0x8"))
    a.ask("ECX ne olur?", paste=ASM2)
    turn = a.ask("emin misin? bence 0x20")  # register adı yok: önceki sorunun ECX'i geçerli
    assert not turn.repaired


# ---------------------------------------------------------------- hassas kayıt: büyük/küçük harf

@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    return Memory(tmp_path / "m.sqlite")


@pytest.mark.parametrize("q", ["IBS ataklarım", "ibs ataklarım", "Ibs yine"])
def test_sensitive_trigger_ignores_case(mem, q):
    mem.add("test kaydı (konu: IBS)", "sensitive", "L3")
    assert len(mem.recall_sensitive(q)) == 1


def test_sensitive_trigger_turkish_i_still_distinct(mem):
    mem.add("test kaydı (konu: ilik)", "sensitive", "L3")
    assert mem.recall_sensitive("İLİK nakli") and mem.recall_sensitive("ilik")
    assert not mem.recall_sensitive("ılık su")


# ---------------------------------------------------------------- otonomi: karar adımı kişisel kayıt görmez

def test_autonomy_decision_prompt_has_no_personal_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    m = Memory()
    m.add("Soru: GIZLI_KISISEL_KONU nasıl?\nCevap: ...", "personal", "L1")
    m.add("GIZLI_IMPORT_NOTU", "general", "L3", source="import:yuzuru.md")
    m.add("lock-free CAS kalıbı bakıldı [cmpxchg]", "re", "L2")
    m.add("Araştırıldı: CRC-32 bit tersleme", "general", "L2", untrusted=True, source="autonomy")
    st = autonomy.load_state()
    st["enabled"], st["consolidated"] = True, "2026-12-03"
    autonomy.save_state(st)
    llm = FakeLLM(json.dumps({"action": "sleep", "thought": "", "topic": "", "message": "", "new_curiosity": "",
                              "next_wake_minutes": 60}))
    autonomy.tick(datetime(2026, 12, 3, 14, 0), llm, server=lambda: True, gpu=lambda: True, send=lambda m: None,
                  feeds=lambda u: [])
    prompt = json.dumps(llm.seen[0], ensure_ascii=False)
    assert "GIZLI" not in prompt
    assert "CAS kalıbı" in prompt and "CRC-32" in prompt


# ---------------------------------------------------------------- unut: açık oturumlar

def test_forget_marks_epoch_and_web_drops_open_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    from asistan import web_api

    class NoServer:  # forget_all slot'u boşaltmaya çalışır: sahte istemci
        def post(self, *a, **k):
            raise ConnectionError

    app = web_api.App(agent_factory=lambda mode: Agent(mode, packs=[], comp=LARGE,
                                                       llm=FakeLLM("bir", "iki", "üç")), use_memory=False)
    r1 = app.ask({"question": "merhaba", "mode": "companion"})
    sid = r1["session"]
    assert session.forget_epoch() == ""
    session.forget_all(http=NoServer())
    assert session.forget_epoch() != ""
    r2 = app.ask({"question": "devam", "mode": "companion", "session": sid})
    assert r2["session"] != sid  # eski oturum (unutulan bilgiyle) atıldı, yenisi açıldı
