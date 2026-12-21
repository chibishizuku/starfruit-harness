"""Adapter kaydı, GGUF'a çevirme, kalite kapısı, etkinleştirme / geri alma (notlar: golden set + rollback).

state/adapters/
  <ad>/meta.json        durum: planned -> trained -> gguf -> accepted | rejected
  <ad>/adapter_hf/      eğitim çıktısı (PEFT / mlx)
  <ad>/adapter.gguf     llama.cpp'nin yüklediği biçim (convert_lora_to_gguf.py)
  ACTIVE                etkin adapter'ın .gguf yolu; tools/serve.sh okur (`--lora`)
  history.json          etkinleştirme geçmişi (geri alma için)

Kapı: sunucu adapter'la yeniden başlatılır, kapı seti (features.toml learning.gate.eval_set; varsayılan dev,
held-out değil: her kapı koşusu bir bakış) koşulur, adapter'sız skorla karşılaştırılır.
Düşüş `max_regression`'dan büyükse reddedilir. Base model kilidi (notlar): adapter eski base'e bağlıdır; model
değişince yeniden eğitilir (veri seti taşınır, adapter taşınmaz).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from .. import config
from ..core import memory
from ..core.llm import BASE_URL

LLAMA = config.REPO.parent / "llama.cpp-new"  # convert_lora_to_gguf.py; Qwen4 desteği olan sürüm
SERVE = config.REPO / "tools" / "serve.sh"


def root() -> Path:
    return memory.STATE / "adapters"


def adapter_dir(name: str) -> Path:
    return root() / name


def write_meta(name: str, meta: dict) -> None:
    d = adapter_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))


def meta(name: str) -> dict:
    p = adapter_dir(name) / "meta.json"
    return json.loads(p.read_text()) if p.exists() else {}


def update_meta(name: str, **kw) -> dict:
    m = {**meta(name), **kw}
    write_meta(name, m)
    return m


def listing() -> list[tuple[str, dict]]:
    return [(d.name, meta(d.name)) for d in sorted(root().iterdir()) if d.is_dir()] if root().exists() else []


def active() -> str | None:
    p = root() / "ACTIVE"
    return p.read_text().strip() if p.exists() else None


# ---------------------------------------------------------------- GGUF'a çevirme

def convert(name: str) -> dict:
    m = meta(name)
    hf = adapter_dir(name) / "adapter_hf"
    out = adapter_dir(name) / "adapter.gguf"
    if not hf.exists():
        return {"ok": False, "error": f"{hf} not found (training not finished)"}
    cmd = [sys.executable, str(LLAMA / "convert_lora_to_gguf.py"), "--outfile", str(out), str(hf)]
    base = m.get("base_model", "")
    cmd[2:2] = ["--base", base] if Path(base).exists() else ["--base-model-id", base]
    res = subprocess.run(cmd, capture_output=True, text=True)
    ok = res.returncode == 0 and out.exists()
    update_meta(name, status="gguf" if ok else "convert_failed", gguf=str(out) if ok else None)
    return {"ok": ok, "log_tail": (res.stdout + res.stderr)[-1500:]}


# ---------------------------------------------------------------- sunucu ve kapı

def restart_server(lora: str | None) -> None:
    """llm-server'ı (adapter'la ya da adapter'sız) yeniden başlatır ve hazır olmasını bekler."""
    subprocess.run(["systemctl", "--user", "stop", "llm-server"], check=False)
    env = ["-E", f"LLM_LORA={lora}"] if lora else ["-E", "LLM_LORA=none"]
    subprocess.run(["systemd-run", "--user", "--unit=llm-server", *env, str(SERVE)], check=True)
    import httpx
    for _ in range(120):
        try:
            if httpx.get(f"{BASE_URL}/health", timeout=2).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("model server did not start")


def gate_score(tag: str) -> dict[str, tuple[int, int]]:
    """Kapı setini koşar; kategori -> (strict doğru, toplam)."""
    gate = config.features()["learning"]["gate"]
    res = subprocess.run([sys.executable, "-I", str(config.REPO / "eval" / "run.py"), "--set", gate["eval_set"],
                          "--tag", tag], capture_output=True, text=True, cwd=config.REPO)
    out = next((Path(l.split("ayrıntı: ", 1)[1].strip()) for l in res.stdout.splitlines() if "ayrıntı: " in l), None)
    if out is None:
        raise RuntimeError("evaluation output not found: " + res.stderr[-500:])
    rows = [json.loads(l) for l in out.with_suffix(".jsonl").read_text().splitlines() if l.strip()]
    cats: dict[str, tuple[int, int]] = {}
    for r in rows:
        ok, n = cats.get(r["cat"], (0, 0))
        cats[r["cat"]] = (ok + bool(r["strict"]), n + 1)
    return cats


def _total(cats: dict[str, tuple[int, int]]) -> tuple[int, int]:
    return sum(v[0] for v in cats.values()), sum(v[1] for v in cats.values())


def gate(name: str, *, restart=restart_server, score=gate_score) -> dict:
    """Toplam düşüş `max_regression`'ı, HERHANGİ bir kategorideki düşüş `max_category_regression`'ı geçerse ret.
    Kategori kontrolü OpenJarvis'in BenchmarkGate'inden (küme başına gerileme): toplam aynı kalırken asm düşüp
    trap yükselirse tek sayı bunu gizler."""
    m = meta(name)
    if not m.get("gguf"):
        return {"ok": False, "error": "convert to GGUF first (mirai learn convert NAME)"}
    previous = active()
    restart(None)
    base = score(f"gate-{name}-base")
    restart(m["gguf"])
    ad = score(f"gate-{name}-adapter")
    restart(previous)  # kapı sunucuyu eski hâline bırakır
    g = config.features()["learning"]["gate"]
    allowed, per_cat = g["max_regression"], g.get("max_category_regression", 1)
    (base_ok, base_n), (ad_ok, ad_n) = _total(base), _total(ad)
    dropped = {c: f"{base[c][0]} -> {ad.get(c, (0, 0))[0]}" for c in base
               if base[c][0] - ad.get(c, (0, 0))[0] > per_cat}
    accepted = ad_ok >= base_ok - allowed and not dropped
    update_meta(name, status="accepted" if accepted else "rejected",
                gate={"base": base, "adapter": ad, "max_regression": allowed, "max_category_regression": per_cat,
                      "dropped_categories": dropped, "time": datetime.now().isoformat(timespec="seconds")})
    return {"ok": True, "accepted": accepted, "base": f"{base_ok}/{base_n}", "adapter": f"{ad_ok}/{ad_n}",
            "dropped_categories": dropped}


def activate(name: str | None) -> str:
    """Adapter'ı etkinleştir (None: adapter'sız). Sadece kapıdan geçmiş adapter. Sunucu bir sonraki açılışta yükler."""
    hist_p = root() / "history.json"
    hist = json.loads(hist_p.read_text()) if hist_p.exists() else []
    root().mkdir(parents=True, exist_ok=True)
    if name is None:
        (root() / "ACTIVE").unlink(missing_ok=True)
    else:
        m = meta(name)
        if m.get("status") != "accepted":
            raise ValueError(f"{name} did not pass the gate (status: {m.get('status')})")
        (root() / "ACTIVE").write_text(m["gguf"])
    hist.append({"time": datetime.now().isoformat(timespec="seconds"), "active": name})
    hist_p.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
    return name or "(no adapter)"


def rollback() -> str:
    """Bir önceki etkin duruma dön."""
    hist_p = root() / "history.json"
    hist = json.loads(hist_p.read_text()) if hist_p.exists() else []
    prev = hist[-2]["active"] if len(hist) >= 2 else None
    return activate(prev)
