"""Uzaktan arayüz (notlar: "Uzaktan web: WireGuard"). Varsayılan KAPALI: features.toml [web_api].

  mirai web          -> http://<host>:<port>/  (sayfa)  ve  POST /api/ask  (JSON, Bearer token)

Güvenlik:
  - Varsayılan 127.0.0.1. Uzaktan erişim için host = WireGuard arayüzünün IP'si; şifreleme WireGuard'da (TLS yok).
  - Her API isteği token ister (state/web-token, ilk çalıştırmada üretilir, sabit zamanlı karşılaştırma).
  - T3 web'den hiç sunulmaz (onaylayacak terminal yok). T2 features.toml şartlarıyla.
  - Gövde en fazla 2 MB. Model çağrıları tek tek (sunucuda tek slot).
"""
from __future__ import annotations

import hmac
import json
import secrets
import threading
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config
from .core import memory

MAX_BODY = 2 * 1024 * 1024

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Mirai</title><style>body{font:15px system-ui;max-width:860px;margin:2em auto;padding:0 1em}
textarea,input,select{width:100%;box-sizing:border-box;margin:.3em 0;font:inherit}textarea{height:6em}
pre{white-space:pre-wrap;background:#f4f4f4;padding:1em}</style>
<h3>Mirai</h3><input id=t type=password placeholder="token (state/web-token)">
<select id=m><option value=companion>companion</option><option value=lockin>lock-in</option></select>
<textarea id=p placeholder="paste (optional)"></textarea><textarea id=q placeholder="question"></textarea>
<button onclick=ask()>ask</button> <button onclick="s=null;o.textContent=''">new session</button><pre id=o></pre>
<script>let s=null;t.value=localStorage.t||'';async function ask(){localStorage.t=t.value;o.textContent+='\\n> '+q.value+'\\n...';
const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+t.value},
body:JSON.stringify({question:q.value,paste:p.value||null,mode:m.value,session:s})});const j=await r.json();
s=j.session||s;o.textContent=o.textContent.replace(/\\.\\.\\.$/,'')+(j.answer||j.error)+'\\n';q.value='';p.value=''}</script>"""


def token() -> str:
    p = memory.STATE / "web-token"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_urlsafe(24))
        p.chmod(0o600)
    return p.read_text().strip()


class App:
    """İstek işleyicinin kullandığı durum. `agent_factory(mode)` testlerde sahte LLM'li ajan verir."""

    def __init__(self, agent_factory=None, use_memory: bool = True):
        self.lock = threading.Lock()
        self.sessions: dict[str, object] = {}
        self.agent_factory = agent_factory or self._default_agent
        self.memory = memory.Memory() if use_memory else None
        self.token = token()
        from .core import session
        self.epoch = session.forget_epoch()

    def _default_agent(self, mode: str):
        from .core.agent import Agent
        return Agent(mode=mode, comp=config.load_profile(), memory=self.memory, interactive=True, approve=None)

    def ask(self, body: dict) -> dict:
        mode = body.get("mode") if body.get("mode") in config.MODES else "companion"
        question = str(body.get("question") or "").strip()
        if not question:
            return {"error": "empty question"}
        sid = body.get("session")
        with self.lock:
            from .core import session
            if (ep := session.forget_epoch()) != self.epoch:
                # `mem forget` çalıştı: açık oturumların mesajlarında (ve system prompt'taki bloklarda) unutulan bilgi
                # olabilir. Hepsi atılır; istemci new sessionla devam eder.
                self.sessions.clear()
                self.epoch = ep
            agent = self.sessions.get(sid) if sid else None
            if agent is None:
                sid = f"web-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
                agent = self.sessions[sid] = self.agent_factory(mode)
            from . import autonomy
            autonomy.touch_user_active()
            turn = agent.ask(question, paste=body.get("paste") or None)
            from .core import session
            session.save(sid, agent)
            # CLI ile aynı kayıt: `mirai fb ID` web cevaplarına da işler, bellek kökeni (unut) trajectory'ye ulaşır.
            from .cli import save_trajectory
            tid = save_trajectory(agent, turn, question, session=sid)
            if self.memory is not None:
                used_web = any(t["tool"] in ("web_search", "web_fetch") for t in turn.tool_log)
                self.memory.record_turn(agent.llm, agent.mode.name, question, turn.answer, used_web, tid,
                                        keywords=agent.last_keywords, note_prompt=agent.note_prompt(),
                                        sensitive_topics=turn.sensitive_topics,
                                        guard=agent.memory_guard)
        return {"answer": turn.answer, "session": sid, "id": tid, "steps": turn.steps, "notes": turn.notes}


def make_handler(app: App):
    class H(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode())

        def do_GET(self):
            if self.path == "/":
                self._send(200, PAGE.encode(), "text/html")
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/ask":
                return self._json(404, {"error": "not found"})
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), f"Bearer {app.token}".encode()):
                return self._json(401, {"error": "token required"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._json(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._json(400, {"error": "not JSON"})
            try:
                self._json(200, app.ask(body))
            except Exception as e:  # model sunucusu kapalı vb.
                self._json(502, {"error": f"{e.__class__.__name__}: {e}"[:300]})

        def log_message(self, fmt, *args):  # erişim logu stderr'e kısa
            pass
    return H


def serve(host: str | None = None, port: int | None = None, app: App | None = None) -> ThreadingHTTPServer:
    cfg = config.features()["web_api"]
    srv = ThreadingHTTPServer((host or cfg["host"], port if port is not None else cfg["port"]), make_handler(app or App()))
    return srv
