"""Trajectory temizleyici (notlar: "RE verisi: eğitime IOC ve örneğe özgü içerik girmez, doğrulanmış akıl
yürütme izleri girer"). LoRA / STaR verisi bundan sonra hazırlanır.

  starfruit sanitize                 state/trajectories/*.jsonl -> state/trajectories-clean/ (sadece scope=re)

Ne yapar: kaydın içindeki BÜTÜN string'leri dolaşır; URL, domain, IP, e-posta, hash, Windows yolu, UNC,
registry anahtarı ve kullanıcının kendi yollarını yer tutucuyla değiştirir (<URL>, <DOMAIN>, ...). Dosya ve
yapıştırma hash'lerini atar (hash = IOC). Asm, sayılar ve akıl yürütme kalır: eğitilecek olan bu.

Ne yapmaz (bilinçli, sınırları): kodlanmış/parçalanmış IOC'leri (base64, stack string, XOR'lu) tanımaz;
örneğe özgü string'leri (mutex adı, kampanya kimliği) genel olarak tanıyamaz. O yüzden temiz dosya da ihracattan
önce gözden geçirilir. Kişisel kapsamlar (companion: personal/general) varsayılan olarak hiç işlenmez:
kişisel konuşmalar kiralık GPU'ya gitmez (notlar); onlar ancak yerel eğitimde (MLX) kullanılır.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

FILE_EXT = ("dll|exe|sys|drv|ocx|cpl|h|c|cpp|hpp|py|txt|log|ini|dat|bin|tmp|pdb|manifest|xml|json|png|jpg|ico|bmp|"
            "lib|obj|asm|bat|cmd|ps1|vbs|js|md|yml|yaml|html|htm|so|o|a|jsonl|sqlite|csv|zip|7z|rar|gz|toml|java")

# Domain sadece bilinen bir uzantıyla: kodda `os.path`, `section.Name`, `pe.sections` domain sanılıyordu.
# `.name`, `.py`, `.sh`, `.md` gibi dosya/kodla karışanlar bilinçli olarak yok. Liste tam değil: nadir TLD'li
# bir IOC kaçabilir (ihracat öncesi gözden geçirme bu yüzden).
TLD = ("com|net|org|info|biz|io|co|me|ru|cn|top|xyz|online|site|club|pw|tk|ml|ga|cf|gq|su|ua|de|uk|fr|nl|eu|us|"
       "ca|jp|kr|in|br|tr|ir|kz|by|vn|id|onion|app|dev|cc|tv|ws|icu|shop|live|link|store|fun|space|website|tech|"
       "cloud|vip|work|lol|bond|cyou|rest|sbs|cfd|click|buzz|monster|gov|edu|mil|int|ch|se|no|fi|pl|cz|it|es|pt|"
       "ro|hu|gr|bg|au|nz|za|mx|ar|cl|hk|tw|sg|my|th|ph|pk|bd|eg|sa|ae|il|li|to|gg|so|bz|la|ai")

# Sıra önemli: önce geniş kalıplar (URL, yol), sonra parçalar (domain, IP).
PATTERNS = [
    ("URL", re.compile(r"\b(?:https?|ftp|wss?)://[^\s\"'<>`)\]]+", re.I)),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("USERPATH", re.compile(r"/home/[\w.-]+|/Users/[\w.-]+|[A-Za-z]:\\Users\\[\w.-]+", re.I)),
    # Sunucu adı >= 2 karakter, `\\x00` / `\\n` gibi kod kaçış dizileri değil (kod içinde yanlış pozitifti).
    ("UNC", re.compile(r"(?<!\\)\\\\(?!x[0-9a-fA-F]{2})[A-Za-z0-9][\w.-]+\\[\w$.-]+[^\s\"'`]*")),
    ("WINPATH", re.compile(r"\b[A-Za-z]:\\[^\s\"'`|]*")),
    ("REGKEY", re.compile(r"\b(?:HKLM|HKCU|HKCR|HKU|HKEY_[A-Z_]+)\\[^\s\"'`]*", re.I)),
    ("HASH", re.compile(r"\b(?:[0-9a-f]{64}|[0-9a-f]{40}|[0-9a-f]{32})\b", re.I)),
    ("IP", re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?(?![\w.])")),
    ("DOMAIN", re.compile(rf"(?<![\w.@/-])(?:[a-z0-9-]{{1,63}}\.)+(?:{TLD})\b(?![\w(.])", re.I)),
]

DROP_KEYS = {"paste_sha256", "files"}  # hash'ler IOC; dosya adları da örneğe özgü olabilir


def clean_text(s: str, counts: Counter) -> str:
    for name, pat in PATTERNS:
        s, n = pat.subn(f"<{name}>", s)
        if n:
            counts[name] += n
    return s


def clean(obj, counts: Counter):
    if isinstance(obj, str):
        return clean_text(obj, counts)
    if isinstance(obj, list):
        return [clean(x, counts) for x in obj]
    if isinstance(obj, dict):
        return {k: clean(v, counts) for k, v in obj.items() if k not in DROP_KEYS}
    return obj


def sanitize_record(rec: dict) -> dict:
    counts: Counter = Counter()
    out = clean(rec, counts)
    out["id"] = rec["id"]  # kimlik kalır (unut komutu temiz kopyada da bulsun)
    out["sanitized"] = True
    out["sanitize_report"] = dict(counts)
    return out


def sanitize_dir(src: Path, dst: Path, scopes: tuple[str, ...] = ("re",)) -> dict:
    dst.mkdir(parents=True, exist_ok=True)
    total: Counter = Counter()
    for f in sorted(src.glob("*.jsonl")):
        lines = []
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("scope") not in scopes:
                total["skipped_scope"] += 1
                continue
            s = sanitize_record(rec)
            total["records"] += 1
            total.update({f"ioc_{k}": v for k, v in s["sanitize_report"].items()})
            lines.append(json.dumps(s, ensure_ascii=False))
        (dst / f.name).write_text("\n".join(lines) + ("\n" if lines else ""))
    return dict(total)
