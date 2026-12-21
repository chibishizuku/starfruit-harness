"""mirai: komut satırı (Python paketi `mirai`, komut `mirai`).

  mirai ask "soru"                 lock-in modu, RE paketi (stdin doluysa yapıştırılan içerik olarak alınır)
  mirai chat [-l] [--resume ID|last]   süren konuşma (companion; -l lock-in), kaydet/devam, KV snapshot
  mirai ask -c "soru"              companion modu (rahat, daha yüksek temperature; web iki modda da açık)
  mirai ask --clip "bu ne yapıyor?" (Wayland clipboard'u yapıştırılan içerik olarak)
  mirai ask --image shot.png "..."   (PNG/JPEG ekle; model görsel okuyabilmeli)
  mirai ask --screenshot "..."       (bölge seçip ekran görüntüsü ekle; grim + slurp)
  mirai ask -f sample.bin "..."     (dosya sandbox /work içine konur)
  mirai ask --profile large --off trace_hint ...   (telafi profili, config/profiles.toml)
  Önekler: !q hızlı (thinking kapalı), !d derin (varsayılan), !v doğrulama (varsayılan zaten açık), !c companion
  mirai fb <id> good|bad ["not"] [--fix "doğru cevap"]  (Seviye 2; --fix: DPO çifti)
  mirai learn status|star|train [--dry-run]|convert|gate|activate|rollback   (öğrenme hattı, varsayılan kapalı)
  mirai mem list [--scope re]      bellekteki kayıtlar (--scope self: karakterin kendi tercihleri ve nedenleri)
  mirai mem forget 12 15           unut: kayıt + indeks + kaynak trajectory ve geri bildirim
  mirai mem import DOSYA           Yuzuru hakkında notlar: [core] / [recall] / [sensitive: kelimeler] (yeniden: değiştirir)
  mirai mem consolidate            ham -> özet, benzerleri birleştir, önem düşür (otonomi günde bir yapar)
  mirai ask --no-memory ...        bu soruda bellek okunmaz/yazılmaz
  mirai life on|off|status|tick     otonom döngü (companion); mirai sus 3h; mirai journal [--inbox]
  mirai skill list|drafts|approve AD   skill kütüphanesi (modelin taslakları onaysız yüklenmez)
  mirai web                        uzaktan arayüz (varsayılan kapalı; token'lı, WireGuard üzerinden)
  mirai llm-server start|stop|status [--context 64k|96k|128k]   Strata sunucusu (systemd --user)
  mirai sanitize                   trajectory'lerin IOC'siz kopyası (state/trajectories-clean, sadece re)
  mirai --help / mirai KOMUT --help
"""
from __future__ import annotations

import argparse
import base64
import re
import hashlib
import json
import mimetypes
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style

from . import config
from .banner import print_chat_header
from .core.agent import Agent
from .core.llm import ContextBudgetError
from .core import memory as _memory
from .core.memory import Memory


def _state() -> Path:
    """Çalışma anında okunur (MIRAI_STATE; testler memory.STATE'i geçici dizine çevirir). Import anında sabitlenen
    yol, web API testinin trajectory'sini gerçek state'e yazdırıyordu (2026-12-07)."""
    return _memory.STATE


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
            tty.write(f"\n\033[1;33m[T3] The model wants to run this on the real system:\033[0m\n  {visible(command)}\n"
                      f"  reason: {visible(reason) or '-'}\nRun it? [y/N, or type what it should do instead] ")
            tty.flush()
            ans = tty.readline().strip()
            if ans.lower() in ("y", "yes", "e"):
                return True
            return ans if ans.lower() not in ("", "n", "no", "h", "hayır") else False
    except OSError:
        return False


def _save_trajectory(rec: dict) -> None:
    traj = _state() / "trajectories"
    traj.mkdir(parents=True, exist_ok=True)
    with open(traj / f"{datetime.now():%Y-%m}.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _image_data_url(path: str) -> str:
    """Read one image for the multimodal model. The file is not copied anywhere; only the request
    carries it. The transcript stores a marker, not the base64 payload (see Agent._strip_images)."""
    p = Path(path)
    data = p.read_bytes()
    if not data:
        raise ValueError(f"empty image: {path}")
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise ValueError(f"not an image: {path} ({mime})")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _clipboard_image_data_url() -> str | None:
    """Image currently on the Wayland clipboard (PNG/JPEG/WebP); None if there is none."""
    if not shutil.which("wl-paste"):
        print("wl-paste (wl-clipboard) is not installed for clipboard access", file=sys.stderr)
        return None
    try:
        types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=10).stdout.split()
    except subprocess.TimeoutExpired:
        print("could not read clipboard (timeout)", file=sys.stderr)
        return None
    mime = next((t for t in types if t.startswith("image/")), None)
    if not mime:
        print("no image on clipboard (text or empty)", file=sys.stderr)
        return None
    try:
        data = subprocess.run(["wl-paste", "--type", mime], capture_output=True, timeout=20).stdout
    except subprocess.TimeoutExpired:
        print("could not read clipboard image (timeout)", file=sys.stderr)
        return None
    if not data:
        print("clipboard image is empty", file=sys.stderr)
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _screenshot() -> bytes | None:
    """Wayland screenshot via grim; slurp lets the user pick a region if available."""
    if not shutil.which("grim"):
        print("grim is not installed for screenshots", file=sys.stderr)
        return None
    cmd = ["grim"]
    if shutil.which("slurp"):
        try:
            sel = subprocess.run(["slurp"], capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            print("region selection timed out", file=sys.stderr)
            return None
        if sel.returncode != 0 or not sel.stdout.strip():
            return None  # kullanıcı iptal etti
        cmd += ["-g", sel.stdout.strip()]
    try:
        shot = subprocess.run([*cmd, "-"], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        print("screenshot timed out", file=sys.stderr)
        return None
    if shot.returncode != 0 or not shot.stdout:
        print(f"could not take screenshot: {shot.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return None
    return shot.stdout


def save_trajectory(agent, turn, question: str, **extra) -> str:
    """Süren konuşmanın (chat, web API) bir turu için trajectory kaydı. Kimliği döner (`mirai fb ID`)."""
    tid = uuid.uuid4().hex[:8]
    _save_trajectory({"id": tid, "time": datetime.now().isoformat(timespec="seconds"), "scope": agent.mode.scope,
                      "mode": agent.mode.name, "packs": [p.name for p in agent.packs], "profile": agent.comp.profile,
                      "sanitized": False, **extra, "question": question, "messages": agent.messages,
                      "tool_log": turn.tool_log, "claims": [], "steps": turn.steps, "recalled": turn.recalled})
    return tid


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
    images: list[str] = []
    try:
        for p in a.image or []:
            images.append(_image_data_url(p))
    except OSError as e:
        print(f"could not read image: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.screenshot:
        shot = _screenshot()
        if shot is None:
            return 2
        images.append("data:image/png;base64," + base64.b64encode(shot).decode("ascii"))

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
    if images:
        check = getattr(agent.llm, "supports_images", None)
        if callable(check) and check() is False:
            print("error: the model server does not support image input (vision/mmproj may be off)", file=sys.stderr)
            return 2
    t0 = time.time()
    try:
        turn = agent.ask(question, paste=paste, files=files, on_event=ev, images=images or None)
    except ContextBudgetError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(turn.answer)
    if images:
        print("  · note: text/details read from images are unverified; verify critical ones as text.", file=sys.stderr)
    claims = []
    if not a.no_verify and turn.answer and agent.mode.verify:  # companion'da doğrulama = kaynak gösterme
        print("\n  · verifying claims...", file=sys.stderr)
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
            print(f"  · recalled from memory: {turn.recalled}", file=sys.stderr)
        print("  · " + memory.record_turn(agent.llm, mode, question, turn.answer, used_web, tid,
                                          keywords=agent.last_keywords, note_prompt=agent.note_prompt(),
                                          sensitive_topics=turn.sensitive_topics,
                                          guard=agent.memory_guard), file=sys.stderr)
    tps = [t.get("predicted_per_second") for t in turn.timings if t.get("predicted_per_second")]
    print(f"\n[id {tid} · {turn.steps} steps · {time.time() - t0:.0f}s"
          + (f" · ~{sum(tps)/len(tps):.0f} tok/s" if tps else "") + "]", file=sys.stderr)
    return 0


def cmd_chat(a) -> int:
    """Süren konuşma. Komutlar: /exit, /paste (EOF ile biter), /notes, /image DOSYA,
    /clip (panodaki görsel), /status."""
    from . import autonomy
    from .core import session
    mode = "lockin" if a.lockin else "companion"
    comp = config.load_profile(a.profile)
    memory = None if a.no_memory else Memory()
    def new_agent():
        return Agent(mode=mode, packs=a.pack, comp=comp, memory=memory, interactive=True, approve=_approve_tty)

    agent = new_agent()
    print_chat_header(agent)
    epoch = session.forget_epoch()
    sid = session.new_id()
    if a.resume:
        saved = session.load(a.resume)
        sid = saved["id"]
        session.restore_into(agent, saved)
        print(f"resuming session {sid} ({len(saved['messages'])} messages); {session.restore(sid)}", file=sys.stderr)
    print(f"[{mode} · session {sid} · /exit to quit]", file=sys.stderr)
    pending_images: list[str] = []
    commands = WordCompleter(["/exit", "/notes", "/paste", "/image", "/clip", "/status"], ignore_case=True)
    if sys.stdin.isatty():
        kb = KeyBindings()

        @kb.add("c-v")
        def _paste_image(event):
            img = _clipboard_image_data_url()
            if img:
                pending_images.append(img)
                event.app.current_buffer.insert_text("[image]")

        style = Style.from_dict({
            "bottom-toolbar": "noreverse",
            "tb.star": "fg:#ff9ed2 bold",
            "tb.mode": "fg:#c9b8ff bold",
            "tb.meta": "fg:#8f86a6",
        })

        def toolbar():
            return FormattedText([
                ("class:tb.star", " ✦ "),
                ("class:tb.mode", mode),
                ("class:tb.meta", f" · ~{agent._estimate_tokens() / 1000:.1f}k/{agent.ctx_tokens // 1024}k tok"
                                  f" · img {len(pending_images)}"),
            ])

        prompt_session = PromptSession(history=FileHistory(str(_state() / "chat-history")),
                                       completer=commands, complete_while_typing=True,
                                       key_bindings=kb, bottom_toolbar=toolbar, style=style)
        prompt = lambda: prompt_session.prompt("✦ > ")
    else:
        prompt = lambda: input("✦ > ")

    while True:
        try:
            line = prompt().strip()
        except (EOFError, KeyboardInterrupt):
            line = "/exit"
        if pending_images:
            line = line.replace("[image]", "").strip()
        if not line:
            continue
        if line == "/exit":
            break
        if line == "/notes":
            print(agent.notes or "(no notes)")
            continue
        if line == "/image":
            print("usage: /image FILE", file=sys.stderr)
            continue
        if line.startswith("/image "):
            try:
                pending_images.append(_image_data_url(line[len("/image "):].strip()))
                print(f"image added ({len(pending_images)}); type your question", file=sys.stderr)
            except (OSError, ValueError) as e:
                print(f"could not read image: {e}", file=sys.stderr)
            continue
        if line == "/clip":
            if (img := _clipboard_image_data_url()):
                pending_images.append(img)
                print(f"clipboard image added ({len(pending_images)}); type your question", file=sys.stderr)
            continue
        if line == "/status":
            print(f"mode={mode} · session={sid} · ~{agent._estimate_tokens()}/{agent.ctx_tokens} tok"
                  f" · pending images={len(pending_images)}")
            continue
        paste = None
        if line == "/paste":
            buf = []
            while (l := input()) != "EOF":
                buf.append(l)
            paste, line = "\n".join(buf), input("question> ").strip()
        if session.forget_epoch() != epoch:
            # Başka bir terminalde `mem forget` çalıştı: bu konuşmanın geçmişinde unutulan bilgi olabilir.
            agent, epoch, sid = new_agent(), session.forget_epoch(), session.new_id()
            print(f"(memory forget ran: conversation history discarded, new session {sid})", file=sys.stderr)
        autonomy.touch_user_active()
        images, pending_images = pending_images, []
        try:
            turn = agent.ask(line, paste=paste, images=images or None,
                             on_event=lambda k, n, p: print(f"  · {n}", file=sys.stderr) if k == "tool" else None)
        except ContextBudgetError as e:
            print(f"error: {e}", file=sys.stderr)
            continue
        print(turn.answer + "\n")
        if images:
            print("  · note: text/details read from images are unverified; verify critical ones as text.", file=sys.stderr)
        tid = save_trajectory(agent, turn, line, session=sid)
        if memory is not None:
            used_web = any(t["tool"] in ("web_search", "web_fetch") for t in turn.tool_log)
            print("  · " + memory.record_turn(agent.llm, mode, line, turn.answer, used_web, tid,
                                              keywords=agent.last_keywords, note_prompt=agent.note_prompt(),
                                              sensitive_topics=turn.sensitive_topics,
                                              guard=agent.memory_guard), file=sys.stderr)
    if session.forget_epoch() != epoch:
        print("memory forget ran while this conversation was active: session not saved", file=sys.stderr)
        return 0
    session.save(sid, agent)
    print(f"session saved: {sid} (resume: mirai chat --resume {sid}); {session.snapshot(sid)}", file=sys.stderr)
    return 0


def cmd_web(a) -> int:
    from . import web_api
    cfg = config.features()["web_api"]
    if not cfg.get("enabled"):
        print("web API is off: set config/features.local.toml [web_api] enabled = true", file=sys.stderr)
        return 2
    if cfg["host"] not in ("127.0.0.1", "localhost"):
        print(f"WARNING: listening on {cfg['host']}. This should be the WireGuard interface IP (no TLS; WireGuard provides encryption).",
              file=sys.stderr)
    srv = web_api.serve()
    print(f"http://{cfg['host']}:{cfg['port']}/  token: {web_api.token()}", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_features(a) -> int:
    from .core import sandbox
    f = config.features()
    notes = {"learning": f"location={f['learning']['location']} base_model={f['learning']['train']['base_model'] or '-'}",
             "kv_snapshot": "mirai chat sessions", "t2": f"isolated net (pasta)={'present' if sandbox.isolated_net_available() else 'NO -> T2 unavailable'} "
                   f"modes={f['t2']['modes']}",
             "t3": f"snapshot_command={'present' if f['t3']['snapshot_command'] else 'NO'}"
                   + ("" if f['t3']['snapshot_command'] else
                      (" (allow_no_snapshot: runs without snapshot)" if f['t3'].get('allow_no_snapshot')
                       else " -> T3 unavailable")),
             "web_api": f"{f['web_api']['host']}:{f['web_api']['port']}"}
    for k, v in notes.items():
        print(f"{k:<12} {'ON ' if f[k].get('enabled') else 'off'}  {v}")
    print("(config/features.toml" + (f" + {config.FEATURES_LOCAL.name}" if config.FEATURES_LOCAL.exists() else "") + ")")
    return 0


def cmd_fb(a) -> int:
    """Seviye 2: açık geri bildirim. `--fix` ile (kötü cevap, düzeltilmiş cevap) çifti -> DPO verisi."""
    from .learning import data
    rec = data.record_feedback(a.id, a.verdict, " ".join(a.note), a.fix or "")
    print("saved" + (" (correction pair)" if rec.get("pair") else ""))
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
            print("model server is off: raw -> summary step will wait; other steps still run", file=sys.stderr)
        print(json.dumps(mem.consolidate(llm), ensure_ascii=False))
        return 0
    if a.action == "import":
        if len(a.ids) != 1:
            print("which file? e.g. mirai mem import /data/llm/state/import/yuzuru.md", file=sys.stderr)
            return 2
        print(json.dumps(mem.import_notes(Path(a.ids[0])), ensure_ascii=False))
        return 0
    if a.action == "list":
        for e in mem.list(scope=a.scope, limit=500):
            print(f"#{e.id:<4} {e.layer} {e.created[:16]} {e.scope:<8} imp={e.importance}"
                  f"{' untrusted' if e.untrusted else ''}  {e.text.splitlines()[0][:110]}")
        return 0
    ids = [int(x) for x in a.ids]
    if not ids:
        print("which entries? e.g. mirai mem forget 12 15", file=sys.stderr)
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
        print("autonomy loop " + ("on (the scheduler should call `mirai life tick`; see docs/ARCHITECTURE-HISTORY.md)" if st["enabled"] else "off"))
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
        print("mute cleared")
    else:
        m = re.fullmatch(r"(\d+)\s*([mhd])", a.duration)
        if not m:
            print("e.g. mirai sus 3h | 45m | 1d | off", file=sys.stderr)
            return 2
        unit = {"m": "minutes", "h": "hours", "d": "days"}[m.group(2)]
        until = datetime.now() + timedelta(**{unit: int(m.group(1))})
        st["muted_until"] = until.isoformat(timespec="seconds")
        print(f"quiet until {until:%Y-%m-%d %H:%M}")
    autonomy.save_state(st)
    return 0


def cmd_journal(a) -> int:
    from . import autonomy
    d = autonomy._dir() / "journal"
    for p in sorted(d.glob("*.md"))[-a.days:]:
        print(f"## {p.stem}\n{p.read_text()}")
    inbox = autonomy._dir() / "inbox.jsonl"
    if a.inbox and inbox.exists():
        print("## inbox")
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
            print(f"{p.stem:<28} {s.description if s else '(invalid: missing name/description line)'}")
        return 0
    if not a.name:
        print("which draft? mirai skill approve NAME", file=sys.stderr)
        return 2
    src = skills.drafts_dir() / f"{a.name}.md"
    if not src.exists():
        print(f"draft not found: {src}", file=sys.stderr)
        return 2
    print(src.read_text())
    if input("\nApprove this skill? The model will read it as instructions on every relevant task. [y/N] ").strip().lower() not in ("y", "yes", "e"):
        print("not approved")
        return 1
    print(f"approved: {skills.approve(a.name)}")
    return 0


def cmd_learn(a) -> int:
    from .learning import adapters, star, train
    on = config.feature_on("learning")
    if a.action == "status":
        print(f"learning pipeline: {'ON' if on else 'off'} (config/features.toml [learning])")
        print(f"active adapter: {adapters.active() or '-'}")
        for name, m in adapters.listing():
            print(f"  {name:<28} {m.get('status', '?'):<14} examples={m.get('examples', '?')} gate={m.get('gate', {}).get('adapter', '-')}")
        return 0
    if a.action == "train" and a.dry_run:
        print(json.dumps(train.run(a.name, dry_run=True), ensure_ascii=False, indent=1))
        return 0
    if not on:
        print("learning pipeline is off: set config/features.toml [learning] enabled = true (only `status` and "
              "`train --dry-run` work while off)", file=sys.stderr)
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
        print("active:", adapters.activate(None if a.name in (None, "none") else a.name), "(restart the server)")
    elif a.action == "rollback":
        print("active:", adapters.rollback(), "(restart the server)")
    return 0


def cmd_sanitize(a) -> int:
    from .core.sanitize import sanitize_dir
    scopes = tuple(a.scope or ["re"])
    rep = sanitize_dir(_state() / "trajectories", _state() / "trajectories-clean", scopes)
    print(f"clean copy: {_state() / 'trajectories-clean'} (scope: {', '.join(scopes)})")
    print(json.dumps(rep, ensure_ascii=False))
    print("note: encoded/fragmented IOCs are not recognized; review before sending out (rented GPU).")
    return 0


def _server_health() -> dict | None:
    try:
        return httpx.get("http://127.0.0.1:8080/health", timeout=2).json()
    except Exception:
        return None


def _vram_line() -> str:
    if not shutil.which("nvidia-smi"):
        return ""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip().splitlines()
    except Exception:
        return ""
    return f" · VRAM: {out[0].replace(', ', ' / ')}" if out else ""


def cmd_llm_server(a) -> int:
    """Start/stop/inspect the local Strata server through the transient user unit."""
    systemctl = ["systemctl", "--user"]
    if a.action == "status":
        state = subprocess.run([*systemctl, "is-active", "llm-server"], capture_output=True, text=True).stdout.strip()
        health = _server_health()
        print(f"llm-server: {state or 'inactive'}")
        if health:
            print(f"context: {health.get('max_context')} · model: {health.get('model')} · images: {health.get('images')}")
        if (vram := _vram_line()):
            print(vram.lstrip(" ·"))
        return 0
    if a.action == "stop":
        r = subprocess.run([*systemctl, "stop", "llm-server"], capture_output=True, text=True)
        if r.returncode:
            print(f"error: {r.stderr.strip() or r.stdout.strip()}", file=sys.stderr)
            return 2
        print("llm-server stopped")
        return 0
    profile = Path(f"/data/llm/strata/state/strata/launch/ud-q4_k_xl-{a.context}.json")
    if not profile.exists():
        print(f"error: Strata profile not found: {profile}", file=sys.stderr)
        return 2
    health = _server_health()
    if health:
        expected = {"64k": 65536, "96k": 98304, "128k": 131072}[a.context]
        current = health.get("max_context")
        if current == expected:
            print(f"llm-server is already running (context {current})")
            return 0
        print(f"llm-server is currently running with context {current}; to use {a.context}, run "
              f"`mirai llm-server stop` first", file=sys.stderr)
        return 2
    subprocess.run([*systemctl, "reset-failed", "llm-server"], capture_output=True)
    r = subprocess.run([
        "systemd-run", "--user", "--unit=llm-server", "--collect",
        f"--setenv=STRATA_PROFILE={profile}", "/data/llm/repo/tools/serve.sh",
    ], capture_output=True, text=True)
    if r.returncode:
        print(f"error: server could not start: {r.stderr.strip() or r.stdout.strip()}", file=sys.stderr)
        return 2
    print(f"Loading Strata ({a.context})", end="", flush=True)
    for _ in range(120):
        if (health := _server_health()):
            print(f" ready (context {health.get('max_context')})")
            return 0
        active = subprocess.run([*systemctl, "is-active", "llm-server"], capture_output=True, text=True).stdout.strip()
        if active not in ("activating", "active"):
            print(" could not start", file=sys.stderr)
            log = subprocess.run([*systemctl, "status", "--no-pager", "-n", "8", "llm-server"],
                                 capture_output=True, text=True).stdout
            print(log, file=sys.stderr)
            return 1
        print(".", end="", flush=True)
        time.sleep(1)
    print(" (still loading)", file=sys.stderr)
    return 1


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
            print(f"{Path(path).name}: ghidra analysis ...", file=sys.stderr, flush=True)
            print(ghidra.run(path, data, "list", timeout=1800)[:1500])
            print(f"  ({time.time() - t0:.0f}s)", file=sys.stderr)
    return 0


DESCRIPTION = """Mirai: a personal local LLM harness. Computable answers are computed, source-backed
answers are looked up, and everything else is labelled as a guess.

Modes: lock-in (default: focused work, RE pack, claim verification) and companion (-c: relaxed
conversation, same persona).
Question prefixes: !q fast (thinking off), !d deep, !v verify, !c companion."""

EPILOG = """examples:
  mirai ask "what does this do?" < snippet.asm     paste from stdin (lock-in, RE pack)
  mirai ask --clip "what does this function do?"   Wayland clipboard as pasted content
  mirai ask --image shot.png "what is this?"       attach an image (repeatable)
  mirai ask --screenshot "what is this?"           select a region and attach a screenshot
  mirai ask -f sample.exe "is it packed?"          attach a file inside the sandbox /work
  mirai ask -c "why do moths fly to light?"        companion mode
  mirai chat --resume last                         resume the previous conversation
  mirai llm-server start --context 96k             start Strata at 96K (use 128k for RE)
  mirai mem list --scope self                      the character's own preferences and reasons
  mirai features                                   which features are on (config/features*.toml)

Each subcommand has its own help: `mirai COMMAND --help`. Code and docs: /data/llm/repo (docs/READING.md)."""


def main() -> None:
    p = argparse.ArgumentParser(prog="mirai", description=DESCRIPTION, epilog=EPILOG,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def cmd(name: str, help: str, fn, **kw):
        s = sub.add_parser(name, help=help, description=help, **kw)
        s.set_defaults(fn=fn)
        return s

    s = cmd("ask", "ask one question (default: lock-in + RE pack; stdin is used as pasted content if not a TTY)", cmd_ask)
    s.add_argument("question", nargs="+", help="question; prefixes !q / !d / !v / !c are accepted")
    s.add_argument("-f", "--file", action="append", metavar="FILE", help="attach file(s) inside sandbox /work; repeatable")
    s.add_argument("--clip", action="store_true", help="take Wayland clipboard as pasted content")
    s.add_argument("--image", action="append", metavar="FILE",
                   help="attach image(s) (PNG/JPEG; repeatable; model must support images)")
    s.add_argument("--screenshot", action="store_true",
                   help="select a region and attach a screenshot (grim + slurp; image input must be on)")
    s.add_argument("--no-verify", action="store_true", help="skip the claim verifier after the answer (faster)")
    s.add_argument("-c", "--companion", action="store_true", help="companion mode (instead of lock-in)")
    s.add_argument("--pack", action="append", help="pack (default: the mode's; lock-in -> re); repeatable")
    s.add_argument("--profile", help=f"compensation profile (config/profiles.toml; default {config.DEFAULT_PROFILE})")
    s.add_argument("--off", action="append", metavar="COMPENSATION", help="turn off a compensation in the profile (repeatable)")
    s.add_argument("--on", action="append", metavar="COMPENSATION", help="turn on a compensation in the profile (repeatable)")
    s.add_argument("--no-memory", action="store_true", help="do not read or write memory for this question")
    s.add_argument("-v", "--verbose", action="store_true", help="show tool calls and results")

    s = cmd("chat", "ongoing conversation (companion); /image, /clip, /status, /paste, /exit", cmd_chat)
    s.add_argument("-l", "--lockin", action="store_true", help="converse in lock-in mode")
    s.add_argument("--resume", metavar="ID|last", help="resume a previous conversation")
    s.add_argument("--pack", action="append", help="pack (repeatable)")
    s.add_argument("--profile", help="compensation profile")
    s.add_argument("--no-memory", action="store_true", help="do not read or write memory")

    s = cmd("mem", "memory: list / forget ID... / import FILE / consolidate", cmd_mem)
    s.add_argument("action", choices=["list", "forget", "consolidate", "import"],
                   help="list: entries; forget: entry + index + source trajectory + snapshots; import: "
                        "notes about Yuzuru ([core] / [recall] / [sensitive: keywords]); consolidate: raw -> summary")
    s.add_argument("ids", nargs="*", help="entry IDs for forget, or a file for import")
    s.add_argument("--scope", help="list: only this scope (lockin, general, personal, sensitive, about, self)")

    s = cmd("fb", "explicit feedback on an answer (Level 2: training data)", cmd_fb)
    s.add_argument("id", help="answer id printed at the end")
    s.add_argument("verdict", choices=["good", "bad"], help="good / bad")
    s.add_argument("note", nargs="*", help="short note")
    s.add_argument("--fix", help="correct answer: stored as a (bad, corrected) pair (DPO)")

    s = cmd("scan", "precompute capa + FLOSS + Ghidra results (minutes on large exes)", cmd_scan)
    s.add_argument("files", nargs="+", metavar="FILE")

    s = cmd("life", "autonomy loop (companion): status / on / off / tick (called by a scheduler)", cmd_life)
    s.add_argument("action", choices=["status", "tick", "on", "off"], nargs="?", default="status")
    s = cmd("sus", "mute the autonomy loop", cmd_sus)
    s.add_argument("duration", help="duration: 3h, 45m, 1d or off")
    s = cmd("journal", "read the dream/research journal", cmd_journal)
    s.add_argument("-d", "--days", type=int, default=1, help="how many days (default 1)")
    s.add_argument("--inbox", action="store_true", help="include messages from the inbox")

    s = cmd("skill", "skill library: list / drafts / approve NAME (model drafts are not loaded without approval)", cmd_skill)
    s.add_argument("action", choices=["list", "drafts", "approve"])
    s.add_argument("name", nargs="?", help="skill name for approve")

    s = cmd("learn", "learning pipeline (feature-gated): status / star / train / convert / gate / activate / rollback", cmd_learn)
    s.add_argument("action", choices=["status", "star", "train", "convert", "gate", "activate", "rollback"])
    s.add_argument("name", nargs="?", help="adapter name (convert / gate / activate)")
    s.add_argument("-n", type=int, help="STaR task count")
    s.add_argument("--dry-run", action="store_true", help="train: validate data and settings without training")
    s = cmd("sanitize", "IOC-free copy of trajectories (before training data)", cmd_sanitize)
    s.add_argument("--scope", action="append", help="default: re (personal scopes are deliberately excluded)")

    cmd("features", "state of feature flags (config/features.toml + features.local.toml)",
        cmd_features)
    cmd("web", "minimal web interface: page + token API (feature-gated; remote access over WireGuard only)", cmd_web)
    s = cmd("llm-server", "Strata server: start / stop / status (default 96k; 128k for RE)", cmd_llm_server)
    s.add_argument("action", choices=["start", "stop", "status"])
    s.add_argument("--context", choices=["64k", "96k", "128k"], default="96k",
                   help="Strata context for start (default 96k; 128k for RE)")
    a = p.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
