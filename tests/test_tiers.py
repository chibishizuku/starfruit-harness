"""T2 / T3 testleri: şartlardan biri eksikse araç hiç sunulmaz; onaysız hiçbir şey çalışmaz."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
sys.path.insert(0, str(Path(__file__).parent))

from mirai import config  # noqa: E402
from mirai.core import memory, sandbox  # noqa: E402
from mirai.core.agent import Agent  # noqa: E402
from mirai.core.tools import ToolContext, execute  # noqa: E402
from test_core import LARGE, FakeLLM  # noqa: E402


def set_tiers(monkeypatch, t2=None, t3=None):
    f = copy.deepcopy(config.features())
    # Testler gerçek features.toml'dan bağımsız (2026-12-06: T3 açılınca kurulu snapshot_command testleri bozdu).
    f["t2"].update({"enabled": False, "modes": ["companion"]}, **(t2 or {}))
    f["t3"].update({"enabled": False, "snapshot_command": "", "allow_no_snapshot": False}, **(t3 or {}))
    monkeypatch.setattr(config, "features", lambda: f)


def tools(mode="companion", **kw):
    return set(Agent(mode, comp=LARGE, llm=FakeLLM(), **kw).tools)


def test_t2_needs_every_condition(monkeypatch):
    monkeypatch.setattr(sandbox, "isolated_net_available", lambda: False)
    set_tiers(monkeypatch, t2={"enabled": True})
    assert "shell_net" not in tools(interactive=True)          # izole ağ (pasta) yok: T2 sunulmaz
    monkeypatch.setattr(sandbox, "isolated_net_available", lambda: True)
    assert "shell_net" in tools(interactive=True)
    assert "shell_net" not in tools(interactive=False)         # otonomi / eval / STaR
    assert "shell_net" not in tools("lockin", interactive=True)  # varsayılan modlar: sadece companion
    set_tiers(monkeypatch, t2={"enabled": False})
    assert "shell_net" not in tools(interactive=True)


def test_t2_runs_with_network_namespace_shared(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    seen = {}
    real = sandbox._exec

    def spy(argv, work, **kw):
        seen["net"] = kw.get("net")
        return real(argv, work, **kw)
    monkeypatch.setattr(sandbox, "_exec", spy)
    set_tiers(monkeypatch, t2={"enabled": True})
    a = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True)
    out = execute(a.tools, "shell_net", json.dumps({"command": "echo ok; test -f /etc/resolv.conf && echo dns"}), ToolContext())
    assert seen["net"] is True and "ok" in out
    execute(a.tools, "shell", json.dumps({"command": "true"}), ToolContext())
    assert seen["net"] is False  # normal shell hâlâ ağsız


def test_t3_never_runs_without_approval(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    set_tiers(monkeypatch, t3={"enabled": True})
    assert "host_shell" not in tools(interactive=True, approve=lambda c, r: True)  # snapshot yok, izin de yok
    set_tiers(monkeypatch, t3={"enabled": True, "allow_no_snapshot": True})
    assert "host_shell" not in tools(interactive=True)                      # onay fonksiyonu yok
    assert "host_shell" not in tools(interactive=False, approve=lambda c, r: True)
    marker = tmp_path / "ran"
    asked = []
    deny = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True, approve=lambda c, r: asked.append(c) or False)
    out = execute(deny.tools, "host_shell", json.dumps({"command": f"touch {marker}", "reason": "test"}), ToolContext())
    assert out.startswith("DENIED") and not marker.exists() and asked == [f"touch {marker}"]
    snap = tmp_path / "snap"
    set_tiers(monkeypatch, t3={"enabled": True, "snapshot_command": f"touch {snap}"})
    ok = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True, approve=lambda c, r: True)
    out = execute(ok.tools, "host_shell", json.dumps({"command": f"touch {marker} && echo yapildi", "reason": "test"}), ToolContext())
    assert "yapildi" in out and marker.exists() and snap.exists()
    log = [json.loads(l) for l in (tmp_path / "t3-log.jsonl").read_text().splitlines()]
    assert [r["approved"] for r in log] == [False, True]


def test_t3_aborts_when_snapshot_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    set_tiers(monkeypatch, t3={"enabled": True, "snapshot_command": "exit 1"})
    a = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True, approve=lambda c, r: True)
    out = execute(a.tools, "host_shell", json.dumps({"command": f"touch {tmp_path / 'x'}", "reason": "t"}), ToolContext())
    assert out.startswith("NOT RUN") and not (tmp_path / "x").exists()


def test_t3_feedback_is_a_denial_not_an_approval(monkeypatch, tmp_path):
    """Kullanıcı reddederken ne istediğini yazabilir (OpenCode CorrectedError). Boş olmayan metin truthy: yanlışlıkla
    onay sayılmamalı."""
    monkeypatch.setattr(memory, "STATE", tmp_path)
    set_tiers(monkeypatch, t3={"enabled": True, "allow_no_snapshot": True})
    marker = tmp_path / "ran"
    a = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True, approve=lambda c, r: "önce ls ile bak")
    out = execute(a.tools, "host_shell", json.dumps({"command": f"touch {marker}", "reason": "t"}), ToolContext())
    assert out.startswith("DENIED") and "önce ls ile bak" in out and not marker.exists()
    log = [json.loads(l) for l in (tmp_path / "t3-log.jsonl").read_text().splitlines()]
    assert log[-1]["approved"] is False and log[-1]["feedback"] == "önce ls ile bak"


def test_t3_timeout_is_reported_not_raised(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    set_tiers(monkeypatch, t3={"enabled": True, "allow_no_snapshot": True})
    a = Agent("companion", comp=LARGE, llm=FakeLLM(), interactive=True, approve=lambda c, r: True)
    out = execute(a.tools, "host_shell", json.dumps({"command": "sleep 5", "reason": "t", "timeout": 1}), ToolContext())
    assert out.startswith("TIMEOUT")


def test_t3_prompt_shows_control_characters():
    """Terminal escape injection: ekranda zararsız görünen komut başka bir şey çalıştıramamalı."""
    from mirai.cli import visible
    evil = "rm -rf ~/x\r\x1b[2Kecho merhaba"
    shown = visible(evil)
    assert "\x1b" not in shown and "\r" not in shown  # ham kontrol karakteri yok
    assert "\\x0d" in shown and "\\x1b" in shown and "rm -rf" in shown
    assert visible("ls \u202e") == "ls \\u202e"  # sağdan-sola işareti de görünür


# ---------------------------------------------------------------- kendi kaynağı, salt okunur (2026-12-06)

def test_source_view_read_only_and_answer_key_hidden(tmp_path, monkeypatch):
    import shutil
    import pytest
    from mirai.core import sandbox
    if not shutil.which("bwrap"):
        pytest.skip("bwrap yok")
    monkeypatch.delenv("MIRAI_NO_SRC", raising=False)
    monkeypatch.delenv("STARFRUIT_NO_SRC", raising=False)
    monkeypatch.delenv("ASISTAN_NO_SRC", raising=False)
    cmd = ("test -f /opt/mirai/orchestrator/mirai/core/agent.py && echo CODE; "
           "ls /opt/mirai/eval | grep -c jsonl; test -f /opt/mirai/eval/run.py && echo RUNPY; "
           "wc -c < /opt/mirai/env.local.sh; ls -A /opt/mirai/.git | wc -l; "
           "touch /opt/mirai/x 2>/dev/null || echo RO")
    out = sandbox.run_shell(cmd, tmp_path).stdout.split()
    want = ["CODE", "0", "RUNPY", *(["0"] if (sandbox.REPO / "env.local.sh").exists() else []), "0", "RO"]
    assert out == want
    monkeypatch.setenv("MIRAI_NO_SRC", "1")
    assert "CODE" not in sandbox.run_shell(cmd, tmp_path).stdout  # eval sırasında hiç yok


# ---------------------------------------------------------------- T2 ağ izolasyonu, gerçek bağlantılarla (2026-12-06)

def test_t2_network_is_isolated_from_home_and_host(tmp_path):
    """İnternet var; ev ağı (router, modem), host'un kendisi ve host'taki servisler yok; model route'ları
    değiştiremez. İnternet yoksa test atlanır (izolasyon kısmı yine de anlamlı olurdu ama "çalışıyor"u kanıtlamaz)."""
    import shutil
    if not (sandbox.isolated_net_available() and shutil.which("bwrap")):
        pytest.skip("pasta / bwrap yok")
    probe = ("curl -s -m 8 -o /dev/null -w 'net %{http_code}\\n' https://example.com || echo 'net FAIL'; "
             "for t in 192.168.127.1:80 192.168.1.1:80 10.0.0.1:80 127.0.0.1:8080 198.18.0.1:8080 198.18.0.1:445; do "
             "curl -s -m 3 -o /dev/null http://$t && echo \"open $t\" || echo \"closed $t\"; done; "
             "ip route add default via 1.1.1.1 2>/dev/null && echo 'route CHANGED' || echo 'route locked'")
    out = sandbox.run_shell(probe, tmp_path, net=True, timeout=60).stdout
    if "net FAIL" in out:
        pytest.skip("internet yok")
    assert "net 200" in out
    assert "open " not in out, out
    assert "route locked" in out
