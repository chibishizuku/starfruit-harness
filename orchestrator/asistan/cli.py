"""asistan — komut satırı.

  asistan ask "soru"                 lock-in modu, RE paketi (stdin doluysa yapıştırılan içerik olarak alınır)
  asistan ask -c "soru"              companion modu (rahat, daha yüksek temperature; web iki modda da açık)
  asistan ask --clip "bu ne yapıyor?" (Wayland clipboard'u yapıştırılan içerik olarak)
  asistan ask -f sample.bin "..."     (dosya sandbox /work içine konur)
  asistan ask --profile large --off trace_hint ...   (telafi profili, config/profiles.toml)
  Önekler: !q hızlı (thinking kapalı), !d derin (varsayılan), !v doğrulama (varsayılan zaten açık), !c companion
  asistan fb <id> good|bad ["düzeltilmiş cevap / not"]   (Seviye 2 geri bildirim kaydı)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import config
from .core.agent import Agent

STATE = Path("/data/llm/state")
TRAJ = STATE / "trajectories"
FEEDBACK = STATE / "feedback.jsonl"


def _parse_overrides(q: str) -> tuple[str, bool, bool]:
    """Notlardaki manuel override: !q hızlı (thinking kapalı), !d derin, !v doğrulama; !c companion modu."""
    think, companion = True, False
    changed = True
    while changed:
        changed = False
        for tok in ("!q", "!d", "!v", "!c"):
            if q.startswith(tok):
                if tok == "!c":
                    companion = True
                else:
                    think = tok != "!q"
                q = q[len(tok):].lstrip()
                changed = True
    return q, think, companion


def _save_trajectory(rec: dict) -> None:
    TRAJ.mkdir(parents=True, exist_ok=True)
    with open(TRAJ / f"{datetime.now():%Y-%m}.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def cmd_ask(a) -> int:
    question, think, companion = _parse_overrides(" ".join(a.question))
    a.companion = a.companion or companion
    paste = None
    if a.clip:
        paste = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, text=True).stdout
    elif not sys.stdin.isatty():
        paste = sys.stdin.read()
    files = {Path(p).name: Path(p).read_bytes() for p in (a.file or [])}

    def ev(kind, name, payload):
        if a.verbose:
            print(f"\n--- {kind}: {name}\n{payload[:2000]}", file=sys.stderr)
        elif kind == "tool":
            print(f"  · {name}", file=sys.stderr)

    mode = "companion" if a.companion else "lockin"
    comp = config.load_profile(a.profile, off=tuple(a.off or ()), on=tuple(a.on or ()))
    agent = Agent(mode=mode, packs=a.pack, comp=comp, think=think)
    t0 = time.time()
    turn = agent.ask(question, paste=paste, files=files, on_event=ev)
    print(turn.answer)
    claims = []
    if not a.no_verify and turn.answer and agent.mode.verify:  # companion'da doğrulama = kaynak gösterme
        print("\n  · iddialar doğrulanıyor...", file=sys.stderr)
        for pack, items in agent.verify(turn.answer, files):
            claims += items
            if items:
                print("\n" + pack.render_verification(items))
    tid = uuid.uuid4().hex[:8]
    _save_trajectory({
        "id": tid, "time": datetime.now().isoformat(timespec="seconds"), "scope": agent.mode.scope,
        "mode": mode, "packs": [p.name for p in agent.packs], "profile": comp.profile,
        "sanitized": False,  # IOC/örneğe özgü içerik henüz temizlenmedi (eğitime girmeden önce şart)
        "think": think, "question": question, "paste_sha256": hashlib.sha256((paste or "").encode()).hexdigest(),
        "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()},
        "messages": agent.messages, "tool_log": turn.tool_log,
        "claims": [c.__dict__ for c in claims], "steps": turn.steps, "seconds": round(time.time() - t0, 1),
    })
    tps = [t.get("predicted_per_second") for t in turn.timings if t.get("predicted_per_second")]
    print(f"\n[id {tid} · {turn.steps} adım · {time.time() - t0:.0f}s"
          + (f" · ~{sum(tps)/len(tps):.0f} tok/s" if tps else "") + "]", file=sys.stderr)
    return 0


def cmd_fb(a) -> int:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(FEEDBACK, "a") as f:
        f.write(json.dumps({"id": a.id, "verdict": a.verdict, "note": " ".join(a.note),
                            "time": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
    print("kaydedildi")
    return 0


def cmd_scan(a) -> int:
    """capa + FLOSS'u zaman sınırsız (30 dk) çalıştırıp önbelleğe yazar; sonra `ask -f` triyajda kullanır."""
    from .packs.re import scans
    for path in a.files:
        data = Path(path).read_bytes()
        for tool in ("capa", "floss"):
            t0 = time.time()
            print(f"{Path(path).name}: {tool} ...", file=sys.stderr, flush=True)
            print(scans.scan(tool, path, data, timeout=1800))
            print(f"  ({time.time() - t0:.0f}s)", file=sys.stderr)
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="asistan")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ask")
    s.add_argument("question", nargs="+")
    s.add_argument("-f", "--file", action="append")
    s.add_argument("--clip", action="store_true")
    s.add_argument("--no-verify", action="store_true")
    s.add_argument("-c", "--companion", action="store_true", help="companion modu (lock-in yerine)")
    s.add_argument("--pack", action="append", help="paket (varsayılan: modunki; lock-in -> re). Tekrarlanabilir")
    s.add_argument("--profile", help=f"telafi profili (config/profiles.toml; varsayılan {config.DEFAULT_PROFILE})")
    s.add_argument("--off", action="append", help="profildeki bir telafiyi kapat (tekrarlanabilir)")
    s.add_argument("--on", action="append", help="profildeki bir telafiyi aç (tekrarlanabilir)")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_ask)
    s = sub.add_parser("scan", help="capa + FLOSS (yavaş) sonuçlarını önceden hesapla")
    s.add_argument("files", nargs="+")
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("fb")
    s.add_argument("id")
    s.add_argument("verdict", choices=["good", "bad"])
    s.add_argument("note", nargs="*")
    s.set_defaults(fn=cmd_fb)
    a = p.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
