"""T0 hesap sandbox'ı: ağ yok, her çalıştırmada sıfır, kaynak limitli.

İzolasyon: bubblewrap (user/net/pid/ipc/uts namespace, salt okunur /usr ve venv, tmpfs /tmp,
çalıştırma başına boş /work). Kaynak limiti: systemd-run --user --scope (cgroup: bellek, süreç
sayısı, CPU) + timeout. RLIMIT_NPROC kullanılmıyor; UID başına sayıldığı için kullanıcının
diğer süreçlerini de sayıyor.

seccomp (2026-12-06): ret listesi filtresi (core/seccomp.py): iç içe namespace, mount, ptrace, bpf, io_uring,
keyring, kernel modülü gibi kodun ihtiyacı olmayan çekirdek yüzeyi EPERM. Allowlist değil: sandbox model kodunu
çalıştırmak için, malware için değil; gerçek örnekler ayrı VM'de.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from .. import envvars

REPO = Path(__file__).resolve().parents[3]  # orchestrator/asistan/core/sandbox.py -> repo
VENV = REPO / ".venv"
# venv'in python'u asıl yorumlayıcıya (symlink zinciri) gidiyor; onun kurulum dizini (bin/ ve lib/ içeren) salt okunur
# bağlanır. Yol venv'den bulunur: repo'nun /data/llm düzeninde durduğunu varsaymıyor (sistem python'u ise /usr, zaten bağlı).
def _python_homes() -> list[Path]:
    """venv python'undan asıl yorumlayıcıya giden symlink zincirindeki her adımın kurulum dizini (bin/'in üstü).
    uv: .venv/bin/python -> .../cpython-3.12-linux.../bin/python3.12 (kısa ad, symlink) -> .../cpython-3.12.16-.../;
    ikisi de bağlanmalı. /usr altındakiler zaten bağlı (sistem python'u): atlanır, asla / bağlanmaz."""
    if envvars.get("PY_HOME"):
        return [Path(envvars.get("PY_HOME"))]
    out, p = [], VENV / "bin" / "python"
    for _ in range(10):
        if not p.is_symlink():
            break
        nxt = Path(os.readlink(p))
        p = nxt if nxt.is_absolute() else (p.parent / nxt)
        home = Path(os.path.abspath(p)).parents[1]
        if home not in out and home != Path("/") and not str(home).startswith("/usr"):
            out.append(home)
    real = Path(os.path.realpath(VENV / "bin" / "python")).parents[1]
    if real not in out and not str(real).startswith("/usr"):
        out.append(real)
    return out


PY_HOMES = _python_homes()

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


# Modelin kendi kaynak kodu, salt okunur (2026-12-06, Yuzuru: "her şeyi görsün ama dokunamasın"). Gizlenenler kod
# değil: eval cevap anahtarı (eval/*.jsonl), onu da içeren git geçmişi, makineye özel yollar (env.local.sh).
# Eval koşarken (STARFRUIT_NO_SRC=1, eval/run.py koyar) hiç bağlanmaz: eval/README ve docs da tuzak soruları anlatıyor.
SRC_MOUNT = "/opt/starfruit"


def _source_view() -> list[str]:
    if envvars.get("NO_SRC") == "1":
        return []
    # eval/: boş tmpfs, üstüne cevap içermeyenler geri bağlanır -> cevap dosyaları yok (boş görünmesi yanıltırdı).
    args = ["--ro-bind", str(REPO), SRC_MOUNT, "--tmpfs", f"{SRC_MOUNT}/.git", "--tmpfs", f"{SRC_MOUNT}/eval"]
    for f in sorted((REPO / "eval").iterdir()):
        if f.is_file() and f.suffix != ".jsonl":
            args += ["--ro-bind", str(f), f"{SRC_MOUNT}/eval/{f.name}"]
    if (REPO / "env.local.sh").exists():  # tek dosya: boş bir dosyayla örtülür (host /dev/null'u okunamıyor)
        empty = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "starfruit-empty"
        empty.touch(exist_ok=True)
        args += ["--ro-bind", str(empty), f"{SRC_MOUNT}/env.local.sh"]
    return args


# T2 ağ izolasyonu (2026-12-06): `--share-net` sandbox'a host'un ağını veriyordu (ev ağı, router, modem, host'taki
# servisler: model sunucusu :8080, SearXNG, adb, :445). Artık ağlı çalıştırma pasta (passt) ile KENDİ ağ
# namespace'inde: ev ağıyla çakışmayan adres (198.18.0.2/30), host'a gateway eşlemesi yok (--no-map-gw), host'tan
# port yönlendirmesi yok (-t/-u/-T/-U none), IPv6 yok, özel aralıklar namespace içinde "unreachable". Route'ları
# bwrap'tan ÖNCE namespace'in root'u kurar; sandbox tüm yetkileri düşürür, model değiştiremez. DNS: pasta'nın
# 198.18.0.1'deki yönlendiricisi -> host'un çözücüsü. tests/test_tiers.py gerçek bağlantılarla doğrular.
NET_ADDR, NET_GW = "198.18.0.2", "198.18.0.1"
NET_BLOCKED = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16")


def isolated_net_available() -> bool:
    return shutil.which("pasta") is not None and shutil.which("ip") is not None


NET_SECCOMP_FD = 9  # pasta fazladan fd'leri kapatıyor: filtre dosyasını namespace içindeki sh açar


def _net_wrap(bwrap: list[str], seccomp_file: str | None = None) -> list[str]:
    """bwrap komutunu pasta'nın izole namespace'inde, route'lar kurulduktan sonra çalıştıran önek."""
    routes = " && ".join(f"ip route add unreachable {n}" for n in NET_BLOCKED)
    # Dosya yolu "$0" olarak geçer (kabuk metnine gömülmez).
    redirect = f' {NET_SECCOMP_FD}<"$0"' if seccomp_file else ""
    return ["pasta", "--config-net", "-4", "-a", NET_ADDR, "-n", "30", "-g", NET_GW, "--no-map-gw",
            "--dns-forward", NET_GW, "-t", "none", "-u", "none", "-T", "none", "-U", "none", "--quiet", "--",
            "/usr/bin/sh", "-c", f'{routes} && exec "$@"{redirect}', seccomp_file or "sh", *bwrap]


def _resolv_conf() -> str:
    p = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "starfruit-resolv.conf"
    p.write_text(f"nameserver {NET_GW}\n")
    return str(p)


NET_ETC = ("/etc/resolv.conf", "/etc/hosts", "/etc/ssl", "/etc/ca-certificates", "/etc/nsswitch.conf")


def _seccomp_file() -> Path | None:
    """Derlenmiş seccomp filtresi. Yoksa None: `seccomp.available()` False ise sandbox filtresiz çalışır
    (STARFRUIT_SECCOMP=0 ile bilerek kapatılabilir)."""
    if envvars.get("SECCOMP") == "0":
        return None
    from . import seccomp
    return seccomp.bpf_file()


def _exec(argv: list[str], work: Path, *, timeout: int, memory: str, tasks: int, cpu_quota: str,
          ro_binds: tuple[str, ...], rw_binds: tuple[str, ...], home: Path | None, clip: bool,
          net: bool = False, source: bool = False) -> RunResult:
    """Ortak bwrap + cgroup kurulumu. `home` verilirse /home/starfruit olarak yazılabilir bağlanır (kalıcı)."""
    # pip venv içinde --user kabul etmiyor: paketler modelin home'una (~/.pylib) kurulur ve import edilebilir.
    home_args = (["--bind", str(home), "/home/starfruit", "--chdir", "/home/starfruit", "--setenv", "HOME", "/home/starfruit",
                  "--setenv", "PIP_TARGET", "/home/starfruit/.pylib", "--setenv", "PYTHONPATH", "/home/starfruit/.pylib"]
                 if home else ["--chdir", "/work", "--setenv", "HOME", "/work"])
    bwrap = [
        "bwrap",
        "--unshare-all", *(["--share-net"] if net else []), "--die-with-parent", "--new-session", "--cap-drop", "ALL",
        "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin",
        "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache",
        *[a for h in PY_HOMES for a in ("--ro-bind", str(h), str(h))],
        "--ro-bind", str(VENV), str(VENV),
        *[a for p in ro_binds for a in ("--ro-bind", p, p)],  # ör. capa kuralları (salt okunur)
        *[a for p in rw_binds for a in ("--bind", p, p)],     # harness önbelleği (yazılabilir)
        *[a for p in (NET_ETC if net else ()) if p != "/etc/resolv.conf" and Path(p).exists()
          for a in ("--ro-bind", p, p)],  # T2: sertifikalar, hosts
        *(["--ro-bind", _resolv_conf(), "/etc/resolv.conf"] if net else []),  # T2: DNS pasta üzerinden
        *(_source_view() if source else []),
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--bind", str(work), "/work",
        "--clearenv",
        *home_args,
        "--setenv", "USER", "t0", "--setenv", "LOGNAME", "t0",  # /etc/passwd yok; getpass.getuser() için
        "--setenv", "PATH", f"{VENV}/bin:/usr/bin",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "LANG", "C.UTF-8",
        "--hostname", "t0",
        *(["--seccomp", str(NET_SECCOMP_FD if net else "{fd}")] if (sfile := _seccomp_file()) else []),
        *argv,
    ]
    # Ağsız yol: fd'yi burada açıp aktar (bwrap okur). Ağlı yol: pasta fd'leri kapattığı için içerideki sh açar.
    sfd = os.open(sfile, os.O_RDONLY) if sfile and not net else None
    if sfd is not None:
        bwrap[bwrap.index("{fd}")] = str(sfd)
    cmd = [
        "systemd-run", "--user", "--scope", "--quiet", "--collect",
        "-p", f"MemoryMax={memory}", "-p", "MemorySwapMax=0",
        "-p", f"TasksMax={tasks}", "-p", f"CPUQuota={cpu_quota}",
        "timeout", "-s", "KILL", str(timeout),
        *(_net_wrap(bwrap, str(sfile) if sfile else None) if net else bwrap),
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout + 15, pass_fds=(sfd,) if sfd is not None else ())
    finally:
        if sfd is not None:
            os.close(sfd)
    timed_out = p.returncode in (124, 137, -9)
    out, err = p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")
    # clip=False: harness'ın kendisi parse edecek (ör. capa JSON'u); modele giden çıktı her zaman kırpılır
    return RunResult(p.returncode, _clip(out) if clip else out, _clip(err), timed_out)


def _work_dir(files: dict[str, bytes] | None, reserved: set[str]) -> Path:
    work = Path(tempfile.mkdtemp(prefix="t0-", dir=os.environ.get("XDG_RUNTIME_DIR")))
    for name, data in (files or {}).items():
        base = Path(name).name
        if base in reserved:
            base = "user_" + base  # harness dosyalarını ezmesin
        (work / base).write_bytes(data)
    return work


def run_python(code: str, files: dict[str, bytes] | None = None, timeout: int = 30,
               memory: str = "2G", tasks: int = 64, cpu_quota: str = "200%",
               ro_binds: tuple[str, ...] = (), clip: bool = True,
               helpers: dict[str, Path] | None = None, rw_binds: tuple[str, ...] = ()) -> RunResult:
    """Python kodunu sandbox'ta çalıştırır. `files` /work içine yazılır (ör. analiz edilecek byte'lar).
    `helpers`: paketlerin verdiği sabit yardımcı modüller (ad -> dosya), /work'e konur, import edilebilir.
    `rw_binds`: yazılabilir bağlanan dizinler. Sadece harness'ın kendi önbellekleri için (ör. Ghidra projesi);
    modelin isteğiyle asla genişletilmez."""
    helpers = helpers or {}
    work = _work_dir(files, {"main.py", *helpers})
    try:
        (work / "main.py").write_text(code)
        for name, path in helpers.items():  # modelin ve harness'ın import edebildiği sabit yardımcılar
            (work / name).write_text(Path(path).read_text())
        # -I yerine -E -s: /work (script dizini) sys.path'te olsun ki yardımcılar import edilebilsin;
        # /work her çalıştırmada boş ve sadece bizim koyduklarımız var.
        return _exec([f"{VENV}/bin/python", "-E", "-s", "/work/main.py"], work, timeout=timeout, memory=memory,
                     tasks=tasks, cpu_quota=cpu_quota, ro_binds=ro_binds, rw_binds=rw_binds, home=None, clip=clip)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_shell(command: str, home: Path, files: dict[str, bytes] | None = None, helpers: dict[str, Path] | None = None,
              timeout: int = 60, memory: str = "2G", net: bool = False) -> RunResult:
    """Modelin kendi kalıcı home'unda bash. Ağ yok (net=True: T2, pasta ile izole), host görünmez (sadece salt okunur
    /usr, venv ve kendi kaynağı). `home` -> /home/starfruit (kalıcı, yazılabilir); ekli dosyalar ve paket yardımcıları
    /work'te (geçici)."""
    if net and not isolated_net_available():  # izolasyonsuz ağ asla: host ağını paylaşmaya geri düşme
        return RunResult(126, "", "T2 kapalı: izole ağ için pasta (passt) ve ip gerekli", False)
    work = _work_dir(files, set(helpers or {}))
    try:
        for name, path in (helpers or {}).items():
            (work / name).write_text(Path(path).read_text())
        return _exec(["/usr/bin/bash", "--noprofile", "--norc", "-c", command], work, timeout=timeout,
                     memory=memory, tasks=128, cpu_quota="200%", ro_binds=(), rw_binds=(), home=home, clip=True,
                     net=net, source=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    print(run_python(sys.stdin.read()).for_model())
