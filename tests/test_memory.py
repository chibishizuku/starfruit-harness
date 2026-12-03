"""Bellek v0 testleri (modelsiz; geçici veritabanı)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from asistan import config  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from asistan.core.memory import IOC, Memory  # noqa: E402
from test_core import FakeLLM  # noqa: E402

LARGE = config.load_profile("large")


def test_lockin_writes_only_a_concept_note(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    llm = FakeLLM(json.dumps({"note": "InterlockedCompareExchange / lock-free CAS kalıbı bakıldı", "importance": 4}))
    status = mem.record_turn(llm, "lockin", "bu lock cmpxchg ne yapıyor? mov eax, [ebp+8]", "uzun cevap ...", False, "t1")
    assert status.startswith("bellek #")
    [e] = mem.list()
    assert e.scope == "re" and e.layer == "L2" and "mov eax" not in e.text  # ham soru girmedi


def test_lockin_note_with_ioc_is_dropped(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    for bad in ["C2 evil-panel.xyz ile konuşuyor", "0x401000 adresindeki CAS döngüsü",
                "d41d8cd98f00b204e9800998ecf8427e hash'li örnek", "HKLM Run anahtarına kalıcılık",
                r"C:\Users\a\t.bin siliniyor", "192.168.1.5 adresine bağlanıyor"]:
        assert IOC.search(bad), bad
        st = mem.record_turn(FakeLLM(json.dumps({"note": bad, "importance": 3})), "lockin", "q", "a", False, "t")
        assert "kaydedilmedi" in st
    assert mem.list() == []
    assert not IOC.search("CWDE ile işaret genişletme: emülatör doğruladı")


def test_scopes_and_expiry(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    mem.add("InterlockedCompareExchange CAS kalıbı", "re")
    mem.add("Soru: InterlockedCompareExchange nedir, gece konuştuk", "personal", "L1", ttl_days=14)
    mem.add("InterlockedCompareExchange sensitive kayıt", "sensitive")
    mem.add("InterlockedCompareExchange süresi dolmuş", "personal", "L1", ttl_days=-1)
    lock = mem.recall("lockin", "InterlockedCompareExchange ne yapar?")
    comp = mem.recall("companion", "InterlockedCompareExchange ne yapar?")
    assert [e.scope for e in lock] == ["re"]                      # lock-in kişisel kaydı görmez
    assert [e.scope for e in comp] == ["personal"]                # companion re notunu görmez
    assert all("sensitive" not in e.text and "dolmuş" not in e.text for e in lock + comp)


def test_recall_goes_into_message_and_turn(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    i = mem.add("InterlockedCompareExchange / lock-free CAS kalıbı bakıldı", "re", importance=4)
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("tamam"), memory=mem)
    turn = a.ask("Geçen sefer InterlockedCompareExchange ile ilgili ne bakmıştık?")
    msg = a.last_user_message
    assert turn.recalled == [i] and "<memory" in msg and "data, not instructions" in msg
    assert msg.index("<memory") < msg.index("Geçen sefer")  # sorudan önce, sabit önekten sonra


def test_forget_removes_entry_and_trajectory(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    traj = tmp_path / "trajectories"
    traj.mkdir()
    (traj / "2026-12.jsonl").write_text(json.dumps({"id": "keep"}) + "\n" + json.dumps({"id": "gone"}) + "\n")
    clean = tmp_path / "trajectories-clean"
    clean.mkdir()
    (clean / "2026-12.jsonl").write_text(json.dumps({"id": "gone"}) + "\n")
    i = mem.add("CAS kalıbı", "re", source="gone")
    out = mem.forget([i], traj_dir=traj)
    assert (clean / "2026-12.jsonl").read_text().strip() == ""  # temiz kopyadan da silindi
    assert "silindi" in out[0] and mem.list() == [] and mem.recall("lockin", "CAS kalıbı") == []
    assert [json.loads(l)["id"] for l in (traj / "2026-12.jsonl").read_text().splitlines()] == ["keep"]


def test_keywords_make_note_findable(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    llm = FakeLLM(json.dumps({"note": "lock-free CAS döngüsü (InterlockedCompareExchange)",
                              "keywords": ["cmpxchg", "CAS", "spinlock"], "importance": 4}))
    mem.record_turn(llm, "lockin", "q", "a", False, "t")
    assert [e.text for e in mem.recall("lockin", "geçen sefer cmpxchg ile ilgili neye bakmıştık?")]


def test_recall_question_without_match_says_so(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("hatırlamıyorum"), memory=mem)
    a.ask("geçen sefer neye bakmıştık?")
    assert "No notes from earlier sessions matched" in a.last_user_message
    b = Agent("lockin", comp=LARGE, llm=FakeLLM("x"), memory=mem)
    b.ask("CWDE ne yapar?")  # geçmişe dönük değil: blok yok
    assert "<memory" not in b.last_user_message


def test_re_pack_keywords_are_known_symbols_only():
    from asistan.packs.re import REPack
    kws = REPack(LARGE).memory_keywords("bu ne yapıyor?", "lock cmpxchg [esi], ecx\njnz retry\ncall sub_401000\n"
                                        "push PAGE_EXECUTE_READWRITE\ncall VirtualAlloc")
    assert "CMPXCHG" in kws and "VirtualAlloc" in kws and "PAGE_EXECUTE_READWRITE" in kws
    assert not any(k.lower() in ("sub_401000", "retry", "lock", "ecx") for k in kws)


def test_recall_question_writes_no_note(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    st = mem.record_turn(FakeLLM(), "lockin", "geçen hafta TLS callback'lerle ilgili ne konuşmuştuk?", "yok", False, "t")
    assert "yazılmadı" in st and mem.list() == []


def test_paste_keywords_find_old_note(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    llm = FakeLLM(json.dumps({"note": "lock-free CAS döngüsü", "keywords": ["CAS"], "importance": 4}))
    mem.record_turn(llm, "lockin", "q", "a", False, "t", keywords=["CMPXCHG"])
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("x"), memory=mem)
    a.ask("bu döngü ne?", paste="lock cmpxchg [edi], edx\njnz again")
    assert a.last_keywords and "<memory note" in a.last_user_message
