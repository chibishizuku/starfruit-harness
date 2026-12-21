"""Bellek v0 testleri (modelsiz; geçici veritabanı)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from mirai import config  # noqa: E402
from mirai.core.agent import Agent  # noqa: E402
from mirai.core.memory import Memory  # noqa: E402
from mirai.packs.re.memory import IOC  # noqa: E402
from test_core import FakeLLM  # noqa: E402

LARGE = config.load_profile("large")


def test_lockin_writes_only_a_concept_note(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    llm = FakeLLM(json.dumps({"note": "InterlockedCompareExchange / lock-free CAS kalıbı bakıldı", "importance": 4}))
    status = mem.record_turn(llm, "lockin", "bu lock cmpxchg ne yapıyor? mov eax, [ebp+8]", "uzun cevap ...", False, "t1")
    assert status.startswith("bellek #")
    [e] = mem.list()
    assert e.scope == "lockin" and e.layer == "L2" and "mov eax" not in e.text  # ham soru girmedi


def test_lockin_note_with_ioc_is_dropped(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    from mirai.packs.re import REPack
    guard = REPack(LARGE).memory_guard
    for bad in ["C2 evil-panel.xyz ile konuşuyor", "0x401000 adresindeki CAS döngüsü",
                "d41d8cd98f00b204e9800998ecf8427e hash'li örnek", "HKLM Run anahtarına kalıcılık",
                r"C:\Users\a\t.bin siliniyor", "192.168.1.5 adresine bağlanıyor"]:
        assert IOC.search(bad), bad
        st = mem.record_turn(FakeLLM(json.dumps({"note": bad, "importance": 3})), "lockin", "q", "a", False, "t",
                             guard=guard)
        assert "kaydedilmedi" in st
    assert mem.list() == []
    assert not IOC.search("CWDE ile işaret genişletme: emülatör doğruladı")


def test_scopes_and_expiry(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    mem.add("InterlockedCompareExchange CAS kalıbı", "lockin")
    mem.add("Soru: InterlockedCompareExchange nedir, gece konuştuk", "personal", "L1", ttl_days=14)
    mem.add("InterlockedCompareExchange sensitive kayıt", "sensitive")
    mem.add("InterlockedCompareExchange süresi dolmuş", "personal", "L1", ttl_days=-1)
    lock = mem.recall("lockin", "InterlockedCompareExchange ne yapar?")
    comp = mem.recall("companion", "InterlockedCompareExchange ne yapar?")
    assert [e.scope for e in lock] == ["lockin"]                      # lock-in kişisel kaydı görmez
    assert [e.scope for e in comp] == ["personal"]                # companion re notunu görmez
    assert all("sensitive" not in e.text and "dolmuş" not in e.text for e in lock + comp)


def test_recall_goes_into_message_and_turn(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    i = mem.add("InterlockedCompareExchange / lock-free CAS kalıbı bakıldı", "lockin", importance=4)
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
    i = mem.add("CAS kalıbı", "lockin", source="gone")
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


def test_legacy_re_scope_and_alias(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    i = mem.add("CAS kalıbı", "re")  # old name: stored as lockin
    assert mem.list()[0].scope == "lockin"
    assert mem.list(scope="re")[0].id == i
    assert mem.list(scope="lockin")[0].id == i


def test_recall_question_without_match_says_so(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    a = Agent("lockin", comp=LARGE, llm=FakeLLM("hatırlamıyorum"), memory=mem)
    a.ask("geçen sefer neye bakmıştık?")
    assert "No notes from earlier sessions matched" in a.last_user_message
    b = Agent("lockin", comp=LARGE, llm=FakeLLM("x"), memory=mem)
    b.ask("CWDE ne yapar?")  # geçmişe dönük değil: blok yok
    assert "<memory" not in b.last_user_message


def test_re_pack_keywords_are_known_symbols_only():
    from mirai.packs.re import REPack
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


# ---------------------------------------------------------------- birleştirme (consolidate)

from datetime import datetime, timedelta  # noqa: E402


def _age(mem, i, days):
    mem.db.execute("UPDATE entries SET created = ? WHERE id = ?",
                   ((datetime.now() - timedelta(days=days)).isoformat(timespec="seconds"), i))
    mem.db.commit()


def test_raw_becomes_daily_summary(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    a = mem.add("Soru: Frieren 2. sezon ne zaman?\nCevap: ...", "personal", "L1", ttl_days=14)
    b = mem.add("Soru: VRAM ısısı neden yüksek?\nCevap: ...", "personal", "L1", ttl_days=14, untrusted=True)
    fresh = mem.add("Soru: bugünkü soru", "personal", "L1", ttl_days=14)
    _age(mem, a, 5); _age(mem, b, 5)
    llm = FakeLLM(json.dumps({"summary": "Frieren'in ikinci sezonunu ve laptopun VRAM ısınmasını sordu.", "importance": 3}))
    rep = mem.consolidate(llm)
    assert rep["summarized_days"] == 1 and rep["raw_deleted"] == 2
    texts = {e.text: e for e in mem.list()}
    s = next(e for t, e in texts.items() if "Frieren" in t)
    assert s.layer == "L2" and s.scope == "personal" and s.untrusted  # untrusted ham kayıttan geçer
    assert any(e.id == fresh for e in mem.list())  # yeni ham kayıt dokunulmadı


def test_forget_summary_reaches_its_raw_sources(tmp_path):
    """Notlar: unut = kayıt + TÜRETİLMİŞLER. Ham kayıt özetlenince silinir; özetin kökeni (OpenClaw'daki "entry
    origins") olmadan özeti unutmak, ham konuşmaların trajectory'lerini bırakıyordu."""
    mem = Memory(tmp_path / "m.sqlite")
    traj = tmp_path / "trajectories"
    traj.mkdir()
    (traj / "2026-12.jsonl").write_text("".join(json.dumps({"id": t}) + "\n" for t in ("t1", "t2", "keep")))
    a = mem.add("Soru: Frieren?", "personal", "L1", source="t1", ttl_days=14)
    b = mem.add("Soru: VRAM?", "personal", "L1", source="t2", ttl_days=14)
    _age(mem, a, 5); _age(mem, b, 5)
    mem.consolidate(FakeLLM(json.dumps({"summary": "Frieren ve VRAM sordu.", "importance": 3})))
    (s,) = mem.list()
    assert s.source == "t1 t2"
    old = mem.add(s.text, "personal", source="t3")  # aynı not, daha eski: birleşince köken birleşir
    mem.db.execute("UPDATE entries SET created = ? WHERE id = ?", ("2000-01-01T00:00:00", old)); mem.db.commit()
    mem.consolidate(None)
    (s,) = mem.list()
    assert set(s.source.split()) == {"t1", "t2", "t3"}
    mem.forget([s.id], traj_dir=traj)
    assert [json.loads(l)["id"] for l in (traj / "2026-12.jsonl").read_text().splitlines()] == ["keep"]


def test_without_model_raw_waits_then_drops(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    a = mem.add("Soru: eski", "personal", "L1", ttl_days=14)
    _age(mem, a, 5)
    assert mem.consolidate(None)["raw_dropped_unsummarized"] == 0 and mem.list()  # bekler
    mem.db.execute("UPDATE entries SET expires = ?", ((datetime.now() - timedelta(days=15)).isoformat(),))
    mem.db.commit()
    assert mem.consolidate(None)["raw_dropped_unsummarized"] == 1 and not mem.list()  # 2x süre: özetsiz silinir


def test_merge_decay_and_recall_tracking(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    old = mem.add("InterlockedCompareExchange lock-free CAS döngüsü bakıldı [cmpxchg]", "lockin", importance=2)
    new = mem.add("InterlockedCompareExchange lock-free CAS döngüsü yine bakıldı [CAS]", "lockin", importance=4)
    other = mem.add("TLS callback'ler entry point'ten önce çalışır", "lockin", importance=3)
    rep = mem.consolidate(None)
    ids = {e.id: e for e in mem.list()}
    assert rep["merged"] == 1 and old not in ids and ids[new].importance == 4 and other in ids
    _age(mem, other, 90)
    assert mem.consolidate(None)["decayed"] == 1 and mem.list(scope="lockin")[-1].importance in (2, 4)
    assert mem.consolidate(None)["decayed"] == 0  # 60 günde bir
    recalled = mem.add("PEB BeingDebugged kontrolü", "lockin", importance=3)
    _age(mem, recalled, 90)
    mem.recall("lockin", "BeingDebugged nedir")
    assert mem.consolidate(None)["decayed"] == 0  # yakın zamanda getirildi: düşmez


# ---------------------------------------------------------------- kimlik belleği (scope=self, 2026-12-06)

def test_self_note_needs_reason_and_stays_out_of_recall(tmp_path):
    import pytest
    mem = Memory(tmp_path / "m.sqlite")
    with pytest.raises(ValueError):
        mem.add_self("moth'ları seviyorum", "")
    i = mem.add_self("moth'ları seviyorum", "Fabian 2024 makalesini okudum")
    [e] = mem.self_entries()
    assert e.id == i and e.layer == "L3" and "why: Fabian" in e.text
    assert mem.recall("companion", "moth seviyorum") == []  # olay belleği getirmesine girmez
    mem.consolidate()
    assert mem.self_entries()  # birleştirme/önem düşürme dokunmaz


def test_self_block_only_in_companion_and_tool_only_in_companion(tmp_path):
    mem = Memory(tmp_path / "m.sqlite")
    mem.add_self("mavi", "gece gökyüzü fotoğraflarına bakarken")
    c = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("tamam"), memory=mem)
    c.ask("en sevdiğin renk ne?")
    sysmsg = c.messages[0]["content"]
    assert "<self" in sysmsg and "mavi" in sysmsg and "<self" not in c.last_user_message and "self_note" in c.tools
    lk = Agent("lockin", comp=LARGE, llm=FakeLLM("tamam"), memory=mem)
    lk.ask("xor eax, eax ne yapar?")
    assert "<self" not in lk.messages[0]["content"] and "self_note" not in lk.tools


def test_self_note_tool_writes_with_reason(tmp_path):
    from mirai.core.tools import ToolContext
    mem = Memory(tmp_path / "m.sqlite")
    a = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("tamam"), memory=mem)
    tool = a.tools["self_note"]
    assert "not saved" in tool.run({"preference": "x"}, ToolContext())
    assert "saved as self" in tool.run({"preference": "Ay'ı seviyorum", "reason": "evreleri okudum"}, ToolContext())
    assert mem.self_entries()[0].text.startswith("Ay'ı seviyorum")


def test_self_note_after_web_is_untrusted(tmp_path):
    from mirai.core.tools import ToolContext
    mem = Memory(tmp_path / "m.sqlite")
    a = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("tamam"), memory=mem, self_source="autonomy")
    ctx = ToolContext()
    ctx.log.append({"tool": "web_fetch"})
    a.tools["self_note"].run({"preference": "X'i seviyorum", "reason": "bir sayfada okudum"}, ctx)
    [e] = mem.self_entries()
    assert e.untrusted and e.source == "autonomy" and "untrusted" in Memory.self_block([e])


# ---------------------------------------------------------------- Yuzuru hakkında: içe aktarma (2026-12-06)

NOTES = """# yorum satırı
- [core] Adı Deneme, test kullanıcısı.
- [recall] Eski bir telefon için Linux portu üzerinde çalışıyor.
- [sensitive: alerji, polen] Polen alerjisi var, ilkbaharda ilaç kullanıyor.
"""


def test_import_tiers_and_reimport(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text(NOTES)
    mem = Memory(tmp_path / "m.sqlite")
    assert mem.import_notes(f) == {"core": 1, "recall": 1, "sensitive": 1}
    assert mem.import_notes(f) == {"core": 1, "recall": 1, "sensitive": 1}  # yeniden: değiştirir, çoğaltmaz
    assert len(mem.list(limit=100)) == 3 and all(e.source == "import:notes.md" for e in mem.list())
    f.write_text("- [sensitive] konu kelimesi yok\n")
    import pytest
    with pytest.raises(ValueError):
        mem.import_notes(f)


def test_sensitive_only_when_she_raises_it(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text(NOTES)
    mem = Memory(tmp_path / "m.sqlite")
    mem.import_notes(f)
    c = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("tamam", "tamam"), memory=mem)
    c.ask("bugün çok yorgunum, kullanmaya başladığım şeyler var")
    msg = c.last_user_message
    assert "test kullanıcısı" in c.messages[0]["content"] and "<about_user" not in msg and "Polen" not in msg  # core system'da
    c.ask("Alerjilerim yine azdı galiba")  # "alerji" kelime başından geçiyor
    assert "Polen alerjisi" in c.last_user_message
    lk = Agent("lockin", comp=LARGE, llm=FakeLLM("tamam"), memory=mem)
    lk.ask("alerji ile ilgili bir şey sormuyorum, xor eax, eax ne yapar?")
    assert "Polen" not in lk.last_user_message and "<about_user" in lk.messages[0]["content"]  # lock-in'de hassas asla
