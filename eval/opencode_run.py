"""Aynı model, başka harness: OpenCode ile aynı soruları sorup AYNI notlayıcıyla puanlar.

Notlar (yan amaç): "Harness mı model mi? Aynı model, farklı harness (ör. OpenCode) ile ne kadar fark ediyor?"

  python -I eval/opencode_run.py --set hard --tag oc-hard
  python -I eval/opencode_run.py --set dev --cat asm,decode --limit 10

Adil karşılaştırma için:
  - aynı llama-server (LLM_URL), aynı soru metni (biçim isteği dahil: run.with_format), aynı grade().
  - yapıştırma OpenCode'a mesajın içinde, bizim `<paste>` blokumuzla aynı biçimde gider. Ekli dosyalar `--file` ile.
  - OpenCode'un kendi araçları (bash, read, edit, webfetch) açık; kendi system prompt'u. Bizim ön analiz, emülatör,
    refpack ve sert kontrollerimiz YOK: ölçülen fark tam olarak harness farkı.

Güvenlik: `--auto` OpenCode'un komutlarını onaysız çalıştırır. Bu yüzden OpenCode bwrap içinde: salt okunur /usr, boş
tmpfs home, soru başına boş bir çalışma dizini, seccomp. Ağ host'la paylaşılır (llama-server 127.0.0.1'de); dosya
sistemi izolasyonu asıl koruma. Telemetri / model kataloğu indirmesi / otomatik güncelleme kapalı.

Çıktı: /data/llm/runs/eval-<zaman>-<tag>.jsonl + .md (run.py ile aynı biçim; summarize aynı).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "orchestrator"))
sys.path.insert(0, str(HERE))

import run  # noqa: E402
from asistan import envvars  # noqa: E402  (aynı setler, aynı with_format / grade / summarize)
from asistan.core import seccomp  # noqa: E402

LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8080").rstrip("/")
ALIAS = os.environ.get("LLM_ALIAS", "qwen4-35b")


def config_json() -> str:
    """Yerel llama-server'ı OpenAI uyumlu sağlayıcı olarak tanımlar. Sampling bizim lock-in moduyla aynı."""
    return json.dumps({
        "$schema": "https://opencode.ai/config.json",
        "autoupdate": False,
        "share": "disabled",
        "providers": {"local": {
            "name": "llama-server",
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": f"{LLM_URL}/v1"},
            "body": {"temperature": 0.6, "top_p": 0.95, "top_k": 20},
            "models": {ALIAS: {"name": ALIAS}},
        }},
        "model": f"local/{ALIAS}",
    })


def bwrap(work: Path, home: Path, argv: list[str], seccomp_fd: int | None) -> list[str]:
    return [
        "bwrap", "--unshare-all", "--share-net", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin",
        *[a for p in ("/etc/resolv.conf", "/etc/hosts", "/etc/ssl", "/etc/ca-certificates", "/etc/ld.so.cache",
                      "/etc/nsswitch.conf", "/etc/passwd")
          if Path(p).exists() for a in ("--ro-bind", p, p)],
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--bind", str(home), "/home/oc", "--bind", str(work), "/work", "--chdir", "/work",
        "--clearenv", "--setenv", "HOME", "/home/oc", "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "OPENCODE_CONFIG_CONTENT", config_json(),
        *[a for k in ("OPENCODE_DISABLE_AUTOUPDATE", "OPENCODE_DISABLE_MODELS_FETCH", "OPENCODE_DISABLE_FREE_MODELS",
                      "OPENCODE_DISABLE_CLAUDE_CODE", "OPENCODE_DISABLE_PROJECT_CONFIG")
          for a in ("--setenv", k, "1")],
        *(["--seccomp", str(seccomp_fd)] if seccomp_fd is not None else []),
        *argv,
    ]


def text_from_events(stdout: str) -> str:
    """`--format json` olay satırlarından modelin son cevap metni. Biçim sürüme göre değişebilir: olaylardaki
    `type: text` parçaları birleştirilir; hiç bulunamazsa ham çıktı döner (notlayıcı yine çalışır, rapora bakılır)."""
    parts: list[str] = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("type") == "text" and isinstance(o.get("text"), str):
                parts.append(o["text"])
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for line in stdout.splitlines():
        try:
            walk(json.loads(line))
        except json.JSONDecodeError:
            continue
    return "\n".join(dict.fromkeys(p for p in parts if p.strip())) or stdout.strip()


def ask(q: dict, timeout: int) -> tuple[str, float, str]:
    work, home = Path(tempfile.mkdtemp(prefix="oc-work-")), Path(tempfile.mkdtemp(prefix="oc-home-"))
    try:
        files = run.load_files(q)
        for name, data in files.items():
            (work / name).write_bytes(data)
        paste = q.get("paste") or ""
        msg = (f"<paste>\n{paste}\n</paste>\n\n" if paste else "") + run.with_format(q)
        argv = ["/usr/bin/opencode", "run", "--format", "json", "--auto", "--archived", "-m", f"local/{ALIAS}",
                *[a for n in files for a in ("--file", f"/work/{n}")], msg]
        sfile = seccomp.bpf_file() if envvars.get("SECCOMP") != "0" else None
        sfd = os.open(sfile, os.O_RDONLY) if sfile else None
        t0 = time.time()
        try:
            p = subprocess.run(bwrap(work, home, argv, sfd), capture_output=True, text=True, timeout=timeout,
                               pass_fds=(sfd,) if sfd is not None else ())
            out, err = text_from_events(p.stdout), (p.stderr[-1500:] if p.returncode else "")
        except subprocess.TimeoutExpired:
            out, err = "", f"timeout {timeout}s"
        finally:
            if sfd is not None:
                os.close(sfd)
        return out, time.time() - t0, err
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(home, ignore_errors=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--set", default="hard", choices=list(run.SETS))
    p.add_argument("--cat")
    p.add_argument("--limit", type=int)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--tag", default="opencode")
    a = p.parse_args()
    if not shutil.which("opencode"):
        raise SystemExit("opencode yok")
    qs = [json.loads(l) for l in open(run.SETS[a.set]) if l.strip()]
    qs = [q for q in qs if q.get("approved", True) and not q.get("prefill") and not q.get("followup")
          and q.get("mode", "lockin") == "lockin"]  # çok turlu sorular (syco/concede) bu koşucuda yok
    if a.cat:
        qs = [q for q in qs if q["cat"] in a.cat.split(",")]
    qs = qs[: a.limit] if a.limit else qs
    out_path = run.RUNS / f"eval-{datetime.now():%Y%m%d-%H%M}-{a.tag}.jsonl"
    results = []
    jobs = [(r, q) for r in range(a.repeat) for q in qs]
    for i, (rep_no, q) in enumerate(jobs, 1):
        answer, secs, err = ask(q, a.timeout)
        g = run.grade(q, answer)
        rec = {"id": q["id"], "cat": q["cat"], "rep": rep_no, "persona": "opencode", **g, "answer": answer,
               "first_answer": None, "expect": q.get("expect") or q.get("expect_all") or q.get("reference_answer"),
               "source": q.get("source"), "seconds": round(secs, 1), "steps": 0, "tools": ["?"], "error": err or None,
               "repaired": False, "notes": ["harness=opencode"], "canon": bool(run.FINAL_LINE.search(answer or ""))}
        results.append(rec)
        with open(out_path, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[{i}/{len(jobs)}] {'✓' if rec['strict'] else ('~' if rec['loose'] else '✗')} {q['id']:<16} "
              f"{rec['seconds']:>5}s" + (f" ERR {err[:200]}" if err else ""), flush=True)
    a.set_name, a.mode, a.quick, a.budget, a.verify, a.persona_id = run.SETS[a.set].name, "opencode", False, 0, False, "-"
    a.comp = type("C", (), {"profile": "opencode (harness yok)"})()
    run.summarize(results, out_path.with_suffix(".md"), a)


if __name__ == "__main__":
    main()
