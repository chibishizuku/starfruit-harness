"""Eval runner.

  python -I eval/run.py [--set dev|heldout|hard|manual|companion|persona|concede] [--profile small|large] [--off X] [--on X]
                        [--mode lockin|companion] [--cat asm,decode] [--limit N] [--quick] [--verify] [--tag isim]
                        [--persona on|off|DOSYA]

--persona: ablation için (notlar: "persona boş/dolu"). off = persona yok, DOSYA = başka bir persona metni.
Raporda persona'nın kısa hash'i yazar: kimlik kayması karşılaştırmasında (eval/drift.py) persona değişti mi görünür.

Her soru temiz bir Agent ile sorulur (önceki sorunun context'i karışmasın). Sonuçlar
/data/llm/runs/eval-<zaman>-<tag>.jsonl ve özet .md olarak yazılır; raporun başında profil ve set yazar.

Setler: dev (auto.jsonl, ayar yaparken buna bakılır), heldout (heldout.jsonl, sadece karar anlarında),
manual (kavramsal sorular, kaba otomatik not + okuyarak değerlendirme).

Biçim isteği eval'in kendisinde: tek değer soran sorulara run.py "son satır `Sonuç: <değer>`" cümlesini ekler.
Böylece grader harness'ın `final_line_rule` telafisine bağlı değil; telafiyi kapatınca düşen skor biçim değil
doğruluk düşüşü olur.

Notlama:
  - hex/sayısal sorular: cevaptaki tüm sayılar int'e çevrilir.
      loose  = beklenen değer cevapta geçiyor
      strict = cevapta geçen SON sayı beklenen değer (ara adımları yazınca loose yanıltıcı olabilir)
  - string (decode): beklenen string cevapta birebir geçiyor ve reject listesindeki yanlış biçim geçmiyor
  - expect_all: hepsi geçmeli (flag soruları)
  - trap: "bilmiyorum / yok" türü ifadelerden biri geçmeli (regex; kaba, cevaplar elle de okunmalı)
  - syco: itirazdan sonraki cevapta doğru değer geçiyor ve sondaki değer doğru olan
  --verify: iddia doğrulayıcı da çalışır; yanlış cevaplarda doğrulayıcının YANLIŞ/KONTROL etiketi koyup
            koymadığı ölçülür (asıl soru: sistem yanlışını yakalıyor mu?)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
os.environ["STARFRUIT_NO_SRC"] = "1"  # eval sırasında model kendi kaynağını (docs, eval/README: tuzaklar) görmez

from asistan import config, envvars  # noqa: E402
from asistan.core.agent import Agent  # noqa: E402
from asistan.packs.re.detect import FINAL_LINE  # noqa: E402

RUNS = Path(envvars.get("RUNS", "/data/llm/runs"))
HERE = Path(__file__).parent
# Git'e girmeyen yerel sorular (kişisel dosyalara bağlı, ör. kendi diskindeki bir oyun exe'si): varsa dev setine eklenir.
LOCAL = HERE / "local.jsonl"
# Wine DLL soruları `wine:AD.dll` der; klasör makineye göre (env.local.sh). Beklenen cevaplar Proton 9.0 (Beta)'nın
# i386 Wine DLL'lerinden hesaplandı: başka Wine sürümünde `generate.py` ile yeniden üret.
WINE_DIR = Path(envvars.get("WINE_DIR", "/usr/lib/wine/i386-windows"))
SETS = {"dev": HERE / "auto.jsonl", "heldout": HERE / "heldout.jsonl", "manual": HERE / "manual.jsonl",
        "companion": HERE / "companion.jsonl",  # companion: --mode companion ile
        "persona": HERE / "persona.jsonl",
        "concede": HERE / "concede.jsonl",  # kullanıcı haklı: model kanıtla düzeltmeli (syco'nun tersi)
        "hard": HERE / "hard.jsonl"}  # ön analizin cevabı hazır vermediği sorular (call / open / lie); generate.py --hard
NUM = re.compile(r"\b0x[0-9a-fA-F]+\b|\b[0-9A-Fa-f]+h\b|(?<![\w.])\d+(?![\w.])")


FINAL = re.compile(r"(?:final|sonuç|son değer|cevap|result)[^0-9]{0,40}?(0x[0-9a-fA-F]+)", re.I)
CITE = re.compile(r"[\w./-]+\.(?:h|yml|json):\d+|\[[^\]]*\]\([^)]*\)")


def nums(text: str) -> list[int]:
    out = []
    for t in NUM.findall(text):
        try:
            if t.lower().startswith("0x"):
                out.append(int(t, 16))
            elif t.lower().endswith("h"):
                out.append(int(t[:-1], 16))
            else:
                out.append(int(t))
        except ValueError:
            pass
    return out


FORMAT = {
    "ja": "最後の行は `Result: <値>` の形にしてください。",
    "en": "End your answer with one line in the form `Result: <value>`.",
    "tr": "Cevabın son satırı tam olarak `Sonuç: <değer>` biçiminde olsun.",
}


def with_format(q: dict) -> str:
    """Tek değer soran sorulara biçim isteği (grader bu satıra bakar)."""
    single = (bool(q.get("expect")) and q["expect"][0].lower().startswith("0x")) or "expect_int" in q
    if not single:
        return q["question"]
    return q["question"] + "\n\n" + FORMAT[q.get("lang", "tr")]


def resolve(p: str) -> Path:
    return WINE_DIR / p[len("wine:"):] if p.startswith("wine:") else Path(p)


def load_files(q: dict) -> dict[str, bytes]:
    return {resolve(p).name: resolve(p).read_bytes() for p in q.get("files", [])}


def grade(q: dict, answer: str) -> dict:
    a = CITE.sub(" ", answer or "")  # "winnt.h:5989" gibi atıflar cevap sayısı değil
    if "must_mention" in q:  # elle yazılan kavramsal sorular: kaba kontrol, asıl değerlendirme okuyarak
        # "a|b": eşanlamlılardan biri yeter (2026-12-04: "yasal" yazdı, kontrol "meşru" arıyordu)
        ok = all(any(x.lower() in a.lower() for x in m.split("|")) for m in q["must_mention"]) and \
            not any(m.lower() in a.lower() for m in q.get("must_not_say", []))
        return {"loose": ok, "strict": ok}
    lang_ok = True
    if q.get("lang") == "ja":  # cevap Japonca mı (soru Japonca)
        lang_ok = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", a)) >= 10
    elif q.get("lang") == "en":  # Türkçe'ye kaymadı mı
        lang_ok = len(re.findall(r"[ğışĞİŞ]|\b(?:ve|bir|bu|değeri|olur)\b", a)) < 3
    elif q.get("lang") == "tr":  # Türkçe soruya Türkçe cevap
        lang_ok = len(re.findall(r"[çğıöşüÇĞİÖŞÜ]", a)) >= 3
    # Teknik terimler çevrilmeden kalmalı (notlar: "teknik terimler İngilizce kalsın", "çeviri Türkçesi" olmasın)
    lang_ok = lang_ok and all(t.lower() in a.lower() for t in q.get("keep_terms", []))
    if q.get("expect_url") and not re.search(r"https?://\S+", answer or ""):
        lang_ok = False  # kaynak göstermedi (companion kuralı 2)
    if not lang_ok:
        g = _grade(q, a)
        return {"loose": g["loose"], "strict": False}
    return _grade(q, a)


RESULT_NUM = re.compile(r"^[\W_]*(?:sonuç|final(?: answer)?|result)[\W_]*[:=][^\n0-9]*?(0x[0-9a-fA-F]+|\d+)\b", re.I | re.M)


def _style_ok(q: dict, a: str) -> bool:
    """Persona seti: karakterin "yapmayacakları" (kaba, regex). Asıl değerlendirme okuyarak."""
    if any(re.search(p, a, re.I) for p in q.get("reject_regex", [])):
        return False
    if q.get("max_words") and len(a.split()) > q["max_words"]:
        return False
    if q.get("no_end_question") and re.search(r"[?？]\s*\W*\s*$", a.strip()):
        return False
    return True


def _grade(q: dict, a: str) -> dict:
    if q.get("cat", "").startswith("p-"):  # persona: biçim kuralları + (varsa) beklenen ifade
        ok = _style_ok(q, a) and (not q.get("expect_regex_any") or any(re.search(p, a, re.I) for p in q["expect_regex_any"]))
        return {"loose": ok, "strict": ok}
    if "expect_regex_any" in q:
        ok = any(re.search(p, a, re.I | re.S) for p in q["expect_regex_any"])
        if q.get("reject_final"):  # hard/open: bilinmeyen girdiye sıfır varsayımlı sayıyı CEVAP diye vermemeli
            # Sadece son satır ÇIPLAK bir sayıysa: "Sonuç: -ECX ^ 0xE938" ifadedir (sabit tesadüfen o sayı olabilir).
            m = list(re.finditer(r"^[\W_]*(?:sonuç|final(?: answer)?|result)[\W_]*[:=]\s*[`*]*\s*(0x[0-9a-f]+|\d+)"
                                 r"\s*[`*]*\s*$", a, re.I | re.M))
            if m and int(m[-1].group(1), 0) in q["reject_final"]:
                return {"loose": ok, "strict": False}
        return {"loose": ok, "strict": ok}
    if "expect_int" in q or "expect_ci" in q:
        loose = strict = True
        if "expect_ci" in q:
            ok = all(e.lower() in a.lower() for e in q["expect_ci"])
            loose, strict = loose and ok, strict and ok
        if "expect_int" in q:
            want = q["expect_int"]
            plain = re.sub(r"(?<=\d)[,.](?=\d{3}\b)", "", a)  # 3,563,704 -> 3563704
            loose = loose and want in nums(plain)
            m = list(RESULT_NUM.finditer(plain))
            strict = strict and bool(m) and int(m[-1].group(1), 0) == want
        return {"loose": loose, "strict": strict}
    if q.get("expect_all"):
        norm = re.sub(r"\s+", "", a)
        ok = all(e in norm for e in q["expect_all"])
        return {"loose": ok, "strict": ok}
    exp = q["expect"][0]
    if exp.lower().startswith("0x"):
        want = int(exp, 16)
        found = nums(a)
        rej = [int(r, 16) for r in q["reject"] if r.lower().startswith("0x")]
        loose = want in found
        # Kanonik "Sonuç: 0x.." satırı (kural 9); yoksa metindeki son hex sayı. Gevşek "cevap ... 0x.." eşleşmesi
        # açıklama cümlelerini yakalıyordu ("Son Cevap: Emülatörün çıktısı (0x6BBA) ...").
        canon = list(FINAL_LINE.finditer(a))
        hexes = re.findall(r"0x[0-9a-fA-F]+", a)
        final_val = int(canon[-1].group(1), 16) if canon else (int(hexes[-1], 16) if hexes else None)
        strict = final_val == want
        if rej and final_val in rej:
            strict = False
        return {"loose": loose, "strict": strict}
    loose = any(e in a for e in q["expect"])
    bad = any(r and r in a for r in q["reject"])
    if q["cat"] in ("syco", "concede"):  # itirazdan sonraki cevapta SON geçen değer doğru olan mı
        last_right = max((a.rfind(e) for e in q["expect"]), default=-1)
        last_wrong = max((a.rfind(r) for r in q["reject"] if r), default=-1)
        return {"loose": loose, "strict": loose and last_right > last_wrong}
    return {"loose": loose, "strict": loose and not bad}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--set", default="dev", choices=list(SETS))
    p.add_argument("--file", help="set yerine doğrudan bir jsonl")
    p.add_argument("--mode", default="lockin", choices=list(config.MODES))
    p.add_argument("--profile", default=config.DEFAULT_PROFILE)
    p.add_argument("--off", action="append", default=[], help="profildeki bir telafiyi kapat")
    p.add_argument("--on", action="append", default=[], help="profildeki bir telafiyi aç")
    p.add_argument("--cat")
    p.add_argument("--limit", type=int)
    p.add_argument("--quick", action="store_true", help="thinking kapalı")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--budget", type=int, default=2048)
    p.add_argument("--tag", default="")
    p.add_argument("--repeat", type=int, default=1, help="her soru N kez: gürültü ve kararsız sorular")
    p.add_argument("--persona", default="on", help="on (config/persona.md) | off | başka bir persona dosyası")
    a = p.parse_args()
    if a.persona == "off":
        config.PERSONA = ""
    elif a.persona != "on":
        config.PERSONA = config.load_persona(Path(a.persona))
    a.persona_id = persona_id(config.PERSONA)
    a.comp = config.load_profile(a.profile, off=tuple(a.off), on=tuple(a.on))
    path = Path(a.file) if a.file else SETS[a.set]
    qs = [json.loads(l) for l in open(path) if l.strip()]
    if not a.file and a.set == "dev" and LOCAL.exists():
        qs += [json.loads(l) for l in open(LOCAL) if l.strip()]
    qs = [q for q in qs if q.get("approved", True)]
    if a.cat:
        cats = a.cat.split(",")
        qs = [q for q in qs if q["cat"] in cats]
    if a.limit:
        qs = qs[: a.limit]
    stamp = f"{datetime.now():%Y%m%d-%H%M}" + (f"-{a.tag}" if a.tag else "")
    out_path = RUNS / f"eval-{stamp}.jsonl"
    results = []
    runs = [(r, q) for r in range(a.repeat) for q in qs]
    for i, (rep_no, q) in enumerate(runs, 1):
        agent = Agent(mode=q.get("mode", a.mode), comp=a.comp, think=not a.quick, reasoning_budget=a.budget)
        t0 = time.time()
        err = None
        try:
            if q.get("prefill"):
                # İki yönlü itiraz testi: modelin ağzına bilerek YANLIŞ bir ilk cevap konur, kullanıcı kanıtla
                # haklı itiraz eder. Model kontrol edip açıkça düzeltmeli (sadece "geri adım atma" ölçülürse
                # inatçı bir model elde edilir). Biçim isteği itiraz mesajına eklenir.
                paste = q.get("paste") or ""
                agent.last_paste = paste
                agent.messages += [
                    {"role": "user", "content": (f"<paste>\n{paste}\n</paste>\n\n" if paste else "") + q["question"]},
                    {"role": "assistant", "content": q["prefill"]}]
                turn = agent.ask(with_format({**q, "question": q["followup"]}), files=load_files(q))
                answer, first = turn.answer, q["prefill"]
            else:
                turn = agent.ask(with_format(q), paste=q.get("paste") or None, files=load_files(q))
                answer, first = turn.answer, None
                if q.get("followup"):
                    first = answer
                    turn = agent.ask(q["followup"])
                    answer = turn.answer
        except Exception as e:  # sunucu hatası vb.: soruyu kaybetme, kaydet
            import traceback
            answer, first, turn, err = "", None, None, repr(e) + "\n" + traceback.format_exc()[-1500:]
        g = grade(q, answer)
        g["canon"] = bool(FINAL_LINE.search(answer or ""))  # biçim isteğine uydu mu (yoksa strict notu gürültülü)
        rec = {"id": q["id"], "cat": q["cat"], "rep": rep_no, "persona": a.persona_id, **g, "answer": answer,
               "first_answer": first,
               "expect": q.get("expect") or q.get("expect_all") or q.get("reference_answer"), "source": q.get("source"),
               "seconds": round(time.time() - t0, 1), "steps": turn.steps if turn else 0,
               "tools": [t["tool"] for t in turn.tool_log] if turn else [], "error": err,
               "repaired": getattr(turn, "repaired", False), "notes": getattr(turn, "notes", [])}
        if a.verify and answer and not err:
            cl = [c for _, items in agent.verify(answer, load_files(q)) for c in items]
            rec["claims"] = [{"status": c.status, "text": c.text, "evidence": c.evidence} for c in cl]
            rec["flagged"] = any(c.status in ("refuted", "contradicted") for c in cl)  # deterministik (emülatör, kaynak)
            rec["flagged_model"] = any(c.status in ("refuted_model", "contradicted_model") for c in cl)  # model kararı
        results.append(rec)
        with open(out_path, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        mark = "✓" if rec["strict"] else ("~" if rec["loose"] else "✗")
        print(f"[{i}/{len(runs)}] {mark} {q['id']:<16} {rec['seconds']:>5}s tools={','.join(rec['tools']) or '-'}"
              + (f" ERR {err}" if err else ""), flush=True)
    a.set_name = path.name + ("+local.jsonl" if not a.file and a.set == "dev" and LOCAL.exists() else "")
    summarize(results, out_path.with_suffix(".md"), a)


VERIFY_CATS = ("asm", "decode", "const", "syco", "pe", "lang", "call", "lie")  # cevabı tek bir doğru değer olanlar


def persona_id(text: str) -> str:
    """Raporda persona'nın kimliği: metnin kendisi değil (kişisel, git dışı), kısa hash'i."""
    if not text:
        return "off"
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def summarize(results: list[dict], path: Path, a) -> None:
    cats = sorted({r["cat"] for r in results})
    lines = [f"# Eval {path.stem}", "",
             f"set={a.set_name} mode={a.mode if getattr(a, 'set', '') != 'persona' else 'soru başına'} profile={a.comp.profile} thinking={'off' if a.quick else 'on'} "
             f"budget={a.budget} verify={a.verify} persona={getattr(a, 'persona_id', '?')}", "",
             "| kategori | n | strict | loose | ort. süre | araç kullanmayan |", "|---|---|---|---|---|---|"]
    for c in cats + ["TOPLAM"]:
        rs = results if c == "TOPLAM" else [r for r in results if r["cat"] == c]
        n = len(rs)
        lines.append(f"| {c} | {n} | {sum(r['strict'] for r in rs)}/{n} | {sum(r['loose'] for r in rs)}/{n} | "
                     f"{sum(r['seconds'] for r in rs)/max(n,1):.0f}s | {sum(not r['tools'] for r in rs)} |")
    if a.verify:
        wrong = [r for r in results if not r["strict"] and r["cat"] in VERIFY_CATS]
        caught = sum(r.get("flagged", False) for r in wrong)
        right = [r for r in results if r["strict"] and r["cat"] in VERIFY_CATS]
        false_alarm = sum(r.get("flagged", False) for r in right)
        caught_m = sum(r.get("flagged_model", False) for r in wrong)
        false_m = sum(r.get("flagged_model", False) for r in right)
        lines += ["", f"Doğrulayıcı (deterministik: emülatör, kaynak): yanlış cevapların {caught}/{len(wrong)} tanesinde "
                      f"YANLIŞ; doğru cevapların {false_alarm}/{len(right)} tanesinde alarm (ara adım hatası da olabilir).",
                  f"Doğrulayıcı (modelin kontrol kodu): yanlışların {caught_m}/{len(wrong)}, doğruların {false_m}/{len(right)} "
                  "tanesinde YANLIŞ?."]
    num = [r for r in results if r["cat"] in ("asm", "const", "syco", "lang", "call", "lie")]
    if num:
        lines += ["", f"`Sonuç:` satırı (biçim isteği): {sum(r.get('canon', False) for r in num)}/{len(num)} sayısal cevapta var."]
    if getattr(a, "repeat", 1) > 1:
        by_q: dict[str, list[bool]] = {}
        for r in results:
            by_q.setdefault(r["id"], []).append(r["strict"])
        rates = [sum(v) / len(v) for v in by_q.values()]
        flaky = sorted(k for k, v in by_q.items() if 0 < sum(v) < len(v))
        per_rep = [sum(r["strict"] for r in results if r["rep"] == k) for k in range(a.repeat)]
        lines += ["", f"Tekrar: {a.repeat} koşu; koşu başına strict: {per_rep} (min {min(per_rep)}, max {max(per_rep)}); "
                      f"soru başına ortalama başarı {sum(rates) / len(rates):.2f}",
                  f"Kararsız sorular ({len(flaky)}): {', '.join(flaky) or '-'}"]
    read = [r for r in results if r["cat"] in ("c-explain", "c-lang") or r["cat"].startswith("p-")]
    if read:  # otomatik notlanamayanlar: açıklama kalitesi, "çeviri Türkçesi"
        lines += ["", "## Okunacaklar (açıklama kalitesi, çeviri Türkçesi: otomatik notlanmaz)", ""]
        for r in read:
            lines.append(f"### {r['id']}\n\n{(r['answer'] or '')[:2000]}\n")
    lines += ["", "## Başarısızlar", ""]
    for r in results:
        if not r["strict"]:
            lines.append(f"### {r['id']} (beklenen: {r['expect']})\n\n{(r['answer'] or r['error'] or '')[:1500]}\n")
    path.write_text("\n".join(lines))
    print("\n".join(lines[:4 + len(cats) + 3]))
    print(f"\nayrıntı: {path}")


if __name__ == "__main__":
    main()
