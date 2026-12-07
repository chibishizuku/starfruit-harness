"""2026-12-07 inceleme düzeltmelerinin testleri (modelsiz).

- hassas kayıt context'e girdiyse companion ham kaydı `sensitive` kapsamında, konu kelimeleriyle yazılır
  (önceden `personal` yazılıyor, sonra FTS ile tetiksiz geri geliyordu); özeti de konu kelimelerini taşır
- otonominin araştırma ajanı Yuzuru hakkındaki bilgileri ve hassas kayıtları görmez
- Türkçe ekli soru kök hâlindeki notu bulur (FTS önek sorgusu)
- Japonca yeniden yazma presence_penalty 0 ile istenir
- web API trajectory kaydeder (geri bildirim kimliği) ve yolu çalışma anında okur
- öğrenme kapısı held-out'u kullanmaz
"""
from __future__ import annotations

import json
import sys
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from asistan import config  # noqa: E402
from asistan.core import memory  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from asistan.core.memory import Memory  # noqa: E402
from test_core import LARGE, FakeLLM  # noqa: E402

NOTES = """- [core] Adı Deneme, test kullanıcısı.
- [sensitive: alerji, polen] Polen alerjisi var, ilkbaharda ilaç kullanıyor.
"""


@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    f = tmp_path / "notes.md"
    f.write_text(NOTES)
    m = Memory(tmp_path / "m.sqlite")
    m.import_notes(f)
    return m


# ---------------------------------------------------------------- hassas kayıt sızıntısı

def test_sensitive_turn_is_recorded_as_sensitive(mem):
    c = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("Polen alerjin için ilaç zamanı."), memory=mem)
    turn = c.ask("Alerjilerim yine azdı")
    assert turn.sensitive_topics == ["alerji", "polen"]
    st = mem.record_turn(c.llm, "companion", "Alerjilerim yine azdı", turn.answer, False, "t1",
                         sensitive_topics=turn.sensitive_topics)
    assert "hassas" in st
    raw = [e for e in mem.list(scope="sensitive") if e.layer == "L1"]
    assert len(raw) == 1 and raw[0].text.endswith("(konu: alerji, polen)")
    assert not mem.list(scope="personal")
    # sıradan bir soruda FTS getirmesine girmez, sadece konu açılınca
    assert not mem.recall("companion", "ilaç zamanı geldi mi")
    got = mem.recall_sensitive("polen sezonu başladı")
    assert got[0].layer == "L3" and raw[0].id in [e.id for e in got]  # içe aktarılan not önce


def test_imported_sensitive_note_not_crowded_out(mem):
    for k in range(5):
        mem.record_turn(None, "companion", f"alerji {k}", "x", False, f"t{k}", sensitive_topics=["alerji"])
    got = mem.recall_sensitive("alerji")
    assert len(got) == memory.SENSITIVE_MAX and got[0].layer == "L3"


def test_sensitive_topics_stick_for_the_conversation(mem):
    """Hassas blok bir kez context'e girdiyse sonraki turlarda da mesaj geçmişinde: o turların ham kaydı da hassas."""
    c = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("tamam", "tamam"), memory=mem)
    c.ask("Alerjilerim yine azdı")
    turn = c.ask("neyse, başka bir şey: bugün hava nasıl?")
    assert turn.sensitive_topics == ["alerji", "polen"]


def test_ordinary_turn_stays_personal(mem):
    c = Agent("companion", packs=[], comp=LARGE, llm=FakeLLM("güzel"), memory=mem)
    turn = c.ask("bugün hava güzel")
    assert turn.sensitive_topics == []
    mem.record_turn(c.llm, "companion", "bugün hava güzel", turn.answer, False, "t2",
                    sensitive_topics=turn.sensitive_topics)
    assert len(mem.list(scope="personal")) == 1


def test_sensitive_summary_keeps_topics(mem):
    now = datetime.now()
    mem.record_turn(None, "companion", "Alerjilerim yine azdı", "ilaç", False, "t3", sensitive_topics=["alerji"])
    old = (now - timedelta(days=5)).isoformat(timespec="seconds")
    mem.db.execute("UPDATE entries SET created = ? WHERE layer = 'L1'", (old,))
    mem.db.commit()
    rep = mem.consolidate(FakeLLM(json.dumps({"summary": "Alerjisi azdı.", "importance": 3})), now)
    assert rep["summarized_days"] == 1
    [s] = [e for e in mem.list(scope="sensitive") if e.layer == "L2"]
    assert s.text.endswith("(konu: alerji)") and s.scope == "sensitive"
    assert mem.recall_sensitive("alerji") and not mem.recall("companion", "Alerjisi azdı")


def test_expired_sensitive_raw_is_not_recalled(mem):
    mem.record_turn(None, "companion", "Alerji", "x", False, "t4", sensitive_topics=["alerji"])
    past = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
    mem.db.execute("UPDATE entries SET expires = ? WHERE layer = 'L1'", (past,))
    mem.db.commit()
    assert all(e.layer != "L1" for e in mem.recall_sensitive("alerji"))


# ---------------------------------------------------------------- otonom araştırma ajanı

def test_research_agent_sees_no_personal_memory(mem):
    llm = FakeLLM("bulamadım")
    a = Agent("companion", packs=[], comp=LARGE, llm=llm, memory=mem, memory_read=False)
    a.ask("Kısaca araştır: polen alerjisi ve ilaçlar")
    seen = json.dumps(llm.seen, ensure_ascii=False)
    assert "Polen alerjisi var" not in seen and "test kullanıcısı" not in seen and "<about_user" not in seen
    assert "self_note" in a.tools  # kimlik belleği yazımı kalır


def test_autonomy_research_uses_memory_read_false():
    src = (REPO / "orchestrator" / "asistan" / "autonomy.py").read_text()
    assert "memory_read=False" in src.split("def _research", 1)[1]


# ---------------------------------------------------------------- Türkçe getirme

def test_turkish_suffix_finds_stem_note(tmp_path):
    m = Memory(tmp_path / "m.sqlite")
    i = m.add("alerji ve uyku ilişkisi hakkında konuştuk", "personal")
    assert [e.id for e in m.recall("companion", "alerjilerim")] == [i]
    j = m.add("InterlockedCompareExchange ile CAS kalıbı", "re")
    assert m.recall("lockin", "InterlockedCompareExchange")[0].id == j  # tanımlayıcı aynen


def test_exact_match_ranks_above_prefix_only(tmp_path):
    m = Memory(tmp_path / "m.sqlite")
    near = m.add("kitaplık düzenledik", "personal")
    exact = m.add("kitaplarım hakkında konuştuk", "personal")
    got = [e.id for e in m.recall("companion", "kitaplarım")]
    assert got[0] == exact and near in got


# ---------------------------------------------------------------- Japonca yeniden yazma

def test_japanese_rewrite_uses_zero_presence():
    calls = []

    class Spy(FakeLLM):
        def chat(self, messages, tools=None, **kw):
            calls.append(kw)
            return super().chat(messages, tools=tools, **kw)

    a = Agent("companion", packs=[], comp=config.load_profile("large", on=("answer_language_check",)),
              llm=Spy("It is a moth.", "蛾です。"))
    turn = a.ask("この漢字は何ですか？")
    assert "蛾" in turn.answer
    assert calls[-1]["presence_penalty"] == 0.0


# ---------------------------------------------------------------- web API ve trajectory yolu

def test_web_api_saves_trajectory_under_runtime_state(tmp_path, monkeypatch):
    from asistan import web_api
    monkeypatch.setattr(memory, "STATE", tmp_path)
    app = web_api.App(agent_factory=lambda mode: Agent(mode, comp=LARGE, llm=FakeLLM("cevap"), interactive=True),
                      use_memory=False)
    r = app.ask({"question": "selam", "mode": "companion"})
    rows = [json.loads(l) for f in (tmp_path / "trajectories").glob("*.jsonl") for l in f.read_text().splitlines()]
    assert [x["id"] for x in rows] == [r["id"]] and rows[0]["session"] == r["session"]


# ---------------------------------------------------------------- öğrenme kapısı

def test_gate_does_not_burn_heldout():
    f = tomllib.loads(config.FEATURES_FILE.read_text())
    assert f["learning"]["gate"]["eval_set"] != "heldout"
