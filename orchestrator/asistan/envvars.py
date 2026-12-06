"""Ortam değişkenleri: `STARFRUIT_<AD>`. Eski ad `ASISTAN_<AD>` da okunur (2026-12-06 ad değişikliği: makinedeki
env.local.sh, systemd unit'leri ve zamanlayıcılar kırılmasın). İkisi birden varsa yenisi kazanır."""
from __future__ import annotations

import os

PREFIX, OLD = "STARFRUIT_", "ASISTAN_"


def get(name: str, default=None):
    return os.environ.get(PREFIX + name, os.environ.get(OLD + name, default))
