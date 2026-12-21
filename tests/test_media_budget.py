"""Image input and the pre-send context-budget guard (no GPU, no real model)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
import httpx

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))

from mirai import config  # noqa: E402
from mirai.cli import _image_data_url  # noqa: E402
from mirai.core.agent import Agent  # noqa: E402
from mirai.core.llm import ContextBudgetError, LLM, Reply  # noqa: E402
from mirai.core.tools import Tool, ToolContext, execute, function_spec  # noqa: E402
from test_core import FakeLLM, LARGE  # noqa: E402


class CaptureLLM:
    def __init__(self):
        self.seen: list[list[dict]] = []

    def chat(self, messages, tools=None, **kw):
        self.seen.append(copy.deepcopy(messages))
        return Reply(content="ok", reasoning="", tool_calls=[])


def test_image_content_is_sent_then_stripped():
    llm = CaptureLLM()
    a = Agent("companion", comp=LARGE, llm=llm)
    turn = a.ask("bu resimde ne var?", images=["data:image/png;base64,iVBORw0KGgo="])
    assert turn.answer == "ok"
    sent = llm.seen[0][-1]["content"]
    assert isinstance(sent, list)
    assert sent[0]["type"] == "text" and "bu resimde ne var?" in sent[0]["text"]
    assert sent[1] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}
    # The payload is not kept in the transient transcript: only a marker remains.
    saved = json.dumps(a.messages, ensure_ascii=False)
    assert "data:image/" not in saved
    assert "image attached in this turn" in saved


def test_context_budget_guard(monkeypatch):
    monkeypatch.setattr(config, "CTX_TOKENS", 100)
    a = Agent("companion", comp=LARGE, llm=FakeLLM("ok"))
    with pytest.raises(ContextBudgetError):
        a._check_budget()


def test_image_data_url(tmp_path):
    p = tmp_path / "shot.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    url = _image_data_url(str(p))
    assert url.startswith("data:image/png;base64,")


def test_llm_capabilities_image_support():
    def handler(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{
            "id": "qwen4", "context_length": 131072,
            "architecture": {"input_modalities": ["text", "image"]},
        }]})

    llm = LLM(base_url="http://test")
    llm.http = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://test")
    assert llm.supports_images() is True
    assert llm.capabilities()["context"] == 131072


def test_mode_context_and_tool_hooks(monkeypatch):
    monkeypatch.setattr(config, "CTX_TOKENS", 131072)
    monkeypatch.setattr(config, "COMPANION_CTX_TOKENS", 98304)
    assert config.ctx_tokens("lockin") == 131072
    assert config.ctx_tokens("companion") == 98304

    tool = Tool(function_spec("x", "test", {}, []), lambda args, ctx: "ran")
    blocked = ToolContext(pre_execute=lambda name, args, ctx: "denied")
    assert execute({"x": tool}, "x", "{}", blocked) == "denied"
    rewritten = ToolContext(post_execute=lambda name, args, out, ctx: out + "!")
    assert execute({"x": tool}, "x", "{}", rewritten) == "ran!"
