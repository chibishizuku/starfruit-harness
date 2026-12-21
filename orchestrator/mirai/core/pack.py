"""Paket arayüzü. Paket = bir alanın araçları + kuralları + deterministik kontrolleri + doğrulayıcısı.

Çekirdek (core/agent.py) bir paketten sadece bunları ister; alanı bilmez. Yeni alan (dev, 3D, ...) eklemek
için çekirdeğe dokunulmaz: packs/<ad>/__init__.py'de Pack'ten türeyen bir sınıf yazılır.

Yumuşak / sert ayrımı (notlar: "yumuşak karar modelde, sert sınır kodda"):
  system_rules, context  -> modele yol gösterir (yumuşak)
  checks                 -> cevabı kodla kontrol eder, tutmuyorsa düzeltme turu açar (sert)
  verify                 -> cevaptan sonra iddia iddia etiketler (DOĞRULANDI / YANLIŞ / KAYNAKLI / TAHMİN)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..config import Compensations
from .tools import Tool, ToolContext


@dataclass
class Repair:
    """Bir kontrolün bulduğu sorun: modele <harness_check> olarak geri beslenir, kısa bir düzeltme turu açılır."""
    note: str                                   # Turn.notes'a giden kısa açıklama (log / eval raporu)
    event: str                                  # on_event için etiket
    message: str                                # modele giden metin (<harness_check> içine konur)
    steps: int = 3                              # düzeltme turunda en fazla kaç adım
    recheck: Callable[[str], str | None] | None = None  # düzeltmeden sonra hâlâ sorun varsa not döner


class Pack:
    name: str = ""

    def __init__(self, comp: Compensations):
        self.comp = comp
        self.state: dict = {}  # oturum boyunca saklanan paket durumu (ör. ön analiz: itiraz turunda da geçerli)

    def system_rules(self) -> str:
        """System prompt'a eklenen alan kuralları (her istekte aynı, prefix cache'ten gelir)."""
        return ""

    def tools(self) -> list[Tool]:
        return []

    def run_python_doc(self) -> str:
        """run_python açıklamasına eklenecek: sandbox'ta hazır olan kütüphaneler / yardımcılar."""
        return ""

    def skills_dir(self) -> Path | None:
        """Paketle gelen skill'ler (packs/<ad>/skills/*.md). Varsayılan: paket klasöründeki `skills/`."""
        import sys
        d = Path(sys.modules[type(self).__module__].__file__).parent / "skills"
        return d if d.exists() else None

    def sandbox_helpers(self) -> dict[str, Path]:
        """Sandbox'a konup import edilebilen yardımcı modüller (ad -> dosya)."""
        return {}

    def context(self, question: str, paste: str | None, ctx: ToolContext) -> list[str]:
        """Soruya eklenecek bloklar (ör. harness'ın kendisi çalıştırdığı ön analiz). ctx'i de ayarlayabilir
        (ör. örnekte geçen adresleri web_fetch'e kapatmak)."""
        return []

    def checks(self, question: str, ctx: ToolContext) -> list[Callable[[str], Repair | None]]:
        """Cevaptan sonra sırayla çalışan deterministik kontroller. Her biri güncel cevabı alır; `ctx` o sorudaki
        araç sonuçlarını (ctx.log) görmek için."""
        return []

    def compaction_hints(self) -> str:
        """Geçmiş özetlenirken bu alanda özetin MUTLAKA koruması gerekenler (özetleyici talimatına eklenir)."""
        return ""

    def memory_keywords(self, question: str, paste: str | None) -> list[str]:
        """Bellek için deterministik anahtar terimler (getirme sorgusuna ve yazılan nota eklenir). Sadece alanın
        bilinen terimleri: örneğe özgü adlar (IOC) buradan belleğe sızmamalı."""
        return []

    def memory_guard(self, text: str) -> str | None:
        """Return a short reason if this memory note must not be stored; None means allow.
        Default: no domain filter. The RE pack rejects indicators/code; other packs can add their own."""
        return None

    def note_prompt(self) -> str | None:
        """Lock-in sonrası tek satırlık bellek notunun talimatı (`{question}`, `{answer}`). None: çekirdeğin genel hâli."""
        return None

    def answer_hint(self) -> str:
        """Cevap dili ipucuna eklenecek biçim notu (ör. korunacak bir işaret)."""
        return ""

    def rewrite_hint(self) -> str:
        """Cevap başka dilde yeniden yazdırılırken korunacak biçim."""
        return ""

    def verify(self, llm, context: str, answer: str, files: dict[str, bytes], tool_text: str = "") -> list:
        """İddia doğrulayıcı (opsiyonel). Etiketli iddia listesi döner. tool_text: bu turdaki araç çıktıları."""
        return []

    def render_verification(self, claims: list) -> str:
        return ""


def load(name: str, comp: Compensations) -> Pack:
    if name == "re":
        from ..packs.re import REPack
        return REPack(comp)
    raise SystemExit(f"paket yok: {name} (var olanlar: re)")
