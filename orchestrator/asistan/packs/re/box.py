"""RE paketinin sandbox çağrısı: çekirdek sandbox + bu paketin yardımcı modülleri (/work'e konur)."""
from __future__ import annotations

from pathlib import Path

from ...core import sandbox

HERE = Path(__file__).parent
HELPERS = {"re_helpers.py": HERE / "re_helpers.py", "pe_triage.py": HERE / "pe_triage.py",
           "dotnet_triage.py": HERE / "dotnet_triage.py", "defs.h": HERE / "defs.h"}


def run(code: str, **kw) -> sandbox.RunResult:
    return sandbox.run_python(code, helpers=HELPERS, **kw)
