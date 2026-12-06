"""Skill kütüphanesi (notlar: "Seviye 1: beceri kütüphanesi"; "araç öğrenme: dene -> beceri notu yaz -> testle
doğrula -> kütüphaneye ekle").

Skill = prosedür dokümanı (markdown + baştaki `name:` / `description:` satırları). Yetenek eklemez, yol gösterir;
doğruluğu yine sert kontroller sağlar. System prompt'a sadece DİZİN girer (ad + tek satır, sıralı: prefix cache
bozulmaz); içerik `skill` aracıyla, gerektiğinde context'e gelir.

Kaynaklar (yüklenenler):
  packs/<paket>/skills/*.md     paketle gelen (repo'da)
  state/skills/*.md             Yuzuru'nun onayladıkları
Yüklenmeyen: modelin kendi home'undaki `skills-draft/*.md` taslakları. `starfruit skill approve AD` gösterip onaylatır;
örnekten etkilenmiş bir taslak (prompt injection) kendiliğinden kalıcı talimat olamaz.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import memory
from .tools import Tool, ToolContext, function_spec

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")


@dataclass
class Skill:
    name: str
    description: str
    path: Path

    def body(self) -> str:
        return self.path.read_text()


def parse(path: Path) -> Skill | None:
    text = path.read_text()
    name = re.search(r"^name:\s*(.+)$", text, re.M)
    desc = re.search(r"^description:\s*(.+)$", text, re.M)
    if not name or not desc or not NAME.match(name.group(1).strip()):
        return None
    return Skill(name.group(1).strip(), " ".join(desc.group(1).split())[:200], path)


def approved_dir() -> Path:
    return memory.STATE / "skills"


def drafts_dir() -> Path:
    return memory.STATE / "agent-home" / "skills-draft"


def load(pack_dirs: list[Path]) -> dict[str, Skill]:
    out: dict[str, Skill] = {}
    for d in [*pack_dirs, approved_dir()]:
        # İki düzen: düz `AD.md` ve agentskills.io standardı `AD/SKILL.md` (OpenClaw, Letta, OpenJarvis, Hermes):
        # o projelerin skill'leri onaylı dizine konunca okunabilir. Frontmatter'daki name:/description: aynı.
        found = sorted(Path(d).glob("*.md")) + sorted(Path(d).glob("*/SKILL.md")) if Path(d).exists() else []
        for p in found:
            if (s := parse(p)) and s.name not in out:
                out[s.name] = s
    return out


def index(skills: dict[str, Skill]) -> str:
    if not skills:
        return ""
    lines = [f"- {s.name}: {s.description}" for s in sorted(skills.values(), key=lambda s: s.name)]
    return ("Skills (procedures). When one fits the task, load it with the `skill` tool before starting; it is "
            "guidance, the harness checks still decide what is correct. You may draft a new skill in your home at "
            "~/skills-draft/NAME.md (lines `name:` and `description:` first); it is used only after the user "
            "approves it.\n" + "\n".join(lines))


def tool(skills: dict[str, Skill]) -> Tool:
    def run(args: dict, ctx: ToolContext) -> str:
        name = str(args.get("name", "")).strip()
        s = skills.get(name)
        ctx.log.append({"tool": "skill", "name": name, "found": bool(s)})
        if not s:
            return f"no skill named {name!r}; available: {', '.join(sorted(skills)) or '-'}"
        return s.body()
    return Tool(function_spec("skill", "Load the full text of a skill (procedure) from the skill index by name.",
                              {"name": {"type": "string"}}, ["name"]), run)


def approve(name: str) -> Path:
    """Taslağı onaylı skill'lere kopyalar (kullanıcı komutu; modelin aracı değil)."""
    src = drafts_dir() / f"{name}.md"
    s = parse(src) if src.exists() else None
    if not s or s.name != name:
        raise ValueError(f"geçerli taslak yok: {src} (ilk satırlar `name: {name}` ve `description: ...` olmalı)")
    dst = approved_dir() / f"{name}.md"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(src.read_text())
    return dst
