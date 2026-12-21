"""Otonom döngü testleri: sert sınırlar kodda, model aşamaz. Sahte LLM, geçici state; GPU yok."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from mirai import autonomy  # noqa: E402
from mirai.core import memory  # noqa: E402
from test_core import FakeLLM  # noqa: E402

DAY = datetime(2026, 12, 4, 14, 0)       # sessiz saat dışında
NIGHT = datetime(2026, 12, 4, 2, 0)      # 23:00-09:00 içinde


def decision(action="dream", thought="Bugün CAS döngülerinin ABA problemini düşündüm.", **kw):
    return json.dumps({"action": action, "thought": thought, "topic": kw.get("topic", ""),
                       "message": kw.get("message", ""), "new_curiosity": kw.get("new_curiosity", ""),
                       "next_wake_minutes": kw.get("wake", 60)})


@pytest.fixture
def life(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    st = autonomy.load_state()
    st["enabled"] = True
    st["consolidated"] = DAY.strftime("%Y-%m-%d")  # bellek bakımı bugün yapıldı (ayrı test)
    autonomy.save_state(st)
    sent = []
    ok = dict(server=lambda: True, gpu=lambda: True, send=sent.append, feeds=lambda urls: [])
    return tmp_path, sent, ok


def test_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    assert autonomy.tick(DAY, FakeLLM()) == "off"


def test_hard_limits_block_before_model(life):
    tmp, sent, ok = life
    llm = FakeLLM()  # cevap yok: çağrılırsa IndexError
    assert "quiet hours" in autonomy.tick(NIGHT, llm, **ok)
    st = autonomy.load_state()
    assert st["next_wake"].startswith("2026-12-04T09:00")  # sessiz saatin sonu
    st.pop("next_wake")
    autonomy.save_state(st)
    assert "model server is off" in autonomy.tick(DAY, llm, **{**ok, "server": lambda: False})
    for k in ("next_wake",):
        st = autonomy.load_state(); st.pop(k); autonomy.save_state(st)
    assert "GPU is hot" in autonomy.tick(DAY, llm, **{**ok, "gpu": lambda: False})
    st = autonomy.load_state(); st.pop("next_wake"); autonomy.save_state(st)
    (tmp / "autonomy" / "user-active").write_text((DAY - timedelta(minutes=5)).isoformat())
    assert "user active" in autonomy.tick(DAY, llm, **ok)
    assert not llm.seen  # model hiç çağrılmadı


def test_mute_and_wake_time(life):
    tmp, sent, ok = life
    st = autonomy.load_state()
    st["muted_until"] = (DAY + timedelta(hours=3)).isoformat()
    autonomy.save_state(st)
    assert "muted until" in autonomy.tick(DAY, FakeLLM(), **ok)
    st.pop("muted_until")
    st["next_wake"] = (DAY + timedelta(minutes=10)).isoformat()
    autonomy.save_state(st)
    assert "sleeping" in autonomy.tick(DAY, FakeLLM(), **ok)


def test_dream_goes_to_journal_and_wake_is_clamped(life):
    tmp, sent, ok = life
    out = autonomy.tick(DAY, FakeLLM(decision("dream", wake=1, new_curiosity="TLS callback'ler")), **ok)
    assert "dream" in out
    st = autonomy.load_state()
    assert datetime.fromisoformat(st["next_wake"]) - DAY == timedelta(minutes=30)  # 1 dk istedi, min 30
    assert st["curiosities"] == ["TLS callback'ler"]
    assert "ABA problemini" in (tmp / "autonomy" / "journal" / "2026-12-04.md").read_text()


def test_repetitive_thought_dropped(life):
    tmp, sent, ok = life
    autonomy.tick(DAY, FakeLLM(decision()), **ok)
    later = DAY + timedelta(hours=1)
    out = autonomy.tick(later, FakeLLM(decision(thought="Bugün yine CAS döngülerinin ABA problemini düşündüm.")), **ok)
    assert "discarded" in out
    assert (tmp / "autonomy" / "journal" / "2026-12-04.md").read_text().count("ABA") == 1


def test_message_limit(life):
    tmp, sent, ok = life
    t = DAY
    for i in range(5):
        st = autonomy.load_state(); st.pop("next_wake", None); st["recent"] = []; autonomy.save_state(st)
        autonomy.tick(t, FakeLLM(decision("message", thought=f"düşünce {i} farklı kelimeler {i * 7}",
                                          message=f"Araştırdığın konu {i} hakkında bir sonuç var")), **ok)
        t += timedelta(hours=1)
    assert len(sent) == 3  # günlük limit
    assert "not sent: daily limit" in (tmp / "autonomy" / "journal" / "2026-12-04.md").read_text()


def test_research_is_untrusted_memory(life):
    tmp, sent, ok = life
    st = autonomy.load_state(); st["curiosities"] = ["TLS callback'ler"]; autonomy.save_state(st)
    out = autonomy.tick(DAY, FakeLLM(decision("research", thought="TLS callback'lere bakayım", topic="TLS callback'ler")),
                        research=lambda topic: f"{topic}: PE'de TLS dizini, entry'den önce çalışır. [kaynak]", **ok)
    assert "researched" in out
    [e] = memory.Memory().list()
    assert e.untrusted and e.scope == "general"
    assert autonomy.load_state()["curiosities"] == []  # araştırılan merak listeden çıktı


def test_quiet_hours_parsing():
    assert autonomy.in_quiet_hours(datetime(2026, 1, 1, 23, 30), "23:00-09:00")
    assert autonomy.in_quiet_hours(datetime(2026, 1, 1, 8, 59), "23:00-09:00")
    assert not autonomy.in_quiet_hours(datetime(2026, 1, 1, 9, 0), "23:00-09:00")
    assert autonomy.in_quiet_hours(datetime(2026, 1, 1, 13, 0), "12:00-14:00")


def test_daily_memory_maintenance_runs_once(life):
    tmp, sent, ok = life
    st = autonomy.load_state(); st.pop("consolidated"); autonomy.save_state(st)
    out = autonomy.tick(DAY, FakeLLM(), **ok)  # özetlenecek ham kayıt yok: model çağrılmaz
    assert "memory maintenance" in out and autonomy.load_state()["consolidated"] == "2026-12-04"
    st = autonomy.load_state(); st.pop("next_wake"); autonomy.save_state(st)
    assert "dream" in autonomy.tick(DAY + timedelta(hours=1), FakeLLM(decision()), **ok)  # bugün tekrar yok


def test_same_research_topic_not_repeated(life):
    """Gerçek tick'lerde aynı CRC-32 sorusu TR/EN farklı sözlerle üç kez araştırıldı."""
    tmp, sent, ok = life
    calls = []
    r = lambda topic: calls.append(topic) or "sonuç"
    topics = ["Neden Ethernet CRC-32 algoritmasında bit tersleme zorunlu?",
              "Why does Ethernet CRC-32 require bit reversal on GPUs?"]
    for i, t in enumerate(topics):
        out = autonomy.tick(DAY + timedelta(hours=i), FakeLLM(decision("research", thought=f"düşünce {i} {t}", topic=t)),
                            research=r, **ok)
        st = autonomy.load_state(); st.pop("next_wake"); autonomy.save_state(st)
    assert len(calls) == 1 and "same topic was not researched again" in out
    assert autonomy.same_topic("TLS callback'ler", "TLS callbacks in PE")
    assert not autonomy.same_topic("CAS döngüsü ABA problemi", "Rust ownership modeli")
