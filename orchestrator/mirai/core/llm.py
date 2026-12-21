"""OpenAI-compatible model client (Strata, llama.cpp or a remote endpoint)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import httpx

BASE_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8080")
MODEL = os.environ.get("LLM_MODEL", "poc")
API_KEY = os.environ.get("LLM_API_KEY", "")


class ContextBudgetError(RuntimeError):
    """The prompt is already larger than the context served by the model server.

    The active server context is the ceiling; `Agent` caps its working context to it. Raising
    this before the request gives the CLI one clear error instead of a server 400 / 500
    traceback or a truncated answer.
    """


@dataclass
class Reply:
    content: str
    reasoning: str
    tool_calls: list[dict]
    timings: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


class LLM:
    def __init__(self, base_url: str = BASE_URL, timeout: float = 900):
        headers = {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}
        self.http = httpx.Client(base_url=base_url, timeout=timeout, headers=headers)
        self._capabilities: dict | None = None

    def capabilities(self) -> dict:
        """Best-effort model capabilities from the OpenAI-compatible `/v1/models` endpoint.

        DSH checks model capabilities before a request; this is the small version Mirai needs
        for image input. Unknown endpoints (or an old server) return an empty dict and the
        harness proceeds without blocking.
        """
        if self._capabilities is not None:
            return self._capabilities
        caps: dict = {}
        try:
            r = self.http.get("/v1/models", timeout=5)
            r.raise_for_status()
            models = r.json().get("data") or []
            if models:
                m = models[0]
                arch = m.get("architecture") or {}
                modalities = arch.get("input_modalities") or []
                caps = {
                    "model": m.get("id") or m.get("model"),
                    "context": m.get("context_length") or m.get("max_model_len"),
                    "images": "image" in modalities if modalities else None,
                }
        except Exception:
            caps = {}
        self._capabilities = caps
        return caps

    def supports_images(self) -> bool | None:
        """True/False when the server declares it; None when it does not declare capabilities."""
        return self.capabilities().get("images")

    def chat(self, messages: list[dict], *, tools: list[dict] | None = None, temperature: float = 0.2,
             max_tokens: int = 4096, think: bool = True, json_schema: dict | None = None,
             top_p: float = 0.95, top_k: int = 20, presence_penalty: float = 0.0,
             reasoning_budget: int | None = None) -> Reply:
        body: dict = {
            "model": MODEL,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "max_tokens": max_tokens,
            "cache_prompt": True,  # sabit önek (system prompt + araç şemaları) cache'ten gelir
            "presence_penalty": presence_penalty,
            "chat_template_kwargs": {"enable_thinking": think},
        }
        if think and reasoning_budget is not None:
            # Bütçe dolunca sunucu düşünmeyi bu mesajla kapatıp cevaba geçirir.
            body["reasoning_budget_tokens"] = reasoning_budget
            body["reasoning_budget_message"] = (
                "\n\nThinking budget reached. I will now act on what I have: call a tool or answer.\n")
        if tools:
            body["tools"] = tools
        if json_schema is not None:
            # Gramer kısıtlı çıktı: şema GBNF'e çevrilip örnekleme sırasında CPU'da uygulanır.
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "out", "schema": json_schema, "strict": True}}
        r = self.http.post("/v1/chat/completions", json=body)
        if r.status_code >= 400:
            text = (r.text or "").lower()
            if r.status_code in (400, 413) and ("context" in text or "too long" in text or "exceed" in text):
                raise ContextBudgetError(
                    f"model server rejected the request ({r.status_code}): {r.text[:500]}")
            r.raise_for_status()
        d = r.json()
        msg = d["choices"][0]["message"]
        return Reply(
            content=msg.get("content") or "",
            reasoning=msg.get("reasoning_content") or "",
            tool_calls=msg.get("tool_calls") or [],
            timings=d.get("timings", {}),
            raw=d,
        )

    def json(self, messages: list[dict], schema: dict, **kw) -> dict:
        rep = self.chat(messages, json_schema=schema, think=kw.pop("think", False), **kw)
        return json.loads(rep.content)
