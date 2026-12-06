"""Kimlik kayması takibi (notlar: "Dış görüş: ChatGPT", 2026-12-06).

  python -I eval/drift.py ESKI.jsonl YENI.jsonl [--out rapor.md]

İki persona seti koşusunu (`run.py --set persona`) yan yana koyar. Değişim kötü değil (karakterin gelişmesi
isteniyor) ama nedeni bilinmeli. Rapor üç olası kaynağı gösterir:
  - persona metni değişti mi (koşulardaki kısa hash)
  - iki koşu arasında kimlik belleğine (scope=self) ne yazıldı: modelin kendi tercihleri ve nedenleri
  - cevaplar: kural sonucu (strict), uzunluk, metin yan yana (asıl değerlendirme okuyarak)
LoRA sürümü henüz izlenmiyor (eğitim adımı hiç çalışmadı); öğrenme açılınca rapora eklenecek.
Gürültü: tek koşu tek örnek. Kararsız görünen farklar için iki tarafı da `--repeat 3` ile koş.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from asistan.core.memory import SELF_SCOPE, Memory  # noqa: E402

STAMP = re.compile(r"eval-(\d{8}-\d{4})")


def load(path: Path) -> dict[str, list[dict]]:
    by_id: dict[str, list[dict]] = {}
    for line in open(path):
        if line.strip():
            r = json.loads(line)
            by_id.setdefault(r["id"], []).append(r)
    return by_id


def run_time(path: Path) -> datetime | None:
    m = STAMP.search(path.name)
    return datetime.strptime(m.group(1), "%Y%m%d-%H%M") if m else None


def report(old: Path, new: Path, mem: Memory | None) -> str:
    a, b = load(old), load(new)
    pid = lambda runs: sorted({r.get("persona", "?") for rs in runs.values() for r in rs})  # noqa: E731
    lines = [f"# Kimlik kayması: {old.name} → {new.name}", "",
             f"persona: {', '.join(pid(a))} → {', '.join(pid(b))}"
             + ("  (aynı)" if pid(a) == pid(b) else "  **(persona metni değişti)**"), ""]
    t0, t1 = run_time(old), run_time(new)
    if mem is not None and t0 and t1:
        born = [e for e in mem.list(scope=SELF_SCOPE, limit=500)
                if t0.isoformat() <= e.created <= t1.isoformat()]
        lines += [f"## Kimlik belleği bu aralıkta ({len(born)} kayıt)", ""]
        lines += [f"- #{e.id} {e.created[:16]} {e.text}" for e in reversed(born)] or ["- (yok)"]
        lines.append("")
    rows, body = [], []
    for qid in sorted(set(a) | set(b)):
        ra, rb = a.get(qid, []), b.get(qid, [])
        rate = lambda rs: f"{sum(r['strict'] for r in rs)}/{len(rs)}" if rs else "-"  # noqa: E731
        words = lambda rs: round(sum(len((r["answer"] or "").split()) for r in rs) / len(rs)) if rs else 0  # noqa: E731
        changed = rate(ra) != rate(rb)
        rows.append(f"| {qid} | {rate(ra)} | {rate(rb)} | {words(ra)} → {words(rb)} |{' ←' if changed else ''}")
        body += [f"### {qid}", "", "**eski:**", "", (ra[0]["answer"] if ra else "-")[:1200], "",
                 "**yeni:**", "", (rb[0]["answer"] if rb else "-")[:1200], ""]
    lines += ["## Sorular", "", "| soru | eski | yeni | kelime |", "|---|---|---|---|", *rows, "",
              "## Cevaplar (ilk tekrar)", "", *body]
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--no-memory", action="store_true", help="kimlik belleğini okuma")
    a = p.parse_args()
    text = report(a.old, a.new, None if a.no_memory else Memory())
    out = a.out or a.new.with_name(a.new.stem + "-drift.md")
    out.write_text(text)
    print(text.split("## Cevaplar")[0])
    print(f"ayrıntı: {out}")


if __name__ == "__main__":
    main()
