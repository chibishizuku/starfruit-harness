"""STaR / rejection sampling verisi (notlar: Seviye 3). Model, cevabı byte'lardan kontrol edilen görevleri çözer;
doğrulananlar eğitim verisi olur. Hedef cevabı ezberletmek değil, ARAÇ KULLANMA becerisi: ne zaman emülatöre
gidilir, girdiler nasıl verilir, iddia nasıl test edilir.

Görevler eval/generate.py'nin üreticilerinden, AYRI tohumla (config learning.star.seed_start). Dev ya da held-out
setindeki bir soruyla birebir aynı çıkan görev atılır (eval kirlenmesin).

Tutulan deneme: strict doğru + en az bir araç çağrısı + harness düzeltme turu açmamış (dış düzeltmeyle
kurtarılmış cevap "beceri" örneği değil). Sanitize edilip state/star/<tarih>.jsonl'a yazılır.
"""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from datetime import datetime
from pathlib import Path

from .. import config
from ..core import memory
from ..core.sanitize import sanitize_record

EVAL = config.REPO / "eval"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_asistan_eval_{name}", EVAL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(EVAL))
    spec.loader.exec_module(mod)
    return mod


def eval_keys() -> set[tuple[str, str]]:
    keys = set()
    for f in ("auto.jsonl", "heldout.jsonl", "local.jsonl"):  # local: git dışı, varsa
        p = EVAL / f
        for l in p.read_text().splitlines() if p.exists() else []:
            q = json.loads(l)
            keys.add((q["question"], q.get("paste") or ""))
    return keys


def make_tasks(seed: int, n: int) -> list[dict]:
    gen = _load("generate")
    gen.rnd = random.Random(seed)
    per = max(1, n // 3)
    tasks = gen.gen_asm(per) + gen.gen_decode(per) + gen.gen_consts(per)
    seen = eval_keys()
    out = [t for t in tasks if (t["question"], t.get("paste") or "") not in seen]
    for t in out:
        t["id"] = f"star-{seed}-{t['id']}"
    return out[:n]


def keep(turn, graded: dict) -> bool:
    return bool(graded.get("strict")) and bool(turn.tool_log) and not turn.repaired


def run(llm=None, n: int | None = None, seed: int | None = None, agent_factory=None) -> dict:
    """Bir STaR turu. `llm`/`agent_factory` testler için. Tohum her turda ilerler (state'te saklanır)."""
    cfg = config.features()["learning"]
    sc = cfg["star"]
    st_path = memory.STATE / "star" / "state.json"
    st_path.parent.mkdir(parents=True, exist_ok=True)
    st = json.loads(st_path.read_text()) if st_path.exists() else {"next_seed": sc["seed_start"]}
    seed = seed if seed is not None else st["next_seed"]
    tasks = make_tasks(seed, n or sc["tasks_per_run"])
    grader = _load("run")
    from ..core.agent import Agent
    comp = config.load_profile(sc.get("profile"))
    out_path = memory.STATE / "star" / f"{datetime.now():%Y-%m}.jsonl"
    rep = {"seed": seed, "tasks": len(tasks), "kept": 0, "wrong": 0, "no_tool": 0, "repaired": 0, "error": 0}
    for t in tasks:
        agent = agent_factory() if agent_factory else Agent("lockin", comp=comp, llm=llm)
        try:
            turn = agent.ask(grader.with_format(t), paste=t.get("paste") or None)
        except Exception:
            rep["error"] += 1
            continue
        g = grader.grade(t, turn.answer)
        if keep(turn, g):
            rec = sanitize_record({"id": t["id"], "messages": agent.messages, "cat": t["cat"], "seed": seed})
            with open(out_path, "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            rep["kept"] += 1
        elif not g.get("strict"):
            rep["wrong"] += 1
        elif not turn.tool_log:
            rep["no_tool"] += 1
        else:
            rep["repaired"] += 1
    st["next_seed"] = seed + 1
    st_path.write_text(json.dumps(st))
    return rep
