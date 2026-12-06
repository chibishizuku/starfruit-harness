"""asistan — komut satırı.

  asistan ask "soru"                 lock-in modu, RE paketi (stdin doluysa yapıştırılan içerik olarak alınır)
  asistan chat [-l] [--resume ID|last]   süren konuşma (companion; -l lock-in), kaydet/devam, KV snapshot
  asistan ask -c "soru"              companion modu (rahat, daha yüksek temperature; web iki modda da açık)
  asistan ask --clip "bu ne yapıyor?" (Wayland clipboard'u yapıştırılan içerik olarak)
  asistan ask -f sample.bin "..."     (dosya sandbox /work içine konur)
  asistan ask --profile large --off trace_hint ...   (telafi profili, config/profiles.toml)
  Önekler: !q hızlı (thinking kapalı), !d derin (varsayılan), !v doğrulama (varsayılan zaten açık), !c companion
  asistan fb <id> good|bad ["not"] [--fix "doğru cevap"]  (Seviye 2; --fix: DPO çifti)
  asistan learn status|star|train [--dry-run]|convert|gate|activate|rollback   (öğrenme hattı, varsayılan kapalı)
  asistan mem list [--scope re]      bellekteki kayıtlar (--scope self: karakterin kendi tercihleri ve nedenleri)
  asistan mem forget 12 15           unut: kayıt + indeks + kaynak trajectory ve geri bildirim
  asistan mem consolidate            ham -> özet, benzerleri birleştir, önem düşür (otonomi günde bir yapar)
  asistan ask --no-memory ...        bu soruda bellek okunmaz/yazılmaz
  asistan life on|off|status|tick     otonom döngü (companion); asistan sus 3h; asistan journal [--inbox]
  asistan skill list|drafts|approve AD   skill kütüphanesi (modelin taslakları onaysız yüklenmez)
  asistan web                        uzaktan arayüz (varsayılan kapalı; token'lı, WireGuard üzerinden)
  asistan sanitize                   trajectory'lerin IOC'siz kopyası (state/trajectories-clean, sadece re)
"""
from __future__ import annotations

import argparse
import re
import hashlib
import json
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .core.agent import Agent
from .core.memory import STATE as MEMORY_STATE, Memory

STATE = MEMORY_STATE  # ASISTAN_STATE ile değiştirilebilir (testler)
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


def visible(s: str) -> str:
    """Onay ekranında gösterilecek metin: yazdırılamayan her karakter (\\r, ESC, satır sonu, sağdan-sola işareti
    U+202E gibi biçim karakterleri) kaçış dizisi olarak görünür. Yoksa model, ekranda zararsız bir komut gösterip
    başka bir şey çalıştırtabilir (terminal escape injection; incelemede bulundu, 2026-12-06)."""
    return "".join(c if c.isprintable() else (f"\\x{ord(c):02x}" if ord(c) < 0x100 else f"\\u{ord(c):04x}")
                   for c in s)


def _approve_tty(command: str, reason: str) -> bool | str:
    """T3 onayı: stdin yapıştırma için kullanılıyor olsa da terminalden (/dev/tty) sorar.
    `e` -> True (çalışır); boş / `h` -> False; başka bir metin -> ret + o metin modele düzeltme olarak gider.
    Gösterilen, çalışacak olanın AYNISI (kontrol karakterleri görünür hâlde)."""
    try:
        with open("/dev/tty", "r+") as tty:
            tty.write(f"\n\033[1;33m[T3] Model GERÇEK sistemde çalıştırmak istiyor:\033[0m\n  {visible(command)}\n"
                      f"  sebep: {visible(reason) or '-'}\nÇalıştırılsın mı? [e/H, ya da ne yapmasını istediğini yaz] ")
            tty.flush()
            ans = tty.readline().strip()
            if ans.lower() == "e":
                return True
            return ans if ans.lower() not in ("", "h", "hayır", "n", "no") else False
    except OSError:
        return False


def _save_trajectory(rec: dict) -> None:
    TRAJ.mkdir(parents=True, exist_ok=True)
    with open(TRAJ / f"{datetime.now():%Y-%m}.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def cmd_ask(a) -> int:
    from . import autonomy
    autonomy.touch_user_active()  # sen yazarken otonom döngü bekler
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
    memory = None if a.no_memory else Memory()
    agent = Agent(mode=mode, packs=a.pack, comp=comp, think=think, memory=memory, interactive=True,
                  approve=_approve_tty)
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
        "recalled": turn.recalled,
    })
    if memory is not None:
        used_web = any(t["tool"] in ("web_search", "web_fetch") for t in turn.tool_log)
        if turn.recalled:
            print(f"  · bellekten getirildi: {turn.recalled}", file=sys.stderr)
        print("  · " + memory.record_turn(agent.llm, mode, question, turn.answer, used_web, tid,
                                                 keywords=agent.last_keywords), file=sys.stderr)
    tps = [t.get("predicted_per_second") for t in turn.timings if t.get("predicted_per_second")]
    print(f"\n[id {tid} · {turn.steps} adım · {time.time() - t0:.0f}s"
          + (f" · ~{sum(tps)/len(tps):.0f} tok/s" if tps else "") + "]", file=sys.stderr)
    return 0


def cmd_chat(a) -> int:
    """Süren konuşma. Komutlar: /exit (kaydet, çık), /paste (yapıştır; tek satırda EOF ile biter), /notes."""
    from . import autonomy
    from .core import session
    mode = "lockin" if a.lockin else "companion"
    comp = config.load_profile(a.profile)
    memory = None if a.no_memory else Memory()
    agent = Agent(mode=mode, packs=a.pack, comp=comp, memory=memory, interactive=True, approve=_approve_tty)
    sid = session.new_id()
    if a.resume:
        saved = session.load(a.resume)
        sid = saved["id"]
        session.restore_into(agent, saved)
        print(f"oturum {sid} devam ediyor ({len(saved['messages'])} mesaj); {session.restore(sid)}", file=sys.stderr)
    print(f"[{mode} · oturum {sid} · /exit ile çık]", file=sys.stderr)
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            line = "/exit"
        if not line:
            continue
        if line == "/exit":
            break
        if line == "/notes":
            print(agent.notes or "(not yok)")
            continue
        paste = None
        if line == "/paste":
            buf = []
            while (l := input()) != "EOF":
                buf.append(l)
            paste, line = "\n".join(buf), input("soru> ").strip()
        autonomy.touch_user_active()
        turn = agent.ask(line, paste=paste, on_event=lambda k, n, p: print(f"  · {n}", file=sys.stderr) if k == "tool" else None)
        print(turn.answer + "\n")
        tid = uuid.uuid4().hex[:8]
        _save_trajectory({"id": tid, "time": datetime.now().isoformat(timespec="seconds"), "scope": agent.mode.scope,
                          "mode": mode, "packs": [p.name for p in agent.packs], "profile": comp.profile,
                          "sanitized": False, "session": sid, "question": line, "messages": agent.messages,
                          "tool_log": turn.tool_log, "claims": [], "steps": turn.steps, "recalled": turn.recalled})
        if memory is not None:
            used_web = any(t["tool"] in ("web_search", "web_fetch") for t in turn.tool_log)
            print("  · " + memory.record_turn(agent.llm, mode, line, turn.answer, used_web, tid,
                                              keywords=agent.last_keywords), file=sys.stderr)
    session.save(sid, agent)
    print(f"oturum kaydedildi: {sid} (devam: asistan chat --resume {sid}); {session.snapshot(sid)}", file=sys.stderr)
    return 0


def cmd_web(a) -> int:
    from . import web_api
    cfg = config.features()["web_api"]
    if not cfg.get("enabled"):
        print("web API kapalı: config/features.toml [web_api] enabled = true", file=sys.stderr)
        return 2
    if cfg["host"] not in ("127.0.0.1", "localhost"):
        print(f"UYARI: {cfg['host']} dinleniyor. Bu WireGuard arayüzünün IP'si olmalı (TLS yok, şifreleme WireGuard'da).",
              file=sys.stderr)
    srv = web_api.serve()
    print(f"http://{cfg['host']}:{cfg['port']}/  token: {web_api.token()}", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_features(a) -> int:
    f = config.features()
    notes = {"learning": f"yer={f['learning']['location']} base_model={f['learning']['train']['base_model'] or '-'}",
             "kv_snapshot": "asistan chat oturumları", "t2": f"lan_isolated={f['t2']['lan_isolated']} modlar={f['t2']['modes']}",
             "t3": f"snapshot_command={'var' if f['t3']['snapshot_command'] else 'YOK'}"
                   + ("" if f['t3']['snapshot_command'] else
                      (" (allow_no_snapshot: snapshot'sız çalışır)" if f['t3'].get('allow_no_snapshot')
                       else " -> T3 sunulmaz")),
             "web_api": f"{f['web_api']['host']}:{f['web_api']['port']}"}
    for k, v in notes.items():
        print(f"{k:<12} {'AÇIK ' if f[k].get('enabled') else 'kapalı'}  {v}")
    print("(config/features.toml)")
    return 0


def cmd_fb(a) -> int:
    """Seviye 2: açık geri bildirim. `--fix` ile (kötü cevap, düzeltilmiş cevap) çifti -> DPO verisi."""
    from .learning import data
    rec = data.record_feedback(a.id, a.verdict, " ".join(a.note), a.fix or "")
    print("kaydedildi" + (" (düzeltme çifti)" if rec.get("pair") else ""))
    return 0


def cmd_mem(a) -> int:
    mem = Memory()
    if a.action == "consolidate":
        from . import autonomy
        llm = None
        if autonomy.server_ok():
            from .core.llm import LLM
            llm = LLM()
        else:
            print("model sunucusu kapalı: ham -> özet adımı bekleyecek, diğerleri çalışıyor", file=sys.stderr)
        print(json.dumps(mem.consolidate(llm), ensure_ascii=False))
        return 0
    if a.action == "list":
        for e in mem.list(scope=a.scope):
            print(f"#{e.id:<4} {e.layer} {e.created[:16]} {e.scope:<8} imp={e.importance}"
                  f"{' untrusted' if e.untrusted else ''}  {e.text.splitlines()[0][:110]}")
        return 0
    ids = [int(x) for x in a.ids]
    if not ids:
        print("hangi kayıtlar? ör. asistan mem forget 12 15", file=sys.stderr)
        return 2
    for line in mem.forget(ids):
        print(line)
    return 0


def cmd_life(a) -> int:
    from . import autonomy
    st = autonomy.load_state()
    if a.action in ("on", "off"):
        st["enabled"] = a.action == "on"
        st.pop("next_wake", None)
        autonomy.save_state(st)
        print("otonom döngü " + ("açık (zamanlayıcı `asistan life tick` çağırmalı; bkz. docs/MIMARI.md)" if st["enabled"] else "kapalı"))
    elif a.action == "tick":
        print(autonomy.tick())
    else:
        cfg = autonomy.load_cfg()
        print(json.dumps({"enabled": st.get("enabled", cfg.get("enabled", False)), "next_wake": st.get("next_wake"),
                          "muted_until": st.get("muted_until"), "last": st.get("last"),
                          "messages": st.get("messages"), "curiosities": st.get("curiosities", []),
                          "limits": cfg["limits"]}, ensure_ascii=False, indent=1))
    return 0


def cmd_sus(a) -> int:
    from . import autonomy
    st = autonomy.load_state()
    if a.duration == "off":
        st.pop("muted_until", None)
        print("susturma kaldırıldı")
    else:
        m = re.fullmatch(r"(\d+)\s*([mhd])", a.duration)
        if not m:
            print("ör. asistan sus 3h | 45m | 1d | off", file=sys.stderr)
            return 2
        unit = {"m": "minutes", "h": "hours", "d": "days"}[m.group(2)]
        until = datetime.now() + timedelta(**{unit: int(m.group(1))})
        st["muted_until"] = until.isoformat(timespec="seconds")
        print(f"{until:%Y-%m-%d %H:%M}'e kadar sessiz")
    autonomy.save_state(st)
    return 0


def cmd_journal(a) -> int:
    from . import autonomy
    d = autonomy._dir() / "journal"
    for p in sorted(d.glob("*.md"))[-a.days:]:
        print(f"## {p.stem}\n{p.read_text()}")
    inbox = autonomy._dir() / "inbox.jsonl"
    if a.inbox and inbox.exists():
        print("## gelen kutusu")
        for l in inbox.read_text().splitlines()[-20:]:
            r = json.loads(l)
            print(f"- {r['time'][:16]} {r['message']}")
    return 0


def cmd_skill(a) -> int:
    from .core import skills
    if a.action == "list":
        from .core.agent import Agent
        ag = Agent(mode="lockin", packs=None, comp=config.load_profile(), llm=object())
        for s in sorted(ag.skills.values(), key=lambda s: s.name):
            print(f"{s.name:<28} {s.description}  ({s.path})")
        return 0
    if a.action == "drafts":
        for p in sorted(skills.drafts_dir().glob("*.md")) if skills.drafts_dir().exists() else []:
            s = skills.parse(p)
            print(f"{p.stem:<28} {s.description if s else '(geçersiz: name/description satırı yok)'}")
        return 0
    if not a.name:
        print("hangi taslak? asistan skill approve AD", file=sys.stderr)
        return 2
    src = skills.drafts_dir() / f"{a.name}.md"
    if not src.exists():
        print(f"taslak yok: {src}", file=sys.stderr)
        return 2
    print(src.read_text())
    if input("\nBu skill onaylansın mı? Model bunu her ilgili görevde talimat olarak okuyacak. [e/H] ").strip().lower() != "e":
        print("onaylanmadı")
        return 1
    print(f"onaylandı: {skills.approve(a.name)}")
    return 0


def cmd_learn(a) -> int:
    from .learning import adapters, star, train
    on = config.feature_on("learning")
    if a.action == "status":
        print(f"öğrenme hattı: {'AÇIK' if on else 'kapalı'} (config/features.toml [learning])")
        print(f"etkin adapter: {adapters.active() or '-'}")
        for name, m in adapters.listing():
            print(f"  {name:<28} {m.get('status', '?'):<14} örnek={m.get('examples', '?')} kapı={m.get('gate', {}).get('adapter', '-')}")
        return 0
    if a.action == "train" and a.dry_run:
        print(json.dumps(train.run(a.name, dry_run=True), ensure_ascii=False, indent=1))
        return 0
    if not on:
        print("öğrenme hattı kapalı: config/features.toml [learning] enabled = true (sadece `status` ve "
              "`train --dry-run` kapalıyken çalışır)", file=sys.stderr)
        return 2
    if a.action == "star":
        print(json.dumps(star.run(n=a.n), ensure_ascii=False))
    elif a.action == "train":
        print(json.dumps(train.run(a.name), ensure_ascii=False, indent=1))
    elif a.action == "convert":
        print(json.dumps(adapters.convert(a.name), ensure_ascii=False, indent=1))
    elif a.action == "gate":
        print(json.dumps(adapters.gate(a.name), ensure_ascii=False))
    elif a.action == "activate":
        print("etkin:", adapters.activate(None if a.name in (None, "none") else a.name), "(sunucuyu yeniden başlat)")
    elif a.action == "rollback":
        print("etkin:", adapters.rollback(), "(sunucuyu yeniden başlat)")
    return 0


def cmd_sanitize(a) -> int:
    from .core.sanitize import sanitize_dir
    scopes = tuple(a.scope or ["re"])
    rep = sanitize_dir(TRAJ, STATE / "trajectories-clean", scopes)
    print(f"temiz kopya: {STATE / 'trajectories-clean'} (kapsam: {', '.join(scopes)})")
    print(json.dumps(rep, ensure_ascii=False))
    print("not: kodlanmış/parçalanmış IOC'ler tanınmaz; dışarı (kiralık GPU) göndermeden önce gözden geçir.")
    return 0


def cmd_scan(a) -> int:
    """capa + FLOSS + Ghidra analizini zaman sınırsız (30 dk) çalıştırıp önbelleğe yazar; `ask -f` bunları kullanır."""
    from .packs.re import scans
    for path in a.files:
        data = Path(path).read_bytes()
        for tool in ("capa", "floss"):
            t0 = time.time()
            print(f"{Path(path).name}: {tool} ...", file=sys.stderr, flush=True)
            print(scans.scan(tool, path, data, timeout=1800))
            print(f"  ({time.time() - t0:.0f}s)", file=sys.stderr)
        if data.startswith(b"MZ") or data.startswith(b"\x7fELF"):
            from .packs.re import ghidra
            t0 = time.time()
            print(f"{Path(path).name}: ghidra analizi ...", file=sys.stderr, flush=True)
            print(ghidra.run(path, data, "list", timeout=1800)[:1500])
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
    s.add_argument("--no-memory", action="store_true", help="bu soruda bellek okunmaz/yazılmaz")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_ask)
    s = sub.add_parser("life", help="otonom döngü: status / tick / on / off")
    s.add_argument("action", choices=["status", "tick", "on", "off"], nargs="?", default="status")
    s.set_defaults(fn=cmd_life)
    s = sub.add_parser("sus", help="otonom döngüyü sustur: 3h, 45m, 1d, off")
    s.add_argument("duration")
    s.set_defaults(fn=cmd_sus)
    s = sub.add_parser("journal", help="hayal kurma / araştırma günlüğü")
    s.add_argument("-d", "--days", type=int, default=1)
    s.add_argument("--inbox", action="store_true", help="kendiliğinden gelen mesajlar da")
    s.set_defaults(fn=cmd_journal)
    s = sub.add_parser("learn", help="öğrenme hattı (varsayılan kapalı): status/star/train/convert/gate/activate/rollback")
    s.add_argument("action", choices=["status", "star", "train", "convert", "gate", "activate", "rollback"])
    s.add_argument("name", nargs="?")
    s.add_argument("-n", type=int, help="STaR görev sayısı")
    s.add_argument("--dry-run", action="store_true", help="train: veriyi ve ayarları doğrula, eğitme")
    s.set_defaults(fn=cmd_learn)
    s = sub.add_parser("skill", help="skill'ler: list / drafts / approve AD")
    s.add_argument("action", choices=["list", "drafts", "approve"])
    s.add_argument("name", nargs="?")
    s.set_defaults(fn=cmd_skill)
    s = sub.add_parser("sanitize", help="trajectory'lerin IOC'siz kopyası (eğitim verisi öncesi)")
    s.add_argument("--scope", action="append", help="varsayılan: re (kişisel kapsamlar bilinçli olarak dışarıda)")
    s.set_defaults(fn=cmd_sanitize)
    s = sub.add_parser("mem", help="bellek: list / forget")
    s.add_argument("action", choices=["list", "forget", "consolidate"])
    s.add_argument("ids", nargs="*")
    s.add_argument("--scope")
    s.set_defaults(fn=cmd_mem)
    s = sub.add_parser("chat", help="süren konuşma (varsayılan companion); --resume ID|last")
    s.add_argument("-l", "--lockin", action="store_true")
    s.add_argument("--resume")
    s.add_argument("--pack", action="append")
    s.add_argument("--profile")
    s.add_argument("--no-memory", action="store_true")
    s.set_defaults(fn=cmd_chat)
    s = sub.add_parser("features", help="altyapısı hazır, varsayılan kapalı özelliklerin durumu")
    s.set_defaults(fn=cmd_features)
    s = sub.add_parser("web", help="uzaktan arayüz (varsayılan kapalı; WireGuard ile)")
    s.set_defaults(fn=cmd_web)
    s = sub.add_parser("scan", help="capa + FLOSS (yavaş) sonuçlarını önceden hesapla")
    s.add_argument("files", nargs="+")
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("fb")
    s.add_argument("id")
    s.add_argument("verdict", choices=["good", "bad"])
    s.add_argument("note", nargs="*")
    s.add_argument("--fix", help="doğru cevap: (kötü, düzeltilmiş) çifti olarak saklanır (DPO)")
    s.set_defaults(fn=cmd_fb)
    a = p.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
