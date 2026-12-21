"""Veri / talimat ayrımının metin tarafı: harness'ın kendi etiketleri veri içinde taklit edilemesin.

Model veriyi (`<paste>`, web sayfası, araç çıktısı) harness'ın etiketleriyle ayrılmış görüyor. Verinin içinde
`</untrusted>` ya da `<harness_check>` yazıyorsa çerçeveden "çıkıp" harness'ın sesiyle konuşabilir (prompt injection).
Çözüm: veri içindeki bu etiketlerin `<` işareti görünür ama etiket olmayan bir karaktere (‹) çevrilir. Metin okunur
kalır; sadece etiket olarak algılanmaz.
"""
from __future__ import annotations

import re

# Harness'ın modele ürettiği etiketler (agent, memory, packs). Yenisi eklenirse buraya.
TAGS = ("untrusted", "paste", "harness_check", "preanalysis", "memory", "about_user", "self", "compacted_history")
_TAG = re.compile(r"<(\s*/?\s*(?:%s)\b)" % "|".join(TAGS), re.I)


def defuse(text: str) -> str:
    """Veri içindeki harness etiketlerini etkisizleştirir: `</untrusted>` -> `‹/untrusted>`."""
    return _TAG.sub(r"‹\1", text or "")


def attr(value: str, limit: int = 200) -> str:
    """Etiket özniteliğine konacak değer (URL, başlık, sorgu): tırnak ve satır sonu öznitelikten taşmasın."""
    v = " ".join(str(value or "").split())[:limit]
    return defuse(v).replace('"', "&quot;").replace(">", "&gt;")
