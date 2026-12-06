"""Öğrenme verisi (notlar: Seviye 2 "geri bildirimi kaydet", Seviye 3 STaR). Model değişse de taşınan asıl varlık bu.

  feedback.jsonl         `starfruit fb ID bad --fix "doğru cevap"`: (kötü, düzeltilmiş) çifti  -> DPO
  star/*.jsonl           doğrulayıcının geçirdiği kendi denemeleri (learning/star.py)          -> SFT
  trajectories-clean/    sanitize edilmiş trajectory'ler; `fb ID good` işaretlileri             -> SFT

Dışa aktarım biçimleri (TRL ve mlx-lm'in okuduğu sohbet biçimi):
  SFT: {"messages": [...]}                         (araç çağrıları ve araç cevapları dahil: beceri bu)
  DPO: {"prompt": [...], "chosen": [...], "rejected": [...]}

Kurallar (kodda):
  - eğitime girmeden önce sanitize (IOC'ler); `sanitized: true` olmayan kayıt girmez
  - kişisel kapsamlar ancak `location = "local"` VE `allow_personal_data = true` iken
  - sessizlik onay değil (notlar): SFT'ye sadece doğrulanmış (STaR) ya da açıkça "good" işaretli kayıt girer
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import config
from ..core import memory
from ..core.sanitize import sanitize_record

PERSONAL = {"personal", "general", "sensitive"}


def state() -> Path:
    return memory.STATE


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def trajectories(clean: bool = False) -> dict[str, dict]:
    d = state() / ("trajectories-clean" if clean else "trajectories")
    out = {}
    for f in sorted(d.glob("*.jsonl")) if d.exists() else []:
        for r in _jsonl(f):
            out[r["id"]] = r
    return out


def personal_allowed() -> bool:
    lc = config.features()["learning"]
    return lc.get("location") == "local" and bool(lc.get("allow_personal_data"))


def record_feedback(tid: str, verdict: str, note: str = "", fix: str = "") -> dict:
    """Seviye 2: açık geri bildirim. `fix` verilirse (kötü cevap, düzeltilmiş cevap) çifti olarak saklanır."""
    rec = {"id": tid, "verdict": verdict, "note": note, "fix": fix}
    traj = trajectories().get(tid)
    if traj and fix:
        final = next((m["content"] for m in reversed(traj["messages"]) if m["role"] == "assistant" and m.get("content")), "")
        rec["pair"] = {"rejected": final, "chosen": fix}
    p = state() / "feedback.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    from datetime import datetime
    rec["time"] = datetime.now().isoformat(timespec="seconds")
    with open(p, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


_PERSONAL_BLOCKS = re.compile(r"<(about_user|self)\b[^>]*>.*?</\1>\s*", re.S)


def strip_personal(messages: list[dict]) -> list[dict]:
    """System prompt'taki kişisel kısımlar eğitim verisine girmez (kişisel veri izni yoksa): persona (git dışı,
    Yuzuru'nun karakteri) ve Yuzuru hakkındaki / karakterin kendi tercihleri blokları. 2026-12-06: ilk STaR
    koşusunda persona'nın tamamı her örneğin system mesajındaydı; kiralık GPU'ya gidecekti."""
    if personal_allowed():
        return messages
    out = []
    for m in messages:
        if m.get("role") == "system":
            text = m.get("content") or ""
            if config.PERSONA:
                text = text.replace(config.PERSONA, "")
            text = _PERSONAL_BLOCKS.sub("", text).strip()
            m = {**m, "content": text}
        out.append(m)
    return out


def _prompt_of(messages: list[dict]) -> list[dict]:
    """Son kullanıcı mesajına kadar (dahil): DPO prompt'u."""
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
    return messages[: last_user + 1]


def build_sft(out: Path) -> dict:
    """STaR denemeleri + "good" işaretli temiz trajectory'ler -> SFT jsonl."""
    rep = {"star": 0, "good": 0, "skipped_personal": 0, "skipped_unsanitized": 0}
    rows = []
    for f in sorted((state() / "star").glob("*.jsonl")) if (state() / "star").exists() else []:
        for r in _jsonl(f):
            rows.append({"messages": strip_personal(r["messages"])})
            rep["star"] += 1
    good = {r["id"] for r in _jsonl(state() / "feedback.jsonl") if r["verdict"] == "good"}
    clean = trajectories(clean=True)
    for tid in good:
        t = clean.get(tid)
        if t is None:
            rep["skipped_unsanitized"] += 1  # `starfruit sanitize` henüz çalışmadı ya da kişisel kapsam
            continue
        if t.get("scope") in PERSONAL and not personal_allowed():
            rep["skipped_personal"] += 1
            continue
        rows.append({"messages": strip_personal(t["messages"])})
        rep["good"] += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    rep["total"] = len(rows)
    return rep


def build_dpo(out: Path) -> dict:
    """Düzeltme çiftleri -> DPO jsonl. Notlar: DPO tarz ve davranış için, bilgi için değil."""
    rep = {"pairs": 0, "skipped_personal": 0, "skipped_missing": 0}
    trajs = trajectories()
    rows = []
    for r in _jsonl(state() / "feedback.jsonl"):
        if not r.get("pair"):
            continue
        t = trajs.get(r["id"])
        if t is None:
            rep["skipped_missing"] += 1
            continue
        if t.get("scope") in PERSONAL and not personal_allowed():
            rep["skipped_personal"] += 1
            continue
        clean = sanitize_record({"id": t["id"], "messages": _prompt_of(t["messages"]),
                                 "chosen": r["pair"]["chosen"], "rejected": r["pair"]["rejected"]})
        rows.append({"prompt": strip_personal(clean["messages"]),
                     "chosen": [{"role": "assistant", "content": clean["chosen"]}],
                     "rejected": [{"role": "assistant", "content": clean["rejected"]}]})
        rep["pairs"] += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return rep
