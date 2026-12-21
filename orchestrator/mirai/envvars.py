"""Ortam değişkenleri: `MIRAI_<AD>`. Eski `STARFRUIT_<AD>` ve daha eski `ASISTAN_<AD>` da okunur (ad
değişikliklerinde makinedeki env.local.sh, systemd unit'leri ve zamanlayıcılar kırılmasın). Önce yeni ad kazanır."""
from __future__ import annotations

import os

PREFIX, OLD, OLDEST = "MIRAI_", "STARFRUIT_", "ASISTAN_"


def get(name: str, default=None):
    return os.environ.get(PREFIX + name, os.environ.get(OLD + name, os.environ.get(OLDEST + name, default)))
