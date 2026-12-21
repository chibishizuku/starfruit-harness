"""LoRA eğitimi (notlar: Fine-tune, Seviye 3). Varsayılan KAPALI (config/features.toml [learning]).

DURUM: bu dosyadaki eğitim adımı Nyx'te HİÇ ÇALIŞTIRILMADI (eğitim kütüphaneleri ve GPU yok). `--dry-run` veri ve
ayarları doğrular, komutu gösterir. Sunucudaki ilk gerçek koşuda kütüphane sürümüne göre pürüz beklenmeli.

Her eğitim, birikmiş TÜM temiz veriyle base modelden SIFIRDAN yapılır (üst üste adapter eklenmez): notlardaki
"geceleri üst üste eklemek yerine arada bir tüm temiz veriyle sıfırdan adapter" önlemi, en basit hâliyle.

Arka uçlar:
  trl  transformers + peft + trl (CUDA sunucu). Script adapter dizinine yazılır ve alt süreçte çalışır.
  mlx  mlx-lm (Mac). Sadece SFT; DPO desteklenmez.
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .. import config
from . import adapters, data

TRL_SCRIPT = r'''# mirai tarafından üretildi: {created}. Elle düzenlenebilir.
import json, sys
from datasets import load_dataset
from peft import LoraConfig
cfg = json.loads({cfg_json!r})
ds = load_dataset("json", data_files=cfg["dataset"], split="train")
lora = LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"], lora_dropout=cfg["lora_dropout"],
                  target_modules="all-linear", task_type="CAUSAL_LM")
common = dict(output_dir=cfg["out"], num_train_epochs=cfg["epochs"], learning_rate=cfg["learning_rate"],
              per_device_train_batch_size=1, gradient_accumulation_steps=8, logging_steps=10, save_strategy="no",
              bf16=True, report_to=[])
if cfg["method"] == "dpo":
    from trl import DPOConfig as C, DPOTrainer as T
else:
    from trl import SFTConfig as C, SFTTrainer as T
args = C(**common)
for name in ("max_length", "max_seq_length"):  # TRL sürümleri arasında ad değişti
    if hasattr(args, name):
        setattr(args, name, cfg["max_seq_len"])
trainer = T(model=cfg["base_model"], args=args, train_dataset=ds, peft_config=lora)
trainer.train()
trainer.save_model(cfg["out"])
print("TRAINED", cfg["out"])
'''


def _mix_replay(sft: Path, tc: dict, out: Path) -> dict:
    rows = sft.read_text().splitlines()
    rep = {"task_rows": len(rows), "replay_rows": 0}
    if tc.get("replay_dataset"):
        replay = Path(tc["replay_dataset"]).read_text().splitlines()
        k = int(len(rows) * tc["replay_ratio"] / max(1e-9, 1 - tc["replay_ratio"]))
        pick = random.Random(0).sample(replay, min(k, len(replay)))
        rows += pick
        rep["replay_rows"] = len(pick)
    random.Random(1).shuffle(rows)
    out.write_text("\n".join(rows) + "\n")
    return rep


def plan(name: str | None = None) -> dict:
    """Veriyi hazırla, ayarları doğrula, çalıştırılacak komutu kur. Hiçbir şey eğitmez."""
    lc = config.features()["learning"]
    tc = lc["train"]
    name = name or f"{tc['method']}-{datetime.now():%Y%m%d-%H%M}"
    d = adapters.adapter_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    problems = []
    if not tc.get("base_model"):
        problems.append("learning.train.base_model is empty (the HF model the GGUF was built from)")
    if tc["backend"] == "mlx" and tc["method"] == "dpo":
        problems.append("the mlx backend does not support DPO")
    if lc["location"] == "rented" and lc.get("allow_personal_data"):
        problems.append("warning: with location=rented, personal data is already outside (allow_personal_data ignored)")
    raw = d / ("sft_raw.jsonl" if tc["method"] == "sft" else "dpo.jsonl")
    stats = data.build_sft(raw) if tc["method"] == "sft" else data.build_dpo(raw)
    dataset = raw
    if tc["method"] == "sft":
        dataset = d / "train.jsonl"
        stats.update(_mix_replay(raw, tc, dataset))
    n = sum(1 for l in dataset.read_text().splitlines() if l.strip())
    if n == 0:
        problems.append("no data: run a STaR round first (`mirai learn star`) or `mirai fb ... good|bad --fix`")
    cfg = {**tc, "dataset": str(dataset), "out": str(d / "adapter_hf")}
    if tc["backend"] == "trl":
        script = d / "train_trl.py"
        script.write_text(TRL_SCRIPT.format(created=datetime.now().isoformat(timespec="seconds"),
                                            cfg_json=json.dumps(cfg)))
        cmd = [sys.executable, str(script)]
    else:
        mdir = d / "mlx_data"
        mdir.mkdir(exist_ok=True)
        lines = dataset.read_text().splitlines()
        cut = max(1, len(lines) // 20)
        (mdir / "valid.jsonl").write_text("\n".join(lines[:cut]) + "\n")
        (mdir / "train.jsonl").write_text("\n".join(lines[cut:]) + "\n")
        iters = max(50, tc["epochs"] * max(1, len(lines) - cut))
        cmd = ["mlx_lm.lora", "--model", tc["base_model"], "--train", "--data", str(mdir), "--fine-tune-type",
               "lora", "--adapter-path", cfg["out"], "--iters", str(iters), "--learning-rate", str(tc["learning_rate"])]
    adapters.write_meta(name, {"status": "planned", "method": tc["method"], "backend": tc["backend"],
                               "base_model": tc["base_model"], "examples": n, "data": stats,
                               "created": datetime.now().isoformat(timespec="seconds"), "command": cmd})
    return {"name": name, "dir": str(d), "examples": n, "data": stats, "command": cmd,
            "problems": [p for p in problems if not p.startswith("warning:")], "warnings": [p for p in problems if p.startswith("warning:")]}


def run(name: str | None = None, dry_run: bool = False) -> dict:
    p = plan(name)
    if dry_run or p["problems"]:
        return {**p, "ran": False}
    tool = p["command"][0]
    if tool != sys.executable and not shutil.which(tool):
        return {**p, "ran": False, "problems": [f"{tool} not found (backend not installed)"]}
    res = subprocess.run(p["command"], capture_output=True, text=True)
    ok = res.returncode == 0
    adapters.update_meta(p["name"], status="trained" if ok else "train_failed",
                         log_tail=(res.stdout + res.stderr)[-4000:])
    return {**p, "ran": True, "ok": ok, "log_tail": (res.stdout + res.stderr)[-1500:]}
