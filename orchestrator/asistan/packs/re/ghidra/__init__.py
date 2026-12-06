"""Ghidra headless (T0 sandbox içinde): fonksiyon listesi ve decompile.

- Analiz pahalı (küçük DLL ~20 sn, büyük exe dakikalar). Analiz edilmiş proje dosyanın sha256'sıyla
  `state/cache/ghidra/<sha>/` altında saklanır; sonraki çağrılar analizi atlar (`-process -noanalysis`).
  Sandbox'a yazılabilir olarak SADECE bu dizin bağlanır.
- Proje, analiz başarıyla bitince `analyzed.ok` işareti alır; işaret yoksa (zaman aşımı) silinip baştan yapılır.
- Çıktı her zaman bir `coverage:` satırıyla biter (REA'dan: yokluk, bakılmamışla karışmasın).
- `starfruit scan DOSYA` analizi zaman sınırsız (30 dk) önceden yapar.
"""
from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from ....core import sandbox
from .... import envvars

HERE = Path(__file__).parent
GHIDRA = Path("/opt/ghidra")
CACHE = Path(envvars.get("STATE", "/data/llm/state")) / "cache" / "ghidra"
RO = (str(GHIDRA), "/etc/java-openjdk")  # Arch'ta JDK ayarları /etc'ye bağlı

_RUNNER = """
import os, subprocess, sys
proj, name, mode, targets, fresh = {proj!r}, {name!r}, {mode!r}, {targets!r}, {fresh!r}
cmd = ["/opt/ghidra/support/analyzeHeadless", proj, "p"]
cmd += ["-import", "/work/" + name] if fresh else ["-process", name, "-noanalysis"]
cmd += ["-scriptPath", "/work", "-postScript", "AgentGhidra.java", "/work/out.txt", mode, *targets]
p = subprocess.run(cmd, capture_output=True, text=True)
if os.path.exists("/work/out.txt"):
    sys.stdout.write(open("/work/out.txt").read())
    if fresh and p.returncode == 0:
        open(os.path.join(proj, "analyzed.ok"), "w").write("ok")
else:
    errs = [l for l in p.stdout.splitlines() if "ERROR" in l and "ertificate" not in l and "Truststore" not in l]
    sys.stdout.write("ghidra failed (exit %d): %s" % (p.returncode, " | ".join(errs[-5:]) or p.stderr[-500:]))
"""


def available() -> bool:
    return (GHIDRA / "support" / "analyzeHeadless").exists()


def run(name: str, data: bytes, mode: str = "list", targets: list[str] | None = None, timeout: int = 300) -> str:
    if not available():
        return "ghidra is not installed at /opt/ghidra"
    sha = hashlib.sha256(data).hexdigest()
    proj = CACHE / sha
    fresh = not (proj / "analyzed.ok").exists()
    if fresh and proj.exists():
        shutil.rmtree(proj)  # yarım kalmış analiz
    proj.mkdir(parents=True, exist_ok=True)
    base = Path(name).name
    code = _RUNNER.format(proj=str(proj), name=base, mode=mode, targets=list(targets or []), fresh=fresh)
    res = sandbox.run_python(code, files={base: data, "AgentGhidra.java": (HERE / "AgentGhidra.java").read_bytes()},
                             timeout=timeout, memory="6G", tasks=512, cpu_quota="400%", ro_binds=RO,
                             rw_binds=(str(proj),), clip=False)
    if res.timed_out:
        shutil.rmtree(proj, ignore_errors=True)
        return (f"ghidra did not finish in {timeout}s (analysis of a large file). coverage: NONE: nothing was "
                f"analysed, so absence of findings means nothing. The user can run `starfruit scan {base}` in the "
                "background (it caches the analysis) and ask again.")
    out = res.stdout.strip() or res.stderr.strip()[-800:]
    return out + ("\n(analysis cached)" if not fresh else "")
