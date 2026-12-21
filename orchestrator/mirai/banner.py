"""Small terminal header for `mirai chat`: version, model, path, resources, mascot.

The mascot is the project's own `mascot.svg` (a 20x16 pixel axolotl). It is parsed at runtime and
rendered with true-colour half blocks, so no image library is required. The header is only printed
by an interactive chat; piped input and eval runs keep their plain output.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

from . import __version__, config

RESET = "\x1b[0m"
BOLD = "\x1b[1m"


def _rgb(value: str) -> tuple[int, int, int] | None:
    value = value.strip()
    if len(value) == 4 and value.startswith("#"):
        value = "#" + "".join(c * 2 for c in value[1:])
    if len(value) != 7 or not value.startswith("#"):
        return None
    try:
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
    except ValueError:
        return None


def _fg(value: str) -> str:
    rgb = _rgb(value)
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m" if rgb else ""


def _bg(value: str) -> str:
    rgb = _rgb(value)
    return f"\x1b[48;2;{rgb[0]};{rgb[1]};{rgb[2]}m" if rgb else ""


def _mascot_grid() -> list[list[str | None]]:
    candidates = [config.REPO / "mascot.svg", Path(__file__).parent / "assets" / "mascot.svg"]
    for path in candidates:
        if not path.exists():
            continue
        try:
            root = ET.parse(path).getroot()
        except Exception:
            continue
        try:
            _, _, w, h = [float(x) for x in root.attrib.get("viewBox", "0 0 20 16").split()]
        except ValueError:
            w, h = 20, 16
        grid: list[list[str | None]] = [[None] * int(w) for _ in range(int(h))]
        for el in root.iter():
            if not el.tag.endswith("rect"):
                continue
            fill = el.attrib.get("fill", "")
            if not fill or fill == "none":
                continue
            try:
                x = int(float(el.attrib.get("x", "0")))
                y = int(float(el.attrib.get("y", "0")))
                rw = int(float(el.attrib.get("width", "0")))
                rh = int(float(el.attrib.get("height", "0")))
            except ValueError:
                continue
            for yy in range(y, min(y + rh, int(h))):
                for xx in range(x, min(x + rw, int(w))):
                    if 0 <= yy < len(grid) and 0 <= xx < len(grid[0]):
                        grid[yy][xx] = fill
        return grid
    return []


def render_mascot() -> list[str]:
    """Return ANSI lines for the mascot, one terminal cell per two SVG rows."""
    grid = _mascot_grid()
    if not grid:
        return []
    lines = []
    for y in range(0, len(grid), 2):
        cells = []
        for x in range(len(grid[0])):
            top = grid[y][x]
            bottom = grid[y + 1][x] if y + 1 < len(grid) else None
            if top and bottom:
                if top.lower() == bottom.lower():
                    cells.append(RESET + _fg(top) + "█")
                else:
                    cells.append(RESET + _fg(top) + _bg(bottom) + "▀")
            elif top:
                cells.append(RESET + _fg(top) + "▀")
            elif bottom:
                cells.append(RESET + _fg(bottom) + "▄")
            else:
                cells.append(RESET + " ")
        lines.append("".join(cells) + RESET)
    return lines


def _mem_percent() -> float | None:
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, rest = line.split(":", 1)
            if key in ("MemTotal", "MemAvailable"):
                values[key] = int(rest.split()[0])
        total = values["MemTotal"]
        return 100 * (1 - values["MemAvailable"] / total) if total else None
    except Exception:
        return None


def _cpu_percent() -> float | None:
    def sample() -> tuple[int, int]:
        fields = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
        return sum(fields), idle

    try:
        total1, idle1 = sample()
        time.sleep(0.12)
        total2, idle2 = sample()
        if total2 <= total1:
            return None
        return max(0.0, min(100.0, 100 * (1 - (idle2 - idle1) / (total2 - total1))))
    except Exception:
        return None


def _gpu_stats() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip().splitlines()
        if not out:
            return None
        parts = [p.strip() for p in out[0].split(",")]
        if len(parts) < 3:
            return None
        util = float(parts[0])
        used = float(parts[1])
        total = float(parts[2])
        temp = float(parts[3]) if len(parts) > 3 and parts[3] not in ("", "[N/A]") else None
        return {"util": util, "used": used, "total": total, "temp": temp}
    except Exception:
        return None


def _resource_lines() -> list[str]:
    lines = []
    mem = _mem_percent()
    cpu = _cpu_percent()
    first = " · ".join(x for x in (
        f"RAM {mem:.0f}%" if mem is not None else "",
        f"CPU {cpu:.0f}%" if cpu is not None else "",
    ) if x)
    if first:
        lines.append(first)
    gpu = _gpu_stats()
    if gpu:
        parts = [f"GPU {gpu['util']:.0f}%"]
        if gpu["temp"] is not None:
            parts[-1] += f" {gpu['temp']:.0f}°C"
        if gpu["total"]:
            parts.append(f"VRAM {100 * gpu['used'] / gpu['total']:.0f}% "
                         f"({gpu['used']:.0f}/{gpu['total']:.0f} MiB)")
        lines.append(" · ".join(parts))
    return lines


def chat_header(agent=None) -> str:
    model = ""
    ctx = None
    if agent is not None:
        caps = getattr(agent.llm, "capabilities", None)
        if callable(caps):
            try:
                caps = caps() or {}
            except Exception:
                caps = {}
            model = str(caps.get("model") or "")
        ctx = getattr(agent, "ctx_tokens", None)
    title = f"{BOLD}Mirai v{__version__}{RESET}"
    model_line = (f"Strata · {model}" if model else "server offline")
    if ctx:
        model_line += f" · {ctx // 1024}K"
    text = [title, model_line, str(config.REPO)] + _resource_lines()
    mascot = render_mascot()
    rows = max(len(mascot), len(text))
    out = []
    for i in range(rows):
        left = mascot[i] if i < len(mascot) else ""
        right = text[i] if i < len(text) else ""
        out.append(f"  {left:<20}  {right}")
    return "\n".join(out)


def print_chat_header(agent=None) -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    print(chat_header(agent))
    print()
