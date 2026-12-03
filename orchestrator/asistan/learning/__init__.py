"""Öğrenme hattı (varsayılan KAPALI: config/features.toml [learning]).

  data.py      Seviye 2 düzeltme çiftleri, SFT / DPO dışa aktarımı (sanitize + kişisel veri kuralı)
  star.py      STaR: doğrulanan kendi denemeleri
  train.py     LoRA eğitimi (TRL ya da MLX) — Nyx'te hiç çalıştırılmadı, --dry-run doğrular
  adapters.py  GGUF'a çevirme, kalite kapısı (held-out), etkinleştirme / geri alma
"""
