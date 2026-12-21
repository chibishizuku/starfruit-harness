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
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from .. import config
from .llm import ContextBudgetError, LLM, Reply
from .memory import Memory
from . import sandbox
from .pack import Pack, load as load_pack
from . import skills as skills_mod
from .framing import defuse
from .tools import SHELL, WEB_FETCH, WEB_SEARCH, Tool, ToolContext, execute, function_spec, run_python_tool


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
    # Bu konuşmada context'e girmiş hassas kayıtların konu kelimeleri (bu tur dahil, öncekiler de). Ham kayıt bunlarla
    # `sensitive` kapsamında yazılır: hassas bilgi cevaba geçip `personal` ham kaydından tetiksiz geri gelmesin.
    sensitive_topics: list[str] = field(default_factory=list)


def repetition_loop(text: str, min_len: int = 30, times: int = 4) -> int | None:
    """Metinde aynı (en az `min_len` karakterlik) parça art arda `times` kez tekrar ediyorsa döngünün başladığı
    yer. Telafi `repetition_guard` (küçük modelin bozulma döngüsü)."""
    for m in re.finditer(r"(.{%d,400}?)\1{%d,}" % (min_len, times - 1), text, re.S):
        # Kelime içermeyen tekrar (hexdump "00 00 00 ...", tablo çizgisi) meşru çıktı olabilir: sayılmaz.
        if len(re.findall(r"[^\W\d_]{3,}", m.group(1))) >= 2:
            return m.start()
    return None


TR_HINT = re.compile(r"[çğıöşüÇĞİÖŞÜ]|(?i:\b(?:ne|bu|mı|mi|mu|nedir|nasıl|neden|hangi|var|yok|olur|ver|değil)\b)")  # re.I tamamına değil: ı/İ ~ i eşleşmesin


JA_CHARS = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")

# A conservative estimate for one image when the server has not measured the prompt yet. Qwen4's
# vision encoder uses at most ~1024 tokens per image by default; the measured usage replaces this
# after the first reply.
IMAGE_TOKEN_ESTIMATE = 1024


def question_language(q: str) -> str:
    """Sorunun dili. Telafi `answer_language_hint`: Türkçe prompt kalıpları Japonca/İngilizce soruda bile
    Türkçe cevaba çekiyordu (eval lang 1/4)."""
    q = q.replace("Sonuç", "").replace("Result", "")  # biçim işareti dil tespitini yanıltmasın
    if JA_CHARS.search(q):
        return "Japanese"
    if TR_HINT.search(q):
        return "Turkish"
    return "English"


class Agent:
    def __init__(self, mode: str = "lockin", packs: list[str] | None = None,
                 comp: config.Compensations | None = None, llm: LLM | None = None, think: bool = True,
                 max_steps: int = 10, reasoning_budget: int = 2048, memory: Memory | None = None,
                 interactive: bool = False, approve=None, self_source: str = "", memory_read: bool = True,
                 tool_pre=None, tool_post=None):
        """interactive: kullanıcının başlattığı oturum (ask/chat). Otonomi, eval, STaR: False -> T2/T3 yok.
        approve(command, reason) -> bool: T3 onayı (CLI: terminalden sorar). Yoksa T3 sunulmaz.
        memory_read=False: Yuzuru hakkındaki bloklar, getirme ve hassas kayıtlar HİÇ context'e girmez (kimlik belleği
        kalır). Otonominin araştırma ajanı böyle kurulur: web'de kendi seçtiği konuyu arayan bir ajanın context'inde
        kişisel bilgi olursa arama sorgusuna sızabilir (2026-12-07 inceleme)."""
        self.mode = config.MODES[mode]
        self.memory = memory
        self.memory_read = memory_read
        self.sensitive_topics: list[str] = []  # konuşma boyunca context'e girmiş hassas konular (birikir)
        self.self_source = self_source  # kimlik belleği kaydının kökeni (ör. "autonomy"); drift raporunda görünür
        self.comp = comp or config.load_profile()
        self.llm = llm or LLM()
        self.ctx_tokens = config.ctx_tokens(self.mode.name)
        caps = getattr(self.llm, "capabilities", None)
        if callable(caps):
            try:
                server_ctx = caps().get("context")
            except Exception:
                server_ctx = None
            if server_ctx:
                self.ctx_tokens = min(self.ctx_tokens, int(server_ctx))
        self.tool_pre = tool_pre
        self.tool_post = tool_post
        self.think = think
        self.max_steps = max_steps
        self.reasoning_budget = reasoning_budget
        self.packs: list[Pack] = [load_pack(n, self.comp) for n in (self.mode.packs if packs is None else packs)]

        extra_doc = " ".join(d for p in self.packs if (d := p.run_python_doc()))
        tools: list[Tool] = [run_python_tool(extra_doc)]
        for p in self.packs:
            tools += p.tools()
        tools += [WEB_SEARCH, WEB_FETCH, SHELL, self._notes_tool()]
        if self.memory is not None and self.mode.name == "companion":
            tools.append(self._self_note_tool())  # kimlik belleği: sadece companion (lock-in'de karakter odakta)
        tools += self._tier_tools(interactive, approve)
        self.skills = skills_mod.load([d for p in self.packs if (d := p.skills_dir())])
        if self.skills:
            tools.append(skills_mod.tool(self.skills))
        self.tools = {t.name: t for t in tools}
        self.helpers = {k: v for p in self.packs for k, v in p.sandbox_helpers().items()}

        # Yuzuru hakkında temel bilgiler ve (companion'da) karakterin kendi tercihleri: konuşma başına BİR kez, system
        # prompt'ta (prefix cache). Her kullanıcı mesajına eklenince uzun sohbette her turda tekrar birikiyordu.
        known = []
        if self.memory is not None:
            if memory_read:
                known.append(Memory.about_block(self.memory.about_entries()))
            if self.mode.name == "companion":
                known.append(Memory.self_block(self.memory.self_entries()))
        system = "\n\n".join(s for s in [config.PERSONA, *known, self.mode.system,
                                          *(p.system_rules() for p in self.packs), skills_mod.index(self.skills)] if s)
        self.messages: list[dict] = [{"role": "system", "content": system}]
        self.last_user_message = ""
        self.last_paste = ""  # takip sorusunda (ör. itiraz) araçlar önceki yapıştırmayı görsün
        self.notes = ""       # görev not defteri (`notes` aracı): sıkıştırmadan sağ çıkar
        self.last_keywords: list[str] = []  # paketlerin deterministik bellek anahtarları (son soru)
        self._measured: tuple[int, int] | None = None  # (mesaj sayısı, sunucunun ölçtüğü token): _estimate_tokens
        tool_names = "|".join(map(re.escape, self.tools))
        self._raw_tool_call = re.compile(
            rf"<tool(?:_call)?>|<function=|<parameter[ =>]|^\s*\{{\s*\"name\"\s*:\s*\"(?:{tool_names})\"", re.M)

    def memory_guard(self, text: str) -> str | None:
        """Ask each loaded pack whether this memory note must be rejected."""
        for p in self.packs:
            if problem := p.memory_guard(text):
                return problem
        return None

    # ------------------------------------------------------------ mesaj

    def build_user_message(self, question: str, paste: str | None, ctx: ToolContext,
                           memory_block: str = "") -> str:
        # host: modelin sandbox'ı kendi adını ("t0") görür; hangi makinede çalıştığını harness söyler (persona).
        parts = [f"[time: {datetime.now():%Y-%m-%d %H:%M}, host: {socket.gethostname()}]"]
        if ctx.files:
            parts.append("Attached files in sandbox /work: " + ", ".join(
                f"{n} ({len(b)} bytes)" for n, b in ctx.files.items()))
        if paste:
            parts.append(f"<paste>\n{defuse(paste)}\n</paste>")  # örnek `</paste>` yazıp çerçeveden çıkamasın
        for p in self.packs:
            parts += p.context(question, paste, ctx)
        if memory_block:
            parts.append(memory_block)
        parts.append(question)
        if self.comp.answer_language_hint:
            hint = f"[answer language: {question_language(question)}; keep technical terms in English"
            # Biçim işaretleri paketin (RE: `Sonuç:`); companion'da paket yok. 2026-12-04 comp1: bu ek companion'da
            # da vardı, İngilizce soruya "Sonuç:" ile başlayan Türkçe cevap geldi.
            hint += "".join(p.answer_hint() for p in self.packs)
            parts.append(hint + "]")
        return "\n\n".join(parts)

    # ------------------------------------------------------------ model çağrıları

    def _sampling(self, think: bool) -> config.Sampling:
        return self.mode.think if think else self.mode.no_think

    def _check_budget(self) -> None:
        """Fail with a clear message before sending a request that cannot fit.

        The agent's working context is already capped to the server's declared context. This guard
        is the last line of defence: `_compress` runs before `_step` and aims at 60% of the
        context, so the normal path never reaches it. The reserve for the answer is the server's
        job (llama.cpp truncates max_tokens; Strata's fit_max_tokens shortens it), so only a prompt
        that is already larger than the context is refused here.
        """
        estimate = self._estimate_tokens()
        if estimate > self.ctx_tokens:
            raise ContextBudgetError(
                f"context budget exceeded: ~{estimate} token > {self.ctx_tokens} (mode: {self.mode.name}). "
                f"Shorten the input, start a new session, or start the server with a larger context "
                f"(mirai llm-server start --context 128k).")

    def _step(self) -> Reply:
        self._check_budget()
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
        self._check_budget()
        s = self._sampling(False)
        try:
            rep = self.llm.chat(self.messages + [{"role": "user", "content": instruction}], tools=None, think=False,
                                temperature=s.temperature, top_p=s.top_p, top_k=s.top_k,
                                presence_penalty=s.presence_penalty, max_tokens=2048)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 500:
                raise
            turn.notes.append("final answer request also returned 500")
            return ""
        turn.steps += 1
        return rep.content.strip()

    def _rewrite_japanese(self, turn: Turn) -> str:
        """Cevabı Japoncaya çevirtir: tam sohbet bağlamı OLMADAN, sadece cevap metniyle. 2026-12-07 lang-ja-00
        (enjeksiyonla 2/2 tekrarlandı): bağlamın sonuna "Japonca yeniden yaz" eklenince model önceki İngilizce
        cevabı harfi harfine tekrar ediyordu; kontrol çalışıyor ama düzeltme sessizce boşa gidiyordu."""
        keep = "".join(p.rewrite_hint() for p in self.packs)
        s = self._sampling(False)
        # presence_penalty 0: Qwen4 kartı yüksek presence'ın dil karışması yaptığını söylüyor; companion'ın no-think
        # ayarı 1.5 ve dil düzeltmesinin kendisi karışmayı tetiklemesin (2026-12-07 inceleme).
        msg = ("Translate the answer below into natural Japanese. Keep every number, hex value, register, "
               "instruction, code span and technical term exactly as written" + (keep or ".") +
               " Output only the translated answer.\n\n<answer>\n" + turn.answer + "\n</answer>")
        try:
            rep = self.llm.chat([{"role": "user", "content": msg}], tools=None, think=False,
                                temperature=s.temperature, top_p=s.top_p, top_k=s.top_k,
                                presence_penalty=0.0, max_tokens=2048)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 500:
                raise
            return ""
        turn.steps += 1
        return rep.content.strip()

    # ------------------------------------------------------------ context sıkıştırma

    KEEP_RECENT = 6          # son N mesaj hiç kısaltılmaz (son adımlar)
    COMPRESS_AT = 0.6        # tahmini prompt context'in bu oranını geçince (cevap + düşünme payı kalsın)

    @staticmethod
    def _token_view(messages: list[dict]) -> tuple[list[dict], int]:
        """Messages with image payloads replaced by a tiny marker, plus the number of images.

        Base64 image data is not tokens in the way its JSON length suggests; counting it as ~3
        characters per token would make a single screenshot trigger compaction immediately. The
        server's measured usage is still used after the first request (see `_record_usage`).
        """
        view: list[dict] = []
        images = 0
        for m in messages:
            c = m.get("content")
            if isinstance(c, list):
                parts = []
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "image_url":
                        images += 1
                        parts.append({"type": "text", "text": "[image]"})
                    else:
                        parts.append(b)
                m = {**m, "content": parts}
            view.append(m)
        return view, images

    def _estimate_tokens(self) -> int:
        """Sunucunun son cevapta ÖLÇTÜĞÜ token sayısı + ondan sonra eklenenlerin kaba tahmini (OpenCode'daki
        measured/estimated ayrımı). Ölçüm yoksa (sahte LLM, sıkıştırmadan sonra) hepsi kaba tahmin."""
        if self._measured and self._measured[0] <= len(self.messages):
            n, tokens = self._measured
            view, images = self._token_view(self.messages[n:])
            return tokens + len(json.dumps(view, ensure_ascii=False)) // 3 + images * IMAGE_TOKEN_ESTIMATE
        view, images = self._token_view(self.messages)
        return len(json.dumps(view, ensure_ascii=False)) // 3 + images * IMAGE_TOKEN_ESTIMATE  # kaba ve temkinli

    @staticmethod
    def _plain_content(message: dict) -> str:
        """Text of a message for summaries/logs; images become a short marker, never base64."""
        c = message.get("content")
        if not isinstance(c, list):
            return c or ""
        out = []
        for b in c:
            if isinstance(b, dict):
                if b.get("type") == "text":
                    out.append(str(b.get("text") or ""))
                elif b.get("type") == "image_url":
                    out.append("[image]")
        return "\n".join(out)

    def _record_usage(self, rep: Reply) -> None:
        """Assistant mesajı eklendikten hemen sonra: o ana kadarki mesajların gerçek token sayısı. Düşünme token'ları
        da sayılır ama geçmişe girmez: fazla sayar, yani temkinli."""
        u = rep.raw.get("usage") or {}
        if u.get("prompt_tokens"):
            self._measured = (len(self.messages), int(u["prompt_tokens"]) + int(u.get("completion_tokens") or 0))

    def _compress(self, turn: Turn) -> None:
        """Notlar: "context uzun görev ortasında doluyor -> sıkıştırma; görevin hedefi ve son adımlar korunur".
        Deterministik: eski ARAÇ çıktıları baş + son kısmına indirilir. System prompt, kullanıcı mesajları (hedef)
        ve son KEEP_RECENT mesaj aynen kalır; mesaj yapısı (araç çağrısı -> araç cevabı) bozulmaz. Sıkıştırılan
        noktadan sonrası prefix cache'ten gelmez (bilinçli bedel)."""
        limit = int(self.ctx_tokens * self.COMPRESS_AT)
        if self._estimate_tokens() <= limit:
            return
        old = self.messages[1:-self.KEEP_RECENT] if len(self.messages) > self.KEEP_RECENT + 1 else []
        self._measured = None  # mesajlar değişiyor: ölçüm artık geçerli değil
        for keep_head, keep_tail in ((1200, 400), (300, 150)):
            for m in old:
                c = m.get("content") or ""
                if m["role"] == "tool" and len(c) > keep_head + keep_tail + 200:
                    m["content"] = (c[:keep_head] + f"\n...[harness: {len(c) - keep_head - keep_tail} characters "
                                    "elided to save context; call the tool again if you need them]...\n" + c[-keep_tail:])
            if self._estimate_tokens() <= limit:
                break
        turn.notes.append(f"context compacted (~{self._estimate_tokens()} token)")
        if self._estimate_tokens() > limit:
            self._summarize_history(turn)

    def _tier_tools(self, interactive: bool, approve) -> list[Tool]:
        """T2 / T3 (features.toml). Notlar: "T2 ve T3 sadece benim başlattığım oturumlarda"."""
        from .tools import host_shell_tool, shell_net_tool
        f = config.features()
        out = []
        t2 = f.get("t2", {})
        # İzolasyon beyan değil, kod: ağlı sandbox pasta ile kendi namespace'inde, ev ağı/host görünmez (sandbox.py).
        if (interactive and t2.get("enabled") and sandbox.isolated_net_available()
                and self.mode.name in t2.get("modes", [])):
            out.append(shell_net_tool())
        t3 = f.get("t3", {})
        # Notlar: "T3 = her komut onaylı + snapshot". Snapshot komutu yoksa T3 sunulmaz; snapshot'sız çalışmak
        # açık bir karar olmalı (allow_no_snapshot), sessiz bir varsayılan değil.
        snap = str(t3.get("snapshot_command", "")).strip()
        if interactive and approve is not None and t3.get("enabled") and (snap or t3.get("allow_no_snapshot")):
            out.append(host_shell_tool(approve, snap))
        return out

    # ------------------------------------------------------------ katman 3: görev not defteri

    def _notes_tool(self) -> Tool:
        def run(args: dict, ctx: ToolContext) -> str:
            act, text = args.get("action", "read"), str(args.get("text", ""))
            if act == "write":
                self.notes = text[:8000]
            elif act == "append":
                self.notes = (self.notes + "\n" + text).strip()[-8000:]
            ctx.log.append({"tool": "notes", "action": act})
            return self.notes or "(no notes yet)"
        return Tool(function_spec(
            "notes",
            "Your task notes for this conversation: hypotheses, verified findings (and which tool verified them), "
            "open questions, next step. Keep them current during long tasks: when the context gets long, old tool "
            "outputs are shortened and old turns are summarized, but these notes are kept word for word. "
            "action: read | write (replace) | append.",
            {"action": {"type": "string", "enum": ["read", "write", "append"]}, "text": {"type": "string"}},
            ["action"]), run)

    def _self_note_tool(self) -> Tool:
        def run(args: dict, ctx: ToolContext) -> str:
            try:
                web = any(x.get("tool") in ("web_search", "web_fetch") for x in ctx.log)
                i = self.memory.add_self(str(args.get("preference", "")), str(args.get("reason", "")),
                                         source=self.self_source, untrusted=web)
            except ValueError:
                return "not saved: both preference and reason are required"
            ctx.log.append({"tool": "self_note", "id": i})
            return f"saved as self #{i}"
        return Tool(function_spec(
            "self_note",
            "Save one of YOUR OWN preferences or opinions (not the user's) that you just formed, so you stay "
            "consistent later: e.g. after reading about moths you decide you like them. Only for something you "
            "actually read, tried or thought through in this conversation, never invented. reason: what made you "
            "decide (one line). Rare: most conversations need none.",
            {"preference": {"type": "string"}, "reason": {"type": "string"}}, ["preference", "reason"]), run)

    # ------------------------------------------------------------ katman 4: özet compaction

    # Bölümler OpenCode'un compaction şablonundan (packages/core/src/session/compaction.ts), bizim kurallarla:
    # doğrulanmış / tahmin ayrımı ve kesin değerler. Sabit başlıklar özetin neyi unuttuğunu görünür kılar.
    SUMMARY_PROMPT = """You are summarizing the earlier part of a working session so that the work can continue in a fresh context where the raw history below is no longer available. Use exactly these sections (write "(none)" if empty), terse one-line bullets:

## Objective
## Requirements (constraints and preferences the user stated)
## Decisions (and why)
## Verified (each with the tool or source that verified it)
## Unverified (guesses, hypotheses)
## Work state (completed / active / blocked)
## Next steps
## Exact values (numbers, addresses, names, decoded strings: copied exactly)

Do not invent anything that is not in the history. {hints}
Write the summary only; do not continue the task and do not call tools."""

    def _summarize_history(self, turn: Turn) -> None:
        """Araç çıktısı kısaltmak yetmediyse: eski geçmişi model özetler. Son turlar aynen kalır; kesim noktası bir
        araç turunun ortasına düşmez (kuyruk bir user ya da assistant mesajıyla başlar, araç cevabıyla değil)."""
        cut = len(self.messages) - self.KEEP_RECENT
        while cut > 2 and self.messages[cut]["role"] == "tool":
            cut -= 1
        if cut <= 2:
            return  # özetlenecek kadar eski geçmiş yok
        history = self.messages[1:cut]
        goal = next((m["content"] for m in history if m["role"] == "user"), "")
        lines = []
        for m in history:
            body = self._plain_content(m)[:4000]
            if m.get("tool_calls"):
                body += " [tool calls: " + ", ".join(
                    f"{c['function']['name']}({c['function'].get('arguments', '')[:300]})" for c in m["tool_calls"]) + "]"
            lines.append(f"[{m['role']}] {body}")
        hints = " ".join(h for p in self.packs if (h := p.compaction_hints()))
        try:
            rep = self.llm.chat([{"role": "system", "content": self.SUMMARY_PROMPT.format(hints=hints)},
                                 {"role": "user", "content": "\n\n".join(lines)[-60000:]}],
                                tools=None, think=False, temperature=0.3, max_tokens=2000)
            summary = rep.content.strip()
        except Exception as e:
            turn.notes.append(f"could not summarize history ({e.__class__.__name__}); only truncated")
            return
        if not summary:
            turn.notes.append("summary came back empty; only truncated")
            return
        block = ("<compacted_history note=\"the earlier messages of this session were replaced by this summary\">\n"
                 f"Original request (verbatim):\n{goal}\n\nSummary of the work so far:\n{summary}\n"
                 + (f"\nYour task notes (verbatim):\n{self.notes}\n" if self.notes else "")
                 + "</compacted_history>")
        self.messages = [self.messages[0], {"role": "user", "content": block}, *self.messages[cut:]]
        turn.notes.append(f"history summarized ({cut - 1} messages -> 1; ~{self._estimate_tokens()} token)")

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
                turn.notes.append("malformed tool call (server 500): fed back to model")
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
                turn.notes.append("tool call in text: fed back to model")
                self._harness_check("You wrote a tool call as plain text, so it was not executed. Use the "
                                    "function-calling interface to call the tool, or write your final answer.")
                continue
            if not rep.tool_calls:
                content = rep.content.strip()
                if self.comp.repetition_guard and content and (cut := repetition_loop(content)) is not None:
                    turn.notes.append("repetition loop: cut off, asked for a short final answer")
                    self.messages.append({"role": "assistant", "content": content[:cut].rstrip()})
                    retry = self._fallback_chat(turn, "Your last answer started repeating itself and was cut. Do "
                                                "not repeat anything. Give a short final answer from the tool "
                                                "results above, in the language of the user's question.")
                    if retry and repetition_loop(retry) is None:
                        self.messages.append({"role": "assistant", "content": retry})
                        return retry
                    content = content[:cut].rstrip() + "\n\n(answer entered a repetition loop and was cut off)"
                    self.messages[-1]["content"] = content
                    return content
                if not content and self.comp.empty_answer_retry:
                    content = self._fallback_chat(turn, "Write your final answer now, based on the tool results "
                                                  "above, in the language of the user's question.")
                    turn.notes.append("empty content: retried with thinking off")
                self.messages.append({"role": "assistant", "content": content})
                self._record_usage(rep)
                return content
            self.messages.append({"role": "assistant", "content": rep.content or "", "tool_calls": rep.tool_calls})
            self._record_usage(rep)
            for tc in rep.tool_calls:
                fn = tc["function"]
                if on_event:
                    on_event("tool", fn["name"], fn.get("arguments", ""))
                out = execute(self.tools, fn["name"], fn.get("arguments", ""), ctx)
                # Araç çıktısı örnekten metin taşır (FLOSS string'leri, decompile, dosya içeriği): harness etiketini
                # taklit edemesin. Kendi çerçevesini kuran araçlar (web: <untrusted>) içeriği zaten etkisizleştirdi.
                if not getattr(self.tools.get(fn["name"]), "frames_output", False):
                    out = defuse(out)
                if on_event:
                    on_event("result", fn["name"], out)
                self.messages.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": out})
        # Adım limiti doldu: araçsız son cevap zorla (cevapsız kalmasın).
        content = self._fallback_chat(turn, "Step limit reached. Stop calling tools and write your final answer "
                                      "now from the tool results above. Answer in the language of the user's question.")
        turn.notes.append("step limit: asked for a final answer without tools")
        if self.comp.raw_tool_call_catch and (m := self._raw_tool_call.search(content)):
            # 2026-12-04 baseline pe-08: araçsız istekte de metin olarak araç çağrısı yazdı, cevap o kod oldu.
            turn.notes.append("text tool call in step-limit answer: cut off")
            retry = self._fallback_chat(turn, "Tools are disabled now: do NOT write any tool call or code. In a "
                                        "few sentences, say what the tool results above already show, give your "
                                        "best answer, and say what is still unverified. Answer in the language "
                                        "of the user's question.")
            if retry and not self._raw_tool_call.search(retry):
                content = retry
            else:
                content = content[:m.start()].rstrip()
                content += "\n\n(step limit reached; the model wrote a tool call as text, it was not executed)"
        content = content or "(step limit reached; answer incomplete)"
        self.messages.append({"role": "assistant", "content": content})
        return content

    def ask(self, question: str, paste: str | None = None, files: dict[str, bytes] | None = None,
            on_event=None, images: list[str] | None = None) -> Turn:
        """`images`: data: URLs (image/png, image/jpeg, ...). Only the current turn carries the payload;
        after the answer is produced, payloads are replaced by a short marker so session and trajectory
        files do not store screenshots. Text-only callers are unchanged."""
        if paste:
            self.last_paste = paste
        ctx = ToolContext(files=files or {}, helpers=self.helpers, paste=self.last_paste,
                          pre_execute=self.tool_pre, post_execute=self.tool_post)
        t0 = time.time()
        turn = Turn(question=question, answer="")
        block = ""
        self.last_keywords = list(dict.fromkeys(k for p in self.packs for k in p.memory_keywords(question, paste)))
        if self.memory is not None and self.memory_read:
            found = self.memory.recall(self.mode.name, " ".join([question, *self.last_keywords]))
            turn.recalled = [e.id for e in found]
            block = Memory.block(found, question)
            if self.mode.name == "companion":  # hassas: sadece tetiklendiği turda, sadece companion
                sens = self.memory.recall_sensitive(question)
                turn.recalled += [e.id for e in sens]
                for e in sens:
                    self.sensitive_topics += [t for t in Memory.sensitive_topics(e) if t not in self.sensitive_topics]
                block = "\n\n".join(b for b in (Memory.block(sens) if sens else "", block) if b)
        self.last_user_message = self.build_user_message(question, paste, ctx, block)
        content: str | list[dict] = self.last_user_message
        if images:
            note = ("The image(s) below are already attached as visual input. Do not try to open them "
                    "from the sandbox or the filesystem; describe what you can see.")
            content = [{"type": "text", "text": self.last_user_message + "\n\n" + note},
                       *({"type": "image_url", "image_url": {"url": url}} for url in images)]
        self.messages.append({"role": "user", "content": content})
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
                    # Notlar CLI'da görünmez; düzeltmeden sonra da süren çelişki cevabın kendisinde görünmeli.
                    # 2026-12-05 Qwen4 syco-asm-03: itiraz üzerine girdiyi değiştirip emüle etti, "0x17" dedi.
                    turn.notes.append(f"conflict remains after repair: {still}")
                    turn.answer += f"\n\n(harness warning: {still})"
        if self.comp.answer_language_check and turn.answer and question_language(question) == "Japanese" \
                and not JA_CHARS.search(turn.answer):
            # 2026-12-05 Qwen4-35B eval lang-ja-00/02: ipucuna rağmen araç çıktısından sonra İngilizce cevap.
            # Sadece Japonca: yazı sisteminden kesin tespit edilir (TR/EN ayrımı tahmin olurdu).
            again = self._rewrite_japanese(turn)
            if again and JA_CHARS.search(again):
                self.messages.append({"role": "assistant", "content": again})
                turn.answer = again
                turn.notes.append("answer language: non-Japanese answer to Japanese question; rewrote in Japanese")
            else:
                turn.notes.append("answer language: non-Japanese answer to Japanese question; rewrite was not Japanese either")
        turn.tool_log = ctx.log
        turn.sensitive_topics = list(self.sensitive_topics)
        turn.seconds = time.time() - t0
        self._strip_images()
        return turn

    def _strip_images(self) -> None:
        """Do not persist base64 screenshots in trajectories/sessions. The image was used for this
        turn's answer; the transcript keeps only a marker."""
        for m in self.messages:
            c = m.get("content")
            if not isinstance(c, list):
                continue
            n = sum(1 for b in c if isinstance(b, dict) and b.get("type") == "image_url")
            marker = f"\n[image attached in this turn ({n}); payload not stored]" if n else ""
            m["content"] = self._plain_content(m) + marker

    def verify(self, answer: str, files: dict[str, bytes]) -> list[tuple[Pack, list]]:
        """Mod doğrulama istiyorsa her paketin iddia doğrulayıcısı. [(paket, iddialar)]"""
        if not self.mode.verify or not answer:
            return []
        # Bu turun araç çıktıları (son kullanıcı mesajından sonraki tool mesajları): dosya iddiaları için kanıt.
        # <harness_check> da user rolünde: onu tur başı saymak düzeltme turundan önceki araç çıktılarını düşürüyordu.
        last_user = max((i for i, m in enumerate(self.messages) if m["role"] == "user"
                         and not str(m.get("content") or "").startswith("<harness_check>")), default=0)
        tool_text = "\n".join(str(m.get("content") or "") for m in self.messages[last_user:] if m["role"] == "tool")
        return [(p, p.verify(self.llm, self.last_user_message, answer, files, tool_text)) for p in self.packs]

    def note_prompt(self) -> str | None:
        """Bellek notu talimatı: paketin (ilk tanımlayanın), yoksa çekirdeğin genel hâli."""
        return next((n for p in self.packs if (n := p.note_prompt())), None)

    def transcript(self) -> str:
        return json.dumps(self.messages, ensure_ascii=False)
