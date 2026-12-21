"""Süren konuşma (`mirai chat`) ve KV snapshot (notlar: Stateful kararı; varsayılan KAPALI: features.toml [kv_snapshot]).

Oturum metni her zaman kaydedilir (state/sessions/<id>.json): devam etmek için tek gereken bu. KV snapshot sadece
HIZ içindir (notlar: "stateful = cache yönetimi, süreklilik bellekten gelir"): uzun geçmişi devamında yeniden
işlememek. Kurallar (notlar: edge case'ler):
  - snapshot modele bağlı: sunucudaki model (yol + boyut) değiştiyse atılır, oturum metinden yeniden kurulur
  - `mirai mem forget` bütün snapshot'ları ve oturum dosyalarını siler (unutulan bilgi KV'den geri gelmesin)
  - bozuk / eksik snapshot: atılır, metinden devam (işler tekrar çalıştırılabilir)
Sunucu tek slot (-np 1): slot 0. Dosyalar llama-server'ın --slot-save-path'inde (state/slots).
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from .. import config
from . import memory

from .llm import BASE_URL as SERVER  # LLM_URL; sabit adres değil


def sessions_dir() -> Path:
    d = memory.STATE / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def slots_dir() -> Path:
    return memory.STATE / "slots"


def new_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}"


def save(sid: str, agent) -> Path:
    p = sessions_dir() / f"{sid}.json"
    p.write_text(json.dumps({"id": sid, "mode": agent.mode.name, "packs": [x.name for x in agent.packs],
                             "messages": agent.messages[1:], "notes": agent.notes, "last_paste": agent.last_paste,
                             "sensitive_topics": agent.sensitive_topics,
                             "saved": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False))
    return p


def load(sid: str) -> dict:
    if sid == "last":
        files = sorted((p for p in sessions_dir().glob("*.json") if not p.name.endswith(".kv.json")),
                       key=lambda p: p.stat().st_mtime)
        if not files:
            raise FileNotFoundError("kayıtlı oturum yok")
        sid = files[-1].stem
    return json.loads((sessions_dir() / f"{sid}.json").read_text())


def restore_into(agent, saved: dict) -> None:
    """System prompt GÜNCEL olanı kalır (persona değişmiş olabilir); konuşma kaydedilenden."""
    agent.messages = [agent.messages[0], *saved["messages"]]
    agent.notes = saved.get("notes", "")
    agent.last_paste = saved.get("last_paste", "")
    # Geri yüklenen mesajlarda hassas blok olabilir: devamdaki ham kayıtlar da hassas yazılsın.
    agent.sensitive_topics = list(saved.get("sensitive_topics", []))


# ---------------------------------------------------------------- KV snapshot

def _model_identity(http) -> str:
    props = http.get(f"{SERVER}/props", timeout=5).json()
    path = props.get("model_path") or props.get("default_generation_settings", {}).get("model", "")
    size = Path(path).stat().st_size if path and Path(path).exists() else 0
    return f"{path}:{size}"


def _safe(sid: str) -> str:
    return re.sub(r"[^\w.-]", "_", sid)


def snapshot(sid: str, http=None) -> str:
    if not config.feature_on("kv_snapshot"):
        return "kv snapshot kapalı"
    http = http or httpx.Client()
    try:
        r = http.post(f"{SERVER}/slots/0?action=save", json={"filename": f"{_safe(sid)}.bin"}, timeout=120)
        r.raise_for_status()
        (sessions_dir() / f"{sid}.kv.json").write_text(json.dumps({"model": _model_identity(http),
                                                                     "time": datetime.now().isoformat()}))
        return f"kv kaydedildi ({r.json().get('n_saved', '?')} token)"
    except Exception as e:
        return f"kv kaydedilemedi ({e.__class__.__name__}); oturum metni kayıtlı"


def restore(sid: str, http=None) -> str:
    if not config.feature_on("kv_snapshot"):
        return "kv snapshot kapalı"
    meta_p = sessions_dir() / f"{sid}.kv.json"
    if not meta_p.exists():
        return "kv yok; metinden kuruluyor"
    http = http or httpx.Client()
    try:
        if json.loads(meta_p.read_text())["model"] != _model_identity(http):
            drop_snapshot(sid)
            return "model değişmiş: kv atıldı, metinden kuruluyor"
        r = http.post(f"{SERVER}/slots/0?action=restore", json={"filename": f"{_safe(sid)}.bin"}, timeout=120)
        r.raise_for_status()
        return f"kv geri yüklendi ({r.json().get('n_restored', '?')} token)"
    except Exception as e:
        drop_snapshot(sid)
        return f"kv geri yüklenemedi ({e.__class__.__name__}): atıldı, metinden kuruluyor"


def drop_snapshot(sid: str) -> None:
    (sessions_dir() / f"{sid}.kv.json").unlink(missing_ok=True)
    (slots_dir() / f"{_safe(sid)}.bin").unlink(missing_ok=True)


def forget_all(http=None) -> int:
    """Unut komutu: bütün KV snapshot'ları ve oturum dosyaları. Kalıcı olan bellek ve trajectory'ler (orada silinir).
    Ayrıca (2026-12-07): sunucunun canlı slot'u boşaltılır ve bir işaret dosyası yazılır. O an açık olan bir
    `mirai chat` ya da `mirai web` süreci unutulan bilgiyi hâlâ bellekteki mesajlarda tutuyordu ve bir sonraki
    kayıtta diske geri yazıyordu; bu süreçler işareti görünce oturumlarını atar (`forget_epoch`)."""
    n = 0
    for p in [*sessions_dir().glob("*.json"), *(slots_dir().glob("*.bin") if slots_dir().exists() else [])]:
        p.unlink(missing_ok=True)
        n += 1
    mark = memory.STATE / "forget-epoch"
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(datetime.now().isoformat())
    try:  # sunucu kapalıysa sorun değil: slot zaten yok
        (http or httpx.Client()).post(f"{SERVER}/slots/0?action=erase", timeout=5)
    except Exception:
        pass
    return n


def forget_epoch() -> str:
    """Son `mem forget` zamanı ('' = hiç). Süren oturumlar başta okur, her turda karşılaştırır."""
    p = memory.STATE / "forget-epoch"
    return p.read_text().strip() if p.exists() else ""
