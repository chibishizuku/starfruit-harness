"""T0 hesap sandbox'ı: ağ yok, her çalıştırmada sıfır, kaynak limitli.

İzolasyon: bubblewrap (user/net/pid/ipc/uts namespace, salt okunur /usr ve venv, tmpfs /tmp,
çalıştırma başına boş /work). Kaynak limiti: systemd-run --user --scope (cgroup: bellek, süreç
sayısı, CPU) + timeout. RLIMIT_NPROC kullanılmıyor; UID başına sayıldığı için kullanıcının
diğer süreçlerini de sayıyor.

Eksik (bilinçli, PoC): seccomp filtresi yok. Sandbox model kodunu çalıştırmak için, malware için
değil; gerçek örnekler ayrı VM'de.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # orchestrator/asistan/core/sandbox.py -> repo
VENV = REPO / ".venv"
# venv'in python'u uv'nin yönettiği yorumlayıcıya (symlink zinciri) gidiyor; tüm dizini salt okunur bağla.
PY_HOME = Path(os.environ.get("UV_PYTHON_INSTALL_DIR", REPO.parent / "python"))

MAX_OUTPUT = 16_000


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool

    def for_model(self) -> str:
        note = ""
        if self.timed_out:
            note = " (TIMEOUT)"
        elif self.exit_code < 0:
            note = f" (sinyal {-self.exit_code} ile öldürüldü: muhtemelen bellek/süreç limiti)"
        parts = [f"exit_code={self.exit_code}{note}"]
        if self.stdout:
            parts.append("stdout:\n" + self.stdout)
        if self.stderr:
            parts.append("stderr:\n" + self.stderr)
        return "\n".join(parts)


def _clip(s: str) -> str:
    if len(s) <= MAX_OUTPUT:
        return s
    return s[: MAX_OUTPUT // 2] + f"\n...[{len(s) - MAX_OUTPUT} karakter kesildi]...\n" + s[-MAX_OUTPUT // 2:]


def run_python(code: str, files: dict[str, bytes] | None = None, timeout: int = 30,
               memory: str = "2G", tasks: int = 64, cpu_quota: str = "200%",
               ro_binds: tuple[str, ...] = (), clip: bool = True,
               helpers: dict[str, Path] | None = None) -> RunResult:
    """Python kodunu sandbox'ta çalıştırır. `files` /work içine yazılır (ör. analiz edilecek byte'lar).
    `helpers`: paketlerin verdiği sabit yardımcı modüller (ad -> dosya), /work'e konur, import edilebilir."""
    helpers = helpers or {}
    work = Path(tempfile.mkdtemp(prefix="t0-", dir=os.environ.get("XDG_RUNTIME_DIR")))
    try:
        (work / "main.py").write_text(code)
        for name, path in helpers.items():  # modelin ve harness'ın import edebildiği sabit yardımcılar
            (work / name).write_text(Path(path).read_text())
        for name, data in (files or {}).items():
            base = Path(name).name
            if base == "main.py" or base in helpers:
                base = "user_" + base  # harness dosyalarını ezmesin
            (work / base).write_bytes(data)
        bwrap = [
            "bwrap",
            "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
            "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin",
            "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache",
            "--ro-bind", str(PY_HOME), str(PY_HOME),
            "--ro-bind", str(VENV), str(VENV),
            *[a for p in ro_binds for a in ("--ro-bind", p, p)],  # ör. capa kuralları (salt okunur)
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--bind", str(work), "/work", "--chdir", "/work",
            "--clearenv",
            "--setenv", "HOME", "/work",
            "--setenv", "USER", "t0", "--setenv", "LOGNAME", "t0",  # /etc/passwd yok; getpass.getuser() için
            "--setenv", "PATH", f"{VENV}/bin:/usr/bin",
            "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--setenv", "LANG", "C.UTF-8",
            "--hostname", "t0",
            # -I yerine -E -s: /work (script dizini) sys.path'te olsun ki re_helpers import edilebilsin;
            # /work her çalıştırmada boş ve sadece bizim koyduklarımız var.
            f"{VENV}/bin/python", "-E", "-s", "/work/main.py",
        ]
        cmd = [
            "systemd-run", "--user", "--scope", "--quiet", "--collect",
            "-p", f"MemoryMax={memory}", "-p", "MemorySwapMax=0",
            "-p", f"TasksMax={tasks}", "-p", f"CPUQuota={cpu_quota}",
            "timeout", "-s", "KILL", str(timeout),
            *bwrap,
        ]
        p = subprocess.run(cmd, capture_output=True, timeout=timeout + 15)
        timed_out = p.returncode in (124, 137, -9)
        out, err = p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")
        # clip=False: harness'ın kendisi parse edecek (ör. capa JSON'u); modele giden çıktı her zaman kırpılır
        return RunResult(p.returncode, _clip(out) if clip else out, _clip(err), timed_out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    print(run_python(sys.stdin.read()).for_model())
