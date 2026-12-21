"""RE-specific memory guard.

Only the RE pack knows what a sample indicator looks like. The core memory system stays domain-neutral:
a pack may reject a note before it is stored, and the core labels the rejection.
"""
from __future__ import annotations

import re

# re notlarına giremeyecekler (notlar: "re özetleri IOC, hash, C2 ve kod içermez"). Kaba ve bilinçli olarak
# fazla temkinli: tutarsa not hiç kaydedilmez (yanlış pozitif = bir not kaybı, yanlış negatif = sızıntı).
IOC = re.compile(
    r"\b[0-9a-f]{32}\b|\b[0-9a-f]{40}\b|\b[0-9a-f]{64}\b"           # md5 / sha1 / sha256
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b"                                  # IPv4
    r"|https?://|\b[\w-]+\.(?:com|net|org|io|ru|cn|xyz|top|info|biz|onion)\b"  # URL / domain
    r"|\b0x[0-9a-f]{5,}\b|\b[0-9a-f]{8,}h\b"                         # adres / büyük sabit
    r"|\b[A-Za-z]:\\|\\\\|\bHK(?:LM|CU|EY_)\w*"                      # Windows yolu / UNC / registry
    r"|[{};]\s*$|\bmov\s+\w+,|\breturn\b.*;",                       # kod satırı
    re.I | re.M)


def memory_guard(text: str) -> str | None:
    m = IOC.search(text)
    return f"IOC/kod taramasına takıldı ({m.group(0)!r})" if m else None
