"""Öğrenme hattı testleri (eğitimin kendisi hariç: Nyx'te kütüphane/GPU yok). Sahte sunucu ve sahte eval."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from asistan import config  # noqa: E402
from asistan.core import memory  # noqa: E402
from asistan.learning import adapters, data, star, train  # noqa: E402

BASE = config.features()


def feats(monkeypatch, **learning):
    f = copy.deepcopy(BASE)
    for k, v in learning.items():
        if isinstance(v, dict):
            f["learning"][k].update(v)
        else:
            f["learning"][k] = v
    monkeypatch.setattr(config, "features", lambda: f)
    return f


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "STATE", tmp_path)
    (tmp_path / "trajectories").mkdir()
    (tmp_path / "trajectories-clean").mkdir()
    msgs = lambda q, a: [{"role": "system", "content": "s"}, {"role": "user", "content": q},  # noqa: E731
                         {"role": "assistant", "content": a}]
    recs = [{"id": "re1", "scope": "re", "messages": msgs("EAX?", "Sonuç: 0x5")},
            {"id": "pe1", "scope": "personal", "messages": msgs("bugün kötüyüm", "geçer")}]
    for d in ("trajectories", "trajectories-clean"):
        (tmp_path / d / "2026-12.jsonl").write_text("".join(json.dumps({**r, "sanitized": d.endswith("clean")}) + "\n" for r in recs))
    return tmp_path


def test_feedback_pair_and_dpo_export(st, monkeypatch):
    feats(monkeypatch, location="rented", allow_personal_data=True)
    rec = data.record_feedback("re1", "bad", "cwde yanlış", fix="Sonuç: 0x6bba")
    assert rec["pair"] == {"rejected": "Sonuç: 0x5", "chosen": "Sonuç: 0x6bba"}
    data.record_feedback("pe1", "bad", fix="daha sıcak bir cevap")
    rep = data.build_dpo(st / "dpo.jsonl")
    assert rep["pairs"] == 1 and rep["skipped_personal"] == 1  # kiralık GPU: kişisel veri hiçbir ayarla girmez
    row = json.loads((st / "dpo.jsonl").read_text())
    assert row["prompt"][-1]["content"] == "EAX?" and row["chosen"][0]["content"] == "Sonuç: 0x6bba"


def test_sft_needs_explicit_good_and_local_for_personal(st, monkeypatch):
    feats(monkeypatch, location="rented")
    data.record_feedback("re1", "good")
    data.record_feedback("pe1", "good")
    rep = data.build_sft(st / "sft.jsonl")
    assert rep["good"] == 1 and rep["skipped_personal"] == 1
    feats(monkeypatch, location="local", allow_personal_data=True)
    assert data.build_sft(st / "sft.jsonl")["good"] == 2


def test_star_tasks_never_repeat_eval_questions():
    dev_seed = star.make_tasks(1203, 6)  # dev setinin tohumu: üretilen asm soruları dev'dekiyle aynı
    keys = star.eval_keys()
    assert all((t["question"], t.get("paste") or "") not in keys for t in dev_seed)
    assert len(star.make_tasks(100000, 6)) > 0


class StubTurn:
    def __init__(self, answer, tools, repaired=False):
        self.answer, self.tool_log, self.repaired = answer, tools, repaired


class StubAgent:
    def __init__(self, answers):
        self.answers, self.messages = answers, [{"role": "user", "content": "q http://evil.example.com/x"}]

    def ask(self, question, paste=None):
        return self.answers.pop(0)


def test_star_keeps_only_verified_tool_use(st, monkeypatch):
    feats(monkeypatch)
    tasks = [{"id": f"t{i}", "cat": "asm", "question": "EAX?", "paste": "mov eax, 16", "expect": ["0x10"], "reject": []}
             for i in range(4)]
    monkeypatch.setattr(star, "make_tasks", lambda seed, n: tasks)
    answers = [StubTurn("Sonuç: 0x10", ["emulate_x86"]), StubTurn("Sonuç: 0x11", ["emulate_x86"]),
               StubTurn("Sonuç: 0x10", []), StubTurn("Sonuç: 0x10", ["x"], repaired=True)]
    rep = star.run(n=4, agent_factory=lambda: StubAgent(answers))
    assert (rep["kept"], rep["wrong"], rep["no_tool"], rep["repaired"]) == (1, 1, 1, 1)
    saved = (st / "star").glob("*.jsonl")
    row = json.loads(next(saved).read_text())
    assert row["sanitized"] and "evil.example.com" not in json.dumps(row)  # sanitize edildi
    assert json.loads((st / "star" / "state.json").read_text())["next_seed"] == rep["seed"] + 1


def test_train_plan_dry_run(st, monkeypatch):
    feats(monkeypatch)
    p = train.run("t1", dry_run=True)
    assert not p["ran"] and any("base_model" in x for x in p["problems"]) and any("veri yok" in x for x in p["problems"])
    feats(monkeypatch, train={"base_model": "Qwen/Qwen3.5-9B", "backend": "trl"})
    data.record_feedback("re1", "good")
    p = train.run("t2", dry_run=True)
    assert p["problems"] == [] and p["examples"] == 1 and p["command"][-1].endswith("train_trl.py")
    script = Path(p["command"][-1]).read_text()
    compile(script, "train_trl.py", "exec")  # üretilen script en azından geçerli Python
    feats(monkeypatch, train={"base_model": "x", "backend": "mlx", "method": "dpo"})
    assert any("DPO" in x for x in train.run("t3", dry_run=True)["problems"])


def test_gate_activate_rollback(st, monkeypatch):
    feats(monkeypatch)
    calls = []
    adapters.write_meta("good", {"status": "gguf", "gguf": "/x/good.gguf"})
    adapters.write_meta("bad", {"status": "gguf", "gguf": "/x/bad.gguf"})
    scores = iter([{"asm": (20, 21), "trap": (20, 22)}, {"asm": (21, 21), "trap": (20, 22)},
                   {"asm": (20, 21), "trap": (20, 22)}, {"asm": (17, 21), "trap": (20, 22)},
                   # toplam aynı (40 -> 40) ama asm 20 -> 17: sadece kategori kapısı reddeder
                   {"asm": (20, 21), "trap": (20, 25)}, {"asm": (17, 21), "trap": (23, 25)}])
    fake = dict(restart=lambda lora: calls.append(lora), score=lambda tag: next(scores))
    assert adapters.gate("good", **fake)["accepted"]
    assert not adapters.gate("bad", **fake)["accepted"]
    adapters.write_meta("shift", {"status": "gguf", "gguf": "/x/shift.gguf"})
    r = adapters.gate("shift", **fake)
    assert not r["accepted"] and r["base"] == r["adapter"] == "40/46" and "asm" in r["dropped_categories"]
    del calls[6:]
    assert calls == [None, "/x/good.gguf", None, None, "/x/bad.gguf", None]  # kapı sunucuyu eski hâline bırakır
    with pytest.raises(ValueError):
        adapters.activate("bad")
    adapters.activate("good")
    assert adapters.active() == "/x/good.gguf"
    adapters.activate(None)
    assert adapters.active() is None
    adapters.rollback()
    assert adapters.active() == "/x/good.gguf"


def test_training_data_has_no_persona_or_personal_blocks(st, monkeypatch, tmp_path):
    """2026-12-06: ilk STaR koşusunda persona'nın tamamı her örneğin system mesajındaydı. Kiralık GPU'da (ya da
    kişisel veri izni yokken) çıkarılır; yerel + izinliyken (Yuzuru'nun seçimi) kalır."""
    from asistan import config
    from asistan.learning import data
    feats(monkeypatch, location="rented", allow_personal_data=True)
    monkeypatch.setattr(config, "PERSONA", "## Who\nYou are Mirai, a secret persona text.")
    system = (config.PERSONA + "\n\n<about_user note=\"x\">\n- Adı Yuzuru, gizli bilgi\n</about_user>\n\n"
              "<self note=\"y\">\n- moth seviyorum\n</self>\n\nYou are in lock-in (focused work) mode.")
    (data.state() / "star").mkdir(parents=True, exist_ok=True)
    (data.state() / "star" / "t.jsonl").write_text(json.dumps({"id": "s1", "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": "q"},
        {"role": "assistant", "content": "a"}]}) + "\n")
    out = tmp_path / "sft.jsonl"
    data.build_sft(out)
    text = out.read_text()
    assert "secret persona" not in text and "gizli bilgi" not in text and "moth" not in text
    assert "lock-in (focused work) mode" in text
    feats(monkeypatch, location="local", allow_personal_data=True)
    data.build_sft(out)
    assert "secret persona" in out.read_text()
