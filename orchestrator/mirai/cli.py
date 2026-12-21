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
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings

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
        raise ValueError(f"boş resim: {path}")
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise ValueError(f"resim değil: {path} ({mime})")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _clipboard_image_data_url() -> str | None:
    """Image currently on the Wayland clipboard (PNG/JPEG/WebP); None if there is none."""
    if not shutil.which("wl-paste"):
        print("pano için wl-paste (wl-clipboard) kurulu değil", file=sys.stderr)
        return None
    try:
        types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=10).stdout.split()
    except subprocess.TimeoutExpired:
        print("pano okunamadı (zaman aşımı)", file=sys.stderr)
        return None
    mime = next((t for t in types if t.startswith("image/")), None)
    if not mime:
        print("panoda görsel yok (metin veya boş)", file=sys.stderr)
        return None
    try:
        data = subprocess.run(["wl-paste", "--type", mime], capture_output=True, timeout=20).stdout
    except subprocess.TimeoutExpired:
        print("pano görseli okunamadı (zaman aşımı)", file=sys.stderr)
        return None
    if not data:
        print("pano görseli boş", file=sys.stderr)
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _screenshot() -> bytes | None:
    """Wayland screenshot via grim; slurp lets the user pick a region if available."""
    if not shutil.which("grim"):
        print("ekran görüntüsü için grim kurulu değil", file=sys.stderr)
        return None
    cmd = ["grim"]
    if shutil.which("slurp"):
        try:
            sel = subprocess.run(["slurp"], capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            print("bölge seçimi zaman aşımına uğradı", file=sys.stderr)
            return None
        if sel.returncode != 0 or not sel.stdout.strip():
            return None  # kullanıcı iptal etti
        cmd += ["-g", sel.stdout.strip()]
    try:
        shot = subprocess.run([*cmd, "-"], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        print("ekran görüntüsü zaman aşımına uğradı", file=sys.stderr)
        return None
    if shot.returncode != 0 or not shot.stdout:
        print(f"ekran görüntüsü alınamadı: {shot.stderr.decode(errors='replace').strip()}", file=sys.stderr)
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
        print(f"resim okunamadı: {e}", file=sys.stderr)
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
            print("hata: model sunucusu görsel girişini desteklemiyor (vision/mmproj kapalı olabilir)", file=sys.stderr)
            return 2
    t0 = time.time()
    try:
        turn = agent.ask(question, paste=paste, files=files, on_event=ev, images=images or None)
    except ContextBudgetError as e:
        print(f"hata: {e}", file=sys.stderr)
        return 2
    print(turn.answer)
    if images:
        print("  · not: görselden okunan metin/ayrıntılar doğrulanmadı; kritikse metin olarak doğrula.", file=sys.stderr)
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
                                          keywords=agent.last_keywords, note_prompt=agent.note_prompt(),
                                          sensitive_topics=turn.sensitive_topics,
                                          guard=agent.memory_guard), file=sys.stderr)
    tps = [t.get("predicted_per_second") for t in turn.timings if t.get("predicted_per_second")]
    print(f"\n[id {tid} · {turn.steps} adım · {time.time() - t0:.0f}s"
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
        print(f"oturum {sid} devam ediyor ({len(saved['messages'])} mesaj); {session.restore(sid)}", file=sys.stderr)
    print(f"[{mode} · oturum {sid} · /exit ile çık]", file=sys.stderr)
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

        def toolbar():
            return (f" {mode} · {sid} · ~{agent._estimate_tokens()}/{agent.ctx_tokens} token"
                    f" · img {len(pending_images)} ")

        prompt_session = PromptSession(history=FileHistory(str(_state() / "chat-history")),
                                       completer=commands, complete_while_typing=True,
                                       key_bindings=kb, bottom_toolbar=toolbar)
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
            print(agent.notes or "(not yok)")
            continue
        if line == "/image":
            print("kullanım: /image DOSYA", file=sys.stderr)
            continue
        if line.startswith("/image "):
            try:
                pending_images.append(_image_data_url(line[len("/image "):].strip()))
                print(f"görsel eklendi ({len(pending_images)}); soruyu yaz", file=sys.stderr)
            except (OSError, ValueError) as e:
                print(f"resim okunamadı: {e}", file=sys.stderr)
            continue
        if line == "/clip":
            if (img := _clipboard_image_data_url()):
                pending_images.append(img)
                print(f"panodaki görsel eklendi ({len(pending_images)}); soruyu yaz", file=sys.stderr)
            continue
        if line == "/status":
            print(f"mod={mode} · oturum={sid} · ~{agent._estimate_tokens()}/{agent.ctx_tokens} token"
                  f" · bekleyen görsel={len(pending_images)}")
            continue
        paste = None
        if line == "/paste":
            buf = []
            while (l := input()) != "EOF":
                buf.append(l)
            paste, line = "\n".join(buf), input("soru> ").strip()
        if session.forget_epoch() != epoch:
            # Başka bir terminalde `mem forget` çalıştı: bu konuşmanın geçmişinde unutulan bilgi olabilir.
            agent, epoch, sid = new_agent(), session.forget_epoch(), session.new_id()
            print(f"(unut komutu çalıştı: konuşma geçmişi atıldı, yeni oturum {sid})", file=sys.stderr)
        autonomy.touch_user_active()
        images, pending_images = pending_images, []
        try:
            turn = agent.ask(line, paste=paste, images=images or None,
                             on_event=lambda k, n, p: print(f"  · {n}", file=sys.stderr) if k == "tool" else None)
        except ContextBudgetError as e:
            print(f"hata: {e}", file=sys.stderr)
            continue
        print(turn.answer + "\n")
        if images:
            print("  · not: görselden okunan metin/ayrıntılar doğrulanmadı; kritikse metin olarak doğrula.", file=sys.stderr)
        tid = save_trajectory(agent, turn, line, session=sid)
        if memory is not None:
            used_web = any(t["tool"] in ("web_search", "web_fetch") for t in turn.tool_log)
            print("  · " + memory.record_turn(agent.llm, mode, line, turn.answer, used_web, tid,
                                              keywords=agent.last_keywords, note_prompt=agent.note_prompt(),
                                              sensitive_topics=turn.sensitive_topics,
                                              guard=agent.memory_guard), file=sys.stderr)
    if session.forget_epoch() != epoch:
        print("unut komutu bu konuşma sürerken çalıştı: oturum kaydedilmedi", file=sys.stderr)
        return 0
    session.save(sid, agent)
    print(f"oturum kaydedildi: {sid} (devam: mirai chat --resume {sid}); {session.snapshot(sid)}", file=sys.stderr)
    return 0


def cmd_web(a) -> int:
    from . import web_api
    cfg = config.features()["web_api"]
    if not cfg.get("enabled"):
        print("web API kapalı: config/features.local.toml [web_api] enabled = true", file=sys.stderr)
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
    from .core import sandbox
    f = config.features()
    notes = {"learning": f"yer={f['learning']['location']} base_model={f['learning']['train']['base_model'] or '-'}",
             "kv_snapshot": "mirai chat oturumları", "t2": f"izole ağ (pasta)={'var' if sandbox.isolated_net_available() else 'YOK -> T2 sunulmaz'} "
                   f"modlar={f['t2']['modes']}",
             "t3": f"snapshot_command={'var' if f['t3']['snapshot_command'] else 'YOK'}"
                   + ("" if f['t3']['snapshot_command'] else
                      (" (allow_no_snapshot: snapshot'sız çalışır)" if f['t3'].get('allow_no_snapshot')
                       else " -> T3 sunulmaz")),
             "web_api": f"{f['web_api']['host']}:{f['web_api']['port']}"}
    for k, v in notes.items():
        print(f"{k:<12} {'AÇIK ' if f[k].get('enabled') else 'kapalı'}  {v}")
    print("(config/features.toml" + (f" + {config.FEATURES_LOCAL.name}" if config.FEATURES_LOCAL.exists() else "") + ")")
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
    if a.action == "import":
        if len(a.ids) != 1:
            print("hangi dosya? ör. mirai mem import /data/llm/state/import/yuzuru.md", file=sys.stderr)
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
        print("hangi kayıtlar? ör. mirai mem forget 12 15", file=sys.stderr)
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
        print("otonom döngü " + ("açık (zamanlayıcı `mirai life tick` çağırmalı; bkz. docs/ARCHITECTURE-HISTORY.md)" if st["enabled"] else "kapalı"))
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
            print("ör. mirai sus 3h | 45m | 1d | off", file=sys.stderr)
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
        print("hangi taslak? mirai skill approve AD", file=sys.stderr)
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
    rep = sanitize_dir(_state() / "trajectories", _state() / "trajectories-clean", scopes)
    print(f"temiz kopya: {_state() / 'trajectories-clean'} (kapsam: {', '.join(scopes)})")
    print(json.dumps(rep, ensure_ascii=False))
    print("not: kodlanmış/parçalanmış IOC'ler tanınmaz; dışarı (kiralık GPU) göndermeden önce gözden geçir.")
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
            print(f"hata: {r.stderr.strip() or r.stdout.strip()}", file=sys.stderr)
            return 2
        print("llm-server durduruldu")
        return 0
    profile = Path(f"/data/llm/strata/state/strata/launch/ud-q4_k_xl-{a.context}.json")
    if not profile.exists():
        print(f"hata: Strata profili yok: {profile}", file=sys.stderr)
        return 2
    health = _server_health()
    if health:
        expected = {"64k": 65536, "96k": 98304, "128k": 131072}[a.context]
        current = health.get("max_context")
        if current == expected:
            print(f"llm-server zaten çalışıyor (context {current})")
            return 0
        print(f"llm-server şu an context {current} ile çalışıyor; {a.context} için önce "
              f"`mirai llm-server stop` çalıştır", file=sys.stderr)
        return 2
    subprocess.run([*systemctl, "reset-failed", "llm-server"], capture_output=True)
    r = subprocess.run([
        "systemd-run", "--user", "--unit=llm-server", "--collect",
        f"--setenv=STRATA_PROFILE={profile}", "/data/llm/repo/tools/serve.sh",
    ], capture_output=True, text=True)
    if r.returncode:
        print(f"hata: sunucu başlatılamadı: {r.stderr.strip() or r.stdout.strip()}", file=sys.stderr)
        return 2
    print(f"Strata yükleniyor ({a.context})", end="", flush=True)
    for _ in range(120):
        if (health := _server_health()):
            print(f" hazır (context {health.get('max_context')})")
            return 0
        active = subprocess.run([*systemctl, "is-active", "llm-server"], capture_output=True, text=True).stdout.strip()
        if active not in ("activating", "active"):
            print(" başlatılamadı", file=sys.stderr)
            log = subprocess.run([*systemctl, "status", "--no-pager", "-n", "8", "llm-server"],
                                 capture_output=True, text=True).stdout
            print(log, file=sys.stderr)
            return 1
        print(".", end="", flush=True)
        time.sleep(1)
    print(" (hâlâ yükleniyor)", file=sys.stderr)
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
            print(f"{Path(path).name}: ghidra analizi ...", file=sys.stderr, flush=True)
            print(ghidra.run(path, data, "list", timeout=1800)[:1500])
            print(f"  ({time.time() - t0:.0f}s)", file=sys.stderr)
    return 0


DESCRIPTION = """Mirai: kişisel lokal LLM harness'ı. Hesaplanabilen hesaplanır, kaynaktan bakılabilen bakılır, gerisi
"tahmin" diye etiketlenir.

Modlar: lock-in (varsayılan: odaklı iş, RE paketi, iddia doğrulama) ve companion (-c: rahat sohbet, aynı persona).
Soru önekleri: !q hızlı (thinking kapalı), !d derin, !v doğrulama, !c companion."""

EPILOG = """örnekler:
  mirai ask "bu ne yapıyor?" < snippet.asm     yapıştırma stdin'den (lock-in, RE paketi)
  mirai ask --clip "bu fonksiyon ne yapıyor?"   Wayland clipboard'u yapıştırma olarak
  mirai ask --image shot.png "bu ne?"            resim ekle (tekrarlanabilir --image)
  mirai ask --screenshot "bu ne?"                bölge seçip ekran görüntüsü ekle (grim + slurp)
  mirai ask -f sample.exe "packed mi?"          dosya sandbox'ta /work içinde
  mirai ask -c "moth'lar neden ışığa gider?"    companion modu
  mirai chat --resume last                      süren konuşmaya devam
  mirai llm-server start --context 96k          Strata'yı 96K ile başlat (RE için 128k)
  mirai mem list --scope self                   karakterin kendi tercihleri ve nedenleri
  mirai features                                hangi özellikler açık (config/features*.toml)

Her alt komutun ayrıntısı: mirai KOMUT --help. Kod ve belgeler: /data/llm/repo (docs/READING.md)."""


def main() -> None:
    p = argparse.ArgumentParser(prog="mirai", description=DESCRIPTION, epilog=EPILOG,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="KOMUT")

    def cmd(name: str, help: str, fn, **kw):
        s = sub.add_parser(name, help=help, description=help, **kw)
        s.set_defaults(fn=fn)
        return s

    s = cmd("ask", "tek soru sor (varsayılan lock-in + RE paketi; stdin doluysa yapıştırılan içerik)", cmd_ask)
    s.add_argument("question", nargs="+", help="soru; başına !q / !d / !v / !c öneki konabilir")
    s.add_argument("-f", "--file", action="append", metavar="DOSYA", help="dosya ekle (sandbox /work); tekrarlanabilir")
    s.add_argument("--clip", action="store_true", help="Wayland clipboard'unu yapıştırılan içerik olarak al")
    s.add_argument("--image", action="append", metavar="DOSYA",
                   help="resim ekle (PNG/JPEG; tekrarlanabilir; model görsel okuyabilmeli)")
    s.add_argument("--screenshot", action="store_true",
                   help="bölge seçip ekran görüntüsü ekle (grim + slurp; görsel giriş açık olmalı)")
    s.add_argument("--no-verify", action="store_true", help="cevaptan sonra iddia doğrulayıcıyı çalıştırma (daha hızlı)")
    s.add_argument("-c", "--companion", action="store_true", help="companion modu (lock-in yerine)")
    s.add_argument("--pack", action="append", help="paket (varsayılan: modunki; lock-in -> re). Tekrarlanabilir")
    s.add_argument("--profile", help=f"telafi profili (config/profiles.toml; varsayılan {config.DEFAULT_PROFILE})")
    s.add_argument("--off", action="append", metavar="TELAFİ", help="profildeki bir telafiyi kapat (tekrarlanabilir)")
    s.add_argument("--on", action="append", metavar="TELAFİ", help="profildeki bir telafiyi aç (tekrarlanabilir)")
    s.add_argument("--no-memory", action="store_true", help="bu soruda bellek okunmaz / yazılmaz")
    s.add_argument("-v", "--verbose", action="store_true", help="araç çağrılarını ve sonuçlarını göster")

    s = cmd("chat", "süren konuşma (companion); /image, /clip, /status, /paste, /exit", cmd_chat)
    s.add_argument("-l", "--lockin", action="store_true", help="lock-in modunda konuş")
    s.add_argument("--resume", metavar="ID|last", help="önceki konuşmaya devam")
    s.add_argument("--pack", action="append", help="paket (tekrarlanabilir)")
    s.add_argument("--profile", help="telafi profili")
    s.add_argument("--no-memory", action="store_true", help="bellek okunmaz / yazılmaz")

    s = cmd("mem", "bellek: list / forget ID... / import DOSYA / consolidate", cmd_mem)
    s.add_argument("action", choices=["list", "forget", "consolidate", "import"],
                   help="list: kayıtlar; forget: kayıt + indeks + kaynak trajectory + snapshot'lar; import: "
                        "Yuzuru hakkında notlar ([core] / [recall] / [sensitive: kelimeler]); consolidate: ham -> özet")
    s.add_argument("ids", nargs="*", help="forget için kayıt numaraları, import için dosya")
    s.add_argument("--scope", help="list: sadece bu kapsam (re, general, personal, sensitive, about, self)")

    s = cmd("fb", "bir cevaba açık geri bildirim (Seviye 2: eğitim verisinin hammaddesi)", cmd_fb)
    s.add_argument("id", help="cevabın sonunda yazan id")
    s.add_argument("verdict", choices=["good", "bad"], help="iyi / kötü")
    s.add_argument("note", nargs="*", help="kısa not")
    s.add_argument("--fix", help="doğru cevap: (kötü, düzeltilmiş) çifti olarak saklanır (DPO)")

    s = cmd("scan", "capa + FLOSS + Ghidra sonuçlarını önceden hesapla (büyük exe'de dakikalar)", cmd_scan)
    s.add_argument("files", nargs="+", metavar="DOSYA")

    s = cmd("life", "otonom döngü (companion): status / on / off / tick (zamanlayıcı çağırır)", cmd_life)
    s.add_argument("action", choices=["status", "tick", "on", "off"], nargs="?", default="status")
    s = cmd("sus", "otonom döngüyü sustur", cmd_sus)
    s.add_argument("duration", help="süre: 3h, 45m, 1d ya da off")
    s = cmd("journal", "hayal kurma / araştırma günlüğünü oku", cmd_journal)
    s.add_argument("-d", "--days", type=int, default=1, help="kaç günlük (varsayılan 1)")
    s.add_argument("--inbox", action="store_true", help="kendiliğinden gelen mesajları da göster")

    s = cmd("skill", "skill kütüphanesi: list / drafts / approve AD (modelin taslakları onaysız yüklenmez)", cmd_skill)
    s.add_argument("action", choices=["list", "drafts", "approve"])
    s.add_argument("name", nargs="?", help="approve için skill adı")

    s = cmd("learn", "öğrenme hattı (anahtarlı): status / star / train / convert / gate / activate / rollback", cmd_learn)
    s.add_argument("action", choices=["status", "star", "train", "convert", "gate", "activate", "rollback"])
    s.add_argument("name", nargs="?", help="adapter adı (convert / gate / activate)")
    s.add_argument("-n", type=int, help="STaR görev sayısı")
    s.add_argument("--dry-run", action="store_true", help="train: veriyi ve ayarları doğrula, eğitme")
    s = cmd("sanitize", "trajectory'lerin IOC'siz kopyası (eğitim verisi öncesi)", cmd_sanitize)
    s.add_argument("--scope", action="append", help="varsayılan: re (kişisel kapsamlar bilinçli olarak dışarıda)")

    cmd("features", "anahtarlı özelliklerin durumu (config/features.toml + features.local.toml)",
        cmd_features)
    cmd("web", "uzaktan arayüz: sayfa + token'lı API (anahtarlı; uzaktan sadece WireGuard üzerinden)", cmd_web)
    s = cmd("llm-server", "Strata sunucusu: start / stop / status (varsayılan 96k; RE için 128k)", cmd_llm_server)
    s.add_argument("action", choices=["start", "stop", "status"])
    s.add_argument("--context", choices=["64k", "96k", "128k"], default="96k",
                   help="start için Strata context'i (varsayılan 96k; RE için 128k)")
    a = p.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
