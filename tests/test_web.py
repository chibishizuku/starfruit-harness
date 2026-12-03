"""Web API testleri: gerçek HTTP sunucusu (rastgele port), sahte LLM'li ajan."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from asistan import web_api  # noqa: E402
from asistan.core import memory  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from test_core import LARGE, FakeLLM  # noqa: E402


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    made = []

    def factory(mode):
        a = Agent(mode, comp=LARGE, llm=FakeLLM("birinci cevap", "ikinci cevap"), interactive=True)
        made.append(a)
        return a
    app = web_api.App(agent_factory=factory, use_memory=False)
    srv = web_api.serve("127.0.0.1", 0, app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", app, made
    srv.shutdown()


def test_page_token_and_session(server):
    url, app, made = server
    assert httpx.get(url + "/").status_code == 200
    assert httpx.post(url + "/api/ask", json={"question": "selam"}).status_code == 401
    assert httpx.post(url + "/api/ask", json={"question": "selam"}, headers={"Authorization": "Bearer yanlis"}).status_code == 401
    h = {"Authorization": f"Bearer {app.token}"}
    r1 = httpx.post(url + "/api/ask", json={"question": "selam", "mode": "companion"}, headers=h).json()
    assert r1["answer"] == "birinci cevap"
    r2 = httpx.post(url + "/api/ask", json={"question": "devam", "session": r1["session"]}, headers=h).json()
    assert r2["answer"] == "ikinci cevap" and len(made) == 1  # aynı oturum, aynı ajan
    assert (memory.STATE / "sessions" / f"{r1['session']}.json").exists()
    assert "host_shell" not in made[0].tools  # web'de T3 yok


def test_body_limit(server):
    url, app, _ = server
    r = httpx.post(url + "/api/ask", content=b"x" * (web_api.MAX_BODY + 1),
                   headers={"Authorization": f"Bearer {app.token}", "Content-Type": "application/json"})
    assert r.status_code == 413
