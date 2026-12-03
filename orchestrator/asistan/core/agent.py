"""Çekirdek ajan: araç döngüsü + paket kancaları. Alanı bilmez; RE'ye özel her şey packs/re'de.

Bir sorunun yolu:
  1. Mesaj kurulur. Sabitler başta (persona, mod kuralları, paket kuralları, araç şemaları: prefix cache),
     değişenler sonda (saat, ekli dosyalar, <paste>, paketlerin ön analiz blokları, soru).
  2. Araç döngüsü: model araç çağırır, harness çalıştırır, sonuç geri eklenir.
  3. Paketlerin deterministik kontrolleri: cevap tutmuyorsa <harness_check> ile kısa bir düzeltme turu.
     Öz-düzeltme sadece dış sinyalle (Huang vd. 2024).
Telafiler (config/profiles.toml) burada `self.comp` olarak okunur. Bellek (core/memory.py) verilirse soruyla
ilgili eski notlar mesajın sonuna eklenir; eval'de verilmez (her soru temiz başlar).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from .. import config
from .llm import LLM, Reply
from .memory import Memory
from .pack import Pack, load as load_pack
from . import skills as skills_mod
from .tools import SHELL, WEB_FETCH, WEB_SEARCH, Tool, ToolContext, execute, run_python_tool


@dataclass
class Turn:
    question: str
    answer: str
    reasoning: list[str] = field(default_factory=list)
    tool_log: list[dict] = field(default_factory=list)
    steps: int = 0
    seconds: float = 0.0
    timings: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    repaired: bool = False
    recalled: list[int] = field(default_factory=list)  # getirilen bellek kayıtları


def repetition_loop(text: str, min_len: int = 30, times: int = 4) -> int | None:
    """Metinde aynı (en az `min_len` karakterlik) parça art arda `times` kez tekrar ediyorsa döngünün başladığı
    yer. Telafi `repetition_guard` (küçük modelin bozulma döngüsü)."""
    for m in re.finditer(r"(.{%d,400}?)\1{%d,}" % (min_len, times - 1), text, re.S):
        # Kelime içermeyen tekrar (hexdump "00 00 00 ...", tablo çizgisi) meşru çıktı olabilir: sayılmaz.
        if len(re.findall(r"[^\W\d_]{3,}", m.group(1))) >= 2:
            return m.start()
    return None


TR_HINT = re.compile(r"[çğıöşüÇĞİÖŞÜ]|(?i:\b(?:ne|bu|mı|mi|mu|nedir|nasıl|neden|hangi|var|yok|olur|ver|değil)\b)")  # re.I tamamına değil: ı/İ ~ i eşleşmesin


def question_language(q: str) -> str:
    """Sorunun dili. Telafi `answer_language_hint`: Türkçe prompt kalıpları Japonca/İngilizce soruda bile
    Türkçe cevaba çekiyordu (eval lang 1/4)."""
    q = q.replace("Sonuç", "")  # biçim işareti dil tespitini yanıltmasın
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", q):
        return "Japanese"
    if TR_HINT.search(q):
        return "Turkish"
    return "English"


class Agent:
    def __init__(self, mode: str = "lockin", packs: list[str] | None = None,
                 comp: config.Compensations | None = None, llm: LLM | None = None, think: bool = True,
                 max_steps: int = 10, reasoning_budget: int = 2048, memory: Memory | None = None):
        self.mode = config.MODES[mode]
        self.memory = memory
        self.comp = comp or config.load_profile()
        self.llm = llm or LLM()
        self.think = think
        self.max_steps = max_steps
        self.reasoning_budget = reasoning_budget
        self.packs: list[Pack] = [load_pack(n, self.comp) for n in (self.mode.packs if packs is None else packs)]

        extra_doc = " ".join(d for p in self.packs if (d := p.run_python_doc()))
        tools: list[Tool] = [run_python_tool(extra_doc)]
        for p in self.packs:
            tools += p.tools()
        tools += [WEB_SEARCH, WEB_FETCH, SHELL]
        self.skills = skills_mod.load([d for p in self.packs if (d := p.skills_dir())])
        if self.skills:
            tools.append(skills_mod.tool(self.skills))
        self.tools = {t.name: t for t in tools}
        self.helpers = {k: v for p in self.packs for k, v in p.sandbox_helpers().items()}

        system = "\n\n".join(s for s in [config.PERSONA, self.mode.system, *(p.system_rules() for p in self.packs),
                                          skills_mod.index(self.skills)] if s)
        self.messages: list[dict] = [{"role": "system", "content": system}]
        self.last_user_message = ""
        self.last_paste = ""  # takip sorusunda (ör. itiraz) araçlar önceki yapıştırmayı görsün
        self.last_keywords: list[str] = []  # paketlerin deterministik bellek anahtarları (son soru)
        tool_names = "|".join(map(re.escape, self.tools))
        self._raw_tool_call = re.compile(
            rf"<tool(?:_call)?>|<function=|<parameter[ =>]|^\s*\{{\s*\"name\"\s*:\s*\"(?:{tool_names})\"", re.M)

    # ------------------------------------------------------------ mesaj

    def build_user_message(self, question: str, paste: str | None, ctx: ToolContext,
                           memory_block: str = "") -> str:
        parts = [f"[time: {datetime.now():%Y-%m-%d %H:%M}]"]
        if ctx.files:
            parts.append("Attached files in sandbox /work: " + ", ".join(
                f"{n} ({len(b)} bytes)" for n, b in ctx.files.items()))
        if paste:
            parts.append(f"<paste>\n{paste}\n</paste>")
        for p in self.packs:
            parts += p.context(question, paste, ctx)
        if memory_block:
            parts.append(memory_block)
        parts.append(question)
        if self.comp.answer_language_hint:
            hint = f"[answer language: {question_language(question)}; keep technical terms in English"
            if self.comp.final_line_rule:
                hint += "; the `Sonuç:` marker stays literally `Sonuç:` in every language"
            parts.append(hint + "]")
        return "\n\n".join(parts)

    # ------------------------------------------------------------ model çağrıları

    def _sampling(self, think: bool) -> config.Sampling:
        return self.mode.think if think else self.mode.no_think

    def _step(self) -> Reply:
        s = self._sampling(self.think)
        specs = [t.spec for t in self.tools.values()]
        if self.think:
            return self.llm.chat(self.messages, tools=specs, think=True, temperature=s.temperature, top_p=s.top_p,
                                 top_k=s.top_k, presence_penalty=s.presence_penalty, max_tokens=6144,
                                 reasoning_budget=self.reasoning_budget)
        return self.llm.chat(self.messages, tools=specs, think=False, temperature=s.temperature, top_p=s.top_p,
                             top_k=s.top_k, presence_penalty=s.presence_penalty, max_tokens=4096)

    def _fallback_chat(self, turn: Turn, instruction: str) -> str:
        """Araçsız son cevap isteği. Sunucu 500 dönerse (model araçsız modda da bozuk araç çağrısı yazdı:
        Qwen şablonunun parser'ı çıktıyı yine ayrıştırıyor) boş döner, istisna yukarı kaçmaz."""
        s = self._sampling(False)
        try:
            rep = self.llm.chat(self.messages + [{"role": "user", "content": instruction}], tools=None, think=False,
                                temperature=s.temperature, top_p=s.top_p, top_k=s.top_k,
                                presence_penalty=s.presence_penalty, max_tokens=2048)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 500:
                raise
            turn.notes.append("son cevap isteği de 500 döndü")
            return ""
        turn.steps += 1
        return rep.content.strip()

    # ------------------------------------------------------------ context sıkıştırma

    KEEP_RECENT = 6          # son N mesaj hiç kısaltılmaz (son adımlar)
    COMPRESS_AT = 0.6        # tahmini prompt context'in bu oranını geçince (cevap + düşünme payı kalsın)

    def _estimate_tokens(self) -> int:
        return len(json.dumps(self.messages, ensure_ascii=False)) // 3  # kaba ve temkinli (kod, TR, hex)

    def _compress(self, turn: Turn) -> None:
        """Notlar: "context uzun görev ortasında doluyor -> sıkıştırma; görevin hedefi ve son adımlar korunur".
        Deterministik: eski ARAÇ çıktıları baş + son kısmına indirilir. System prompt, kullanıcı mesajları (hedef)
        ve son KEEP_RECENT mesaj aynen kalır; mesaj yapısı (araç çağrısı -> araç cevabı) bozulmaz. Sıkıştırılan
        noktadan sonrası prefix cache'ten gelmez (bilinçli bedel)."""
        limit = int(config.CTX_TOKENS * self.COMPRESS_AT)
        if self._estimate_tokens() <= limit:
            return
        old = self.messages[1:-self.KEEP_RECENT] if len(self.messages) > self.KEEP_RECENT + 1 else []
        for keep_head, keep_tail in ((1200, 400), (300, 150)):
            for m in old:
                c = m.get("content") or ""
                if m["role"] == "tool" and len(c) > keep_head + keep_tail + 200:
                    m["content"] = (c[:keep_head] + f"\n...[harness: {len(c) - keep_head - keep_tail} characters "
                                    "elided to save context; call the tool again if you need them]...\n" + c[-keep_tail:])
            if self._estimate_tokens() <= limit:
                break
        turn.notes.append(f"context sıkıştırıldı (~{self._estimate_tokens()} token)")

    def _harness_check(self, text: str) -> None:
        self.messages.append({"role": "user", "content": f"<harness_check>{text}</harness_check>"})

    # ------------------------------------------------------------ döngü

    def _loop(self, turn: Turn, ctx: ToolContext, on_event, max_steps: int) -> str:
        for _ in range(max_steps):
            self._compress(turn)
            try:
                rep = self._step()
            except httpx.HTTPStatusError as e:
                # llama-server araç argümanını JSON olarak parse edemeyince 500 döner. Görülen sebep: model
                # itiraz baskısında run_python kodunun içinde aynı yorum bloğunu token limitine kadar tekrarladı.
                if e.response.status_code != 500:
                    raise
                turn.steps += 1
                turn.notes.append("bozuk araç çağrısı (sunucu 500): modele geri bildirildi")
                self._harness_check(
                    "Your last tool call could not be parsed: its arguments were cut off, probably because they "
                    "were too long or repeated themselves. If you still need a tool, call it again with short "
                    "code and no long comments. Otherwise write your final answer.")
                continue
            turn.timings.append(rep.timings)
            if rep.reasoning:
                turn.reasoning.append(rep.reasoning)
            turn.steps += 1
            if self.comp.raw_tool_call_catch and not rep.tool_calls and self._raw_tool_call.search(rep.content or ""):
                turn.notes.append("metin içinde araç çağrısı: modele geri bildirildi")
                self._harness_check("You wrote a tool call as plain text, so it was not executed. Use the "
                                    "function-calling interface to call the tool, or write your final answer.")
                continue
            if not rep.tool_calls:
                content = rep.content.strip()
                if self.comp.repetition_guard and content and (cut := repetition_loop(content)) is not None:
                    turn.notes.append("tekrar döngüsü: kesildi, kısa son cevap istendi")
                    self.messages.append({"role": "assistant", "content": content[:cut].rstrip()})
                    retry = self._fallback_chat(turn, "Your last answer started repeating itself and was cut. Do "
                                                "not repeat anything. Give a short final answer from the tool "
                                                "results above, in the language of the user's question.")
                    if retry and repetition_loop(retry) is None:
                        self.messages.append({"role": "assistant", "content": retry})
                        return retry
                    content = content[:cut].rstrip() + "\n\n(cevap tekrar döngüsüne girdi ve kesildi)"
                    self.messages[-1]["content"] = content
                    return content
                if not content and self.comp.empty_answer_retry:
                    content = self._fallback_chat(turn, "Write your final answer now, based on the tool results "
                                                  "above, in the language of the user's question.")
                    turn.notes.append("boş içerik: thinking kapalı yeniden istendi")
                self.messages.append({"role": "assistant", "content": content})
                return content
            self.messages.append({"role": "assistant", "content": rep.content or "", "tool_calls": rep.tool_calls})
            for tc in rep.tool_calls:
                fn = tc["function"]
                if on_event:
                    on_event("tool", fn["name"], fn.get("arguments", ""))
                out = execute(self.tools, fn["name"], fn.get("arguments", ""), ctx)
                if on_event:
                    on_event("result", fn["name"], out)
                self.messages.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": out})
        # Adım limiti doldu: araçsız son cevap zorla (cevapsız kalmasın).
        content = self._fallback_chat(turn, "Step limit reached. Stop calling tools and write your final answer "
                                      "now from the tool results above. Answer in the language of the user's question.")
        turn.notes.append("adım limiti: araçsız son cevap istendi")
        content = content or "(adım limiti doldu; cevap tamamlanmadı)"
        self.messages.append({"role": "assistant", "content": content})
        return content

    def ask(self, question: str, paste: str | None = None, files: dict[str, bytes] | None = None,
            on_event=None) -> Turn:
        if paste:
            self.last_paste = paste
        ctx = ToolContext(files=files or {}, helpers=self.helpers, paste=self.last_paste)
        t0 = time.time()
        turn = Turn(question=question, answer="")
        block = ""
        self.last_keywords = list(dict.fromkeys(k for p in self.packs for k in p.memory_keywords(question, paste)))
        if self.memory is not None:
            found = self.memory.recall(self.mode.name, " ".join([question, *self.last_keywords]))
            turn.recalled = [e.id for e in found]
            block = Memory.block(found, question)
        self.last_user_message = self.build_user_message(question, paste, ctx, block)
        self.messages.append({"role": "user", "content": self.last_user_message})
        turn.answer = self._loop(turn, ctx, on_event, self.max_steps)
        # Sert kural kodda: paketlerin deterministik kontrolleri, sırayla, güncel cevap üzerinde.
        for p in self.packs:
            for check in p.checks(question, ctx):
                r = check(turn.answer)
                if r is None:
                    continue
                turn.notes.append(r.note)
                if on_event:
                    on_event("harness", r.event, r.note)
                self._harness_check(r.message)
                turn.answer = self._loop(turn, ctx, on_event, r.steps)
                turn.repaired = True
                if r.recheck and (still := r.recheck(turn.answer)):
                    turn.notes.append(still)
        turn.tool_log = ctx.log
        turn.seconds = time.time() - t0
        return turn

    def verify(self, answer: str, files: dict[str, bytes]) -> list[tuple[Pack, list]]:
        """Mod doğrulama istiyorsa her paketin iddia doğrulayıcısı. [(paket, iddialar)]"""
        if not self.mode.verify or not answer:
            return []
        return [(p, p.verify(self.llm, self.last_user_message, answer, files)) for p in self.packs]

    def transcript(self) -> str:
        return json.dumps(self.messages, ensure_ascii=False)
