"""Süren konuşma + KV snapshot testleri (sahte llama-server slot API'si)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from asistan import config  # noqa: E402
from asistan.core import memory, session  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from test_core import LARGE, FakeLLM  # noqa: E402


class FakeHttp:
    def __init__(self, model="/m/a.gguf"):
        self.model, self.calls = model, []

    def get(self, url, timeout=None):
        return Resp({"model_path": self.model})

    def post(self, url, json=None, timeout=None):
        self.calls.append((url.split("action=")[1], json["filename"]))
        return Resp({"n_saved": 1234, "n_restored": 1234})


class Resp:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d

    def raise_for_status(self):
        pass


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    return tmp_path


def kv(monkeypatch, on: bool):
    f = copy.deepcopy(config.features())
    f["kv_snapshot"]["enabled"] = on
    monkeypatch.setattr(config, "features", lambda: f)


def test_session_save_and_resume(st):
    a = Agent("companion", comp=LARGE, llm=FakeLLM("merhaba Yuzuru"))
    a.ask("selam")
    a.notes = "konu: Frieren"
    session.save("s1", a)
    b = Agent("companion", comp=LARGE, llm=FakeLLM())
    session.restore_into(b, session.load("last"))
    assert b.messages[0] == a.messages[0] and b.messages[1:] == a.messages[1:] and b.notes == "konu: Frieren"


def test_snapshot_roundtrip_and_model_change(st, monkeypatch):
    kv(monkeypatch, False)
    assert session.snapshot("s1", FakeHttp()) == "kv snapshot kapalı"
    kv(monkeypatch, True)
    http = FakeHttp()
    assert "kaydedildi" in session.snapshot("s1", http)
    assert "geri yüklendi" in session.restore("s1", http)
    assert http.calls == [("save", "s1.bin"), ("restore", "s1.bin")]
    other = FakeHttp(model="/m/b.gguf")  # model değişti
    assert "model değişmiş" in session.restore("s1", other)
    assert not (session.sessions_dir() / "s1.kv.json").exists() and other.calls == []


def test_forget_wipes_sessions_and_snapshots(st, monkeypatch):
    kv(monkeypatch, True)
    a = Agent("companion", comp=LARGE, llm=FakeLLM("x"))
    a.ask("gizli konu")
    session.save("s1", a)
    session.snapshot("s1", FakeHttp())
    (st / "slots").mkdir()
    (st / "slots" / "s1.bin").write_bytes(b"kv")
    mem = memory.Memory()
    i = mem.add("gizli konu konuşuldu", "personal")
    out = mem.forget([i])
    assert any("KV snapshot" in o for o in out)
    assert not list(session.sessions_dir().glob("*")) and not (st / "slots" / "s1.bin").exists()
