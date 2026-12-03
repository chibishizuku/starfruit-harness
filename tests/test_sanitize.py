"""Trajectory temizleyici testleri."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from asistan.core.sanitize import sanitize_dir, sanitize_record  # noqa: E402

SAMPLE = {
    "id": "t1", "scope": "re", "sanitized": False,
    "paste_sha256": "a" * 64, "files": {"x.exe": "b" * 64},
    "messages": [
        {"role": "user", "content": "char *c2 = \"http://gate.evil-c2.example.net/p.php?id=7\"; // 203.0.113.7:8443\n"
                                    "RegSetValueExA(HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\upd)\n"
                                    "copy to C:\\Users\\victim\\AppData\\Roaming\\svc.exe, md5 d41d8cd98f00b204e9800998ecf8427e\n"
                                    "drop C:\\temp\\x.log, mail admin@evil-mail.ru, panel panel.badhost.xyz, share \\\\10.0.0.5\\c$\\drop"},
        {"role": "assistant", "content": "mov eax, 0x401000 ile kernel32.dll'den GetProcAddress çözülüyor; "
                                         "EAX = 0x6bba. Dosya /home/yuzuru/Downloads/a.bin"},
    ],
    "tool_log": [{"tool": "run_python", "out": "ntdll.dll main.py pe_triage.py www.microsoft.com"}],
}


def test_iocs_replaced_reasoning_kept():
    s = sanitize_record(SAMPLE)
    blob = json.dumps(s, ensure_ascii=False)
    for ioc in ("evil-c2", "203.0.113.7", "victim", "d41d8cd98f00b204e9800998ecf8427e", "evil-mail", "badhost",
                "10.0.0.5", "CurrentVersion\\\\Run", "yuzuru", "aaaa", "bbbb"):
        assert ioc not in blob, ioc
    for keep in ("0x401000", "0x6bba", "kernel32.dll", "GetProcAddress", "ntdll.dll", "main.py", "pe_triage.py"):
        assert keep in blob, keep
    assert s["sanitized"] and s["id"] == "t1" and "paste_sha256" not in s and "files" not in s
    assert {"URL", "IP", "WINPATH", "HASH", "EMAIL", "DOMAIN", "REGKEY", "UNC", "USERPATH"} <= set(s["sanitize_report"])


def test_personal_scopes_skipped(tmp_path):
    src, dst = tmp_path / "t", tmp_path / "c"
    src.mkdir()
    (src / "2026-12.jsonl").write_text(json.dumps(SAMPLE) + "\n" + json.dumps({**SAMPLE, "id": "p", "scope": "personal"}) + "\n")
    rep = sanitize_dir(src, dst)
    assert rep["records"] == 1 and rep["skipped_scope"] == 1
    assert [json.loads(l)["id"] for l in (dst / "2026-12.jsonl").read_text().splitlines()] == ["t1"]


def test_code_is_not_mistaken_for_iocs():
    from collections import Counter
    from asistan.core.sanitize import clean_text
    code = ("for section in pe.sections:\n    print(section.Name, os.path.join(a, b), symbol.name)\n"
            "data = b'\\x00\\x00\\x00'\nprint(f\"a\\n\\nb\")\nimport pefile; pefile.PE(p).sections")
    c = Counter()
    assert clean_text(code, c) == code and not c
    c = Counter()
    assert "<UNC>" in clean_text(r"copy \\fileserver\share$\x.exe", c) and "<DOMAIN>" in clean_text("evil.top", c)
