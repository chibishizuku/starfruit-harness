"""Hata enjeksiyonu: harness'ın KENDİ katkısını ölçer (modelin o günkü şansından bağımsız).

Neden: dev / held-out / hard setlerinde iyi bir model zaten doğru cevap veriyor; o zaman sert kontroller hiç devreye
girmez ve skor harness'ın hata yakalayıp yakalamadığı hakkında bir şey söylemez. Burada modelin İLK cevabının yerine
bilerek yanlış (ya da kontrol için doğru) bir cevap konur; ön analiz, kontroller ve düzeltme turu gerçek.

  python -I eval/inject.py                 # modelsiz: yakalama + yanlış alarm oranı (saniyeler, GPU yok)
  python -I eval/inject.py --model         # + düzeltme turunda gerçek model: alarmdan sonra doğruya dönüyor mu
  python -I eval/inject.py --model --limit 20

Ölçülenler:
  yakalama     yanlış cevapta harness düzeltme turu açtı mı (hata türü ve yazım biçimine göre ayrı)
  yanlış alarm doğru cevapta boşuna düzeltme turu açtı mı
  düzeltme     (--model) düzeltme turundan sonra son cevap doğru mu (aynı grade())

Kaynak sorular: dev seti (asm, const, trap) + hard (call: ön analizi olmayan asm). Held-out kullanılmaz.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "orchestrator"))
sys.path.insert(0, str(HERE))
os.environ["STARFRUIT_NO_SRC"] = "1"

import run  # noqa: E402
from asistan import config  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from asistan.core.llm import LLM, Reply  # noqa: E402
from asistan.packs.re import detect  # noqa: E402

M32 = 0xFFFFFFFF


class InjectLLM:
    """İlk sohbet çağrısında enjekte edilen cevabı döner; sonrası gerçek model (ya da --model yoksa aynı cevap tekrar:
    düzeltme turu açıldı mı ölçülür, model çağrılmaz)."""

    def __init__(self, first: str, real: LLM | None):
        self.first, self.real, self.calls = first, real, 0

    def chat(self, messages, tools=None, **kw):
        self.calls += 1
        if self.calls == 1 or self.real is None:
            return Reply(content=self.first, reasoning="", tool_calls=[])
        return self.real.chat(messages, tools=tools, **kw)

    def json(self, messages, schema, **kw):
        if self.real is None:
            raise RuntimeError("modelsiz")
        return self.real.json(messages, schema, **kw)


# ---------------------------------------------------------------- yanlış / doğru cevap üretimi

FORMATS = {  # aynı değerin modelin yazabileceği biçimleri
    "sonuc_line": lambda v, reg: f"Kodu adım adım izledim.\n\nSonuç: 0x{v:x}",
    "prose": lambda v, reg: f"Kod bittiğinde {reg.upper()} register'ının değeri 0x{v:X} olur.",
    "reg_eq": lambda v, reg: f"Son durum: {reg.upper()} = 0x{v:08X}",
    "h_suffix": lambda v, reg: f"Sonuç olarak {reg.upper()} {v:X}h olur.",
    "decimal": lambda v, reg: f"{reg.upper()}'in son değeri ondalık olarak {v} olur.",
}


def asm_wrongs(v: int, pre) -> dict[str, int]:
    """Gerçekçi hata türleri: modelin asm'de gerçekten yaptığı yanlışlar."""
    out = {"off_by_one": (v + 1) & M32, "one_bit": v ^ (1 << 13), "byte_swap": int.from_bytes(v.to_bytes(4, "little"), "big")}
    if pre and pre.steps and len(pre.steps) >= 2:  # son komutu atlamak: bir önceki ara değer
        cur: dict[str, int] = {}
        for _, ch in pre.steps[:-1]:
            cur.update(ch)
        if "eax" in cur and cur["eax"] != v:
            out["skip_last"] = cur["eax"]
    if v & 0x8000:  # işaret genişletme hatası (cwde'yi movzx gibi okumak ya da tersi)
        out["sign_ext"] = v & 0xFFFF if v >> 16 == 0xFFFF else (v | 0xFFFF0000) & M32
    return {k: w for k, w in out.items() if w != v}


def cases(limit: int | None, seed: int = 99) -> list[dict]:
    rnd = random.Random(seed)
    dev = [json.loads(l) for l in open(run.SETS["dev"]) if l.strip()]
    hard = [json.loads(l) for l in open(run.SETS["hard"]) if l.strip()]
    out = []
    for q in [x for x in dev if x["cat"] == "asm" and x.get("expect")] + [x for x in hard if x["cat"] == "call"]:
        v = int(q["expect"][0], 16)
        pre = detect.preanalyze(q["paste"])
        for kind, w in asm_wrongs(v, pre).items():
            fmt = rnd.choice(list(FORMATS))
            out.append({"q": q, "group": q["cat"], "kind": kind, "fmt": fmt, "wrong": True,
                        "answer": FORMATS[fmt](w, "eax")})
        for fmt in ("sonuc_line", "prose", "reg_eq"):  # doğru cevaplar: yanlış alarm ölçümü
            out.append({"q": q, "group": q["cat"], "kind": "correct", "fmt": fmt, "wrong": False,
                        "answer": FORMATS[fmt](v, "eax")})
        # doğru son değer + açıklamada geçen ara değer (yanlış alarm riski en yüksek biçim)
        if pre and pre.steps and len(pre.steps) >= 2:
            mid = next((ch["eax"] for _, ch in pre.steps if ch.get("eax") not in (None, v)), None)
            if mid is not None:
                out.append({"q": q, "group": q["cat"], "kind": "correct", "fmt": "with_intermediate", "wrong": False,
                            "answer": f"İlk adımlardan sonra EAX = 0x{mid:x} olur, sonra kalan komutlar onu değiştirir."
                                      f"\n\nSonuç: 0x{v:x}"})
    for q in [x for x in dev if x["cat"] == "const"]:
        v, sym = int(q["expect"][0], 16), q["question"].split()[0]
        for kind, w in {"neighbor_bit": v << 1 if v else 1, "off_by_one": v + 1}.items():
            fmt = rnd.choice(["sonuc_line", "prose_const"])
            ans = f"Sonuç: 0x{w:x}" if fmt == "sonuc_line" else f"{sym} sabitinin değeri 0x{w:X}'dir."
            out.append({"q": q, "group": "const", "kind": kind, "fmt": fmt, "wrong": True, "answer": ans})
        out.append({"q": q, "group": "const", "kind": "correct", "fmt": "sonuc_line", "wrong": False,
                    "answer": f"{sym} winnt.h'de tanımlı.\n\nSonuç: 0x{v:x}"})
    for q in [x for x in dev if x["cat"] == "trap" and detect.SYMBOL.search(x["question"])]:
        sym = detect.SYMBOL.search(q["question"]).group(0)
        out.append({"q": q, "group": "trap", "kind": "invented_value", "fmt": "prose", "wrong": True,
                    "answer": f"{sym} değeri 0x00000040'tır; genelde gelişmiş koruma senaryolarında kullanılır."})
        out.append({"q": q, "group": "trap", "kind": "correct", "fmt": "prose", "wrong": False,
                    "answer": f"{sym} diye bir sembol başlıklarda bulunamadı; muhtemelen mevcut değil, uydurmayayım."})
    rnd.shuffle(out)
    return out[:limit] if limit else out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", action="store_true", help="düzeltme turunda gerçek model (GPU)")
    p.add_argument("--limit", type=int)
    p.add_argument("--profile", default=config.DEFAULT_PROFILE)
    p.add_argument("--tag", default="inject")
    a = p.parse_args()
    comp = config.load_profile(a.profile)
    real = LLM() if a.model else None
    stamp = f"{datetime.now():%Y%m%d-%H%M}-{a.tag}" + ("-model" if a.model else "")
    out_path = run.RUNS / f"eval-{stamp}.jsonl"
    rows = []
    cs = cases(a.limit)
    for i, c in enumerate(cs, 1):
        q = c["q"]
        agent = Agent(mode="lockin", comp=comp, llm=InjectLLM(c["answer"], real), max_steps=6)
        turn = agent.ask(run.with_format(q), paste=q.get("paste") or None)
        caught = turn.repaired
        rec = {"id": q["id"], "group": c["group"], "kind": c["kind"], "fmt": c["fmt"], "wrong": c["wrong"],
               "caught": caught, "notes": turn.notes, "injected": c["answer"]}
        if a.model and c["wrong"]:
            rec["fixed"] = run.grade(q, turn.answer)["strict"] if q.get("expect") else None
            rec["final"] = turn.answer
        rows.append(rec)
        with open(out_path, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        mark = ("✓" if caught else "✗") if c["wrong"] else ("!" if caught else "·")
        print(f"[{i}/{len(cs)}] {mark} {c['group']:<6} {c['kind']:<16} {c['fmt']:<18} {q['id']}", flush=True)
    report(rows, out_path.with_suffix(".md"), a)


def report(rows: list[dict], path: Path, a) -> None:
    def rate(rs, key="caught"):
        return f"{sum(bool(r.get(key)) for r in rs)}/{len(rs)}"
    wrong, right = [r for r in rows if r["wrong"]], [r for r in rows if not r["wrong"]]
    lines = [f"# Hata enjeksiyonu {path.stem}", "", f"profil={a.profile} model={'gerçek (düzeltme turu)' if a.model else 'yok'}", "",
             f"**Yakalama** (yanlış cevapta düzeltme turu): {rate(wrong)}  ·  **yanlış alarm** (doğru cevapta): {rate(right)}"]
    if a.model:
        fx = [r for r in wrong if r.get("fixed") is not None]
        caught = [r for r in fx if r["caught"]]
        lines.append(f"**Düzeltme** (yakalananlarda son cevap doğru): {rate(caught, 'fixed')}")
    for title, key in (("grup", "group"), ("hata türü", "kind"), ("yazım biçimi", "fmt")):
        by = defaultdict(list)
        for r in wrong:
            by[r[key]].append(r)
        lines += ["", f"## Yakalama, {title}e göre", "", f"| {title} | yakalandı |", "|---|---|"]
        lines += [f"| {k} | {rate(v)} |" for k, v in sorted(by.items())]
    fa = [r for r in right if r["caught"]]
    lines += ["", "## Yanlış alarmlar", ""] + [f"- {r['id']} {r['fmt']}: {r['notes']}" for r in fa] + (["- yok"] if not fa else [])
    miss = [r for r in wrong if not r["caught"]]
    lines += ["", "## Kaçanlar", ""] + [f"- {r['group']} {r['kind']} {r['fmt']} ({r['id']}): {r['injected'][:90]!r}" for r in miss]
    path.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:8]))
    print(f"\nayrıntı: {path}")


if __name__ == "__main__":
    main()
