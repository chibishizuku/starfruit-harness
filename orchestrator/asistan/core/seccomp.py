"""Sandbox için seccomp filtresi (bwrap `--seccomp FD`). libseccomp'a ctypes ile (Python bağlaması gerekmez).

Ret listesi (varsayılan izin): sandbox'taki kodun (Python, gcc, Ghidra/Java, capa, r2) hiç ihtiyaç duymadığı ama
çekirdek saldırı yüzeyi büyük olan çağrılar EPERM döner. Amaç kaçışı zorlaştırmak: iç içe namespace (unshare, setns,
clone ile CLONE_NEW*), mount ailesi, ptrace ve başka süreç belleği, bpf, perf, io_uring, userfaultfd, keyring,
kernel modülü / kexec, open_by_handle_at (konteyner kaçışlarının klasiği).

Bu bir allowlist değil: sandbox model kodu için, malware için değil (gerçek örnekler VM'de). libseccomp yoksa filtre
kurulmaz ve sandbox bunu açıkça bildirir (sessiz düşme yok: `available()`).

32-bit uyumluluk (int 0x80 / i386) ve x32 üzerinden aynı çağrıların numarası farklı: filtreye bu mimariler de eklenir,
libseccomp kuralları her mimariye çevirir.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import os
import tempfile
from functools import lru_cache
from pathlib import Path

DENY = (
    # namespace / mount: sandbox içinden yeni bir izolasyon katmanı kurmak ya da dosya sistemi görünümünü değiştirmek
    "unshare", "setns", "mount", "umount2", "pivot_root", "chroot", "mount_setattr", "move_mount", "open_tree",
    "fsopen", "fsconfig", "fsmount", "fspick",
    # başka süreçlere dokunmak
    "ptrace", "process_vm_readv", "process_vm_writev", "kcmp", "pidfd_getfd",
    # büyük çekirdek yüzeyi, sandbox'ta işi yok
    "bpf", "perf_event_open", "userfaultfd", "io_uring_setup", "io_uring_enter", "io_uring_register",
    "keyctl", "add_key", "request_key", "open_by_handle_at", "name_to_handle_at",
    "init_module", "finit_module", "delete_module", "kexec_load", "kexec_file_load",
    "iopl", "ioperm", "swapon", "swapoff", "reboot", "acct", "quotactl", "syslog", "lookup_dcookie",
    "fanotify_init", "vhangup", "personality",
)
# clone(flags): yeni namespace isteyen bayraklar. clone3'ün argümanı struct (filtrelenemez): ENOSYS -> glibc clone'a düşer.
CLONE_NS = {"CLONE_NEWNS": 0x00020000, "CLONE_NEWCGROUP": 0x02000000, "CLONE_NEWUTS": 0x04000000,
            "CLONE_NEWIPC": 0x08000000, "CLONE_NEWUSER": 0x10000000, "CLONE_NEWPID": 0x20000000,
            "CLONE_NEWNET": 0x40000000}

SCMP_ACT_ALLOW = 0x7FFF0000
SCMP_CMP_MASKED_EQ = 7
ARCHES = {"x86_64": (0xC000003E, 0x40000003, 0x4000003E)}  # x86_64 yerel + i386 + x32 (AUDIT_ARCH_*)


def _errno(e: int) -> int:
    return 0x00050000 | (e & 0xFFFF)  # SCMP_ACT_ERRNO(e)


class _ArgCmp(ctypes.Structure):
    _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_int), ("datum_a", ctypes.c_uint64),
                ("datum_b", ctypes.c_uint64)]


@lru_cache(maxsize=1)
def _lib():
    name = ctypes.util.find_library("seccomp")
    if not name:
        return None
    lib = ctypes.CDLL(name)
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_arch_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
                                           ctypes.POINTER(_ArgCmp)]
    lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return lib


def available() -> bool:
    return _lib() is not None and os.uname().machine in ARCHES


@lru_cache(maxsize=1)
def bpf_file() -> Path | None:
    """Derlenmiş BPF programı (bir kez üretilir). bwrap'e açık bir fd olarak verilir."""
    if not available():
        return None
    lib = _lib()
    ctx = lib.seccomp_init(SCMP_ACT_ALLOW)
    if not ctx:
        return None
    try:
        for arch in ARCHES[os.uname().machine][1:]:
            lib.seccomp_arch_add(ctx, arch)  # zaten varsa ya da desteklenmiyorsa hata: önemsiz
        for name in DENY:
            nr = lib.seccomp_syscall_resolve_name(name.encode())
            if nr < 0:
                continue  # bu çekirdek/mimaride yok
            if lib.seccomp_rule_add_array(ctx, _errno(errno.EPERM), nr, 0, None) != 0:
                raise OSError(f"seccomp kuralı eklenemedi: {name}")
        clone = lib.seccomp_syscall_resolve_name(b"clone")
        for flag in CLONE_NS.values():
            cmp = (_ArgCmp * 1)(_ArgCmp(0, SCMP_CMP_MASKED_EQ, flag, flag))
            if lib.seccomp_rule_add_array(ctx, _errno(errno.EPERM), clone, 1, cmp) != 0:
                raise OSError("seccomp clone kuralı eklenemedi")
        clone3 = lib.seccomp_syscall_resolve_name(b"clone3")
        if clone3 >= 0:
            lib.seccomp_rule_add_array(ctx, _errno(errno.ENOSYS), clone3, 0, None)
        d = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
        out = d / f"starfruit-seccomp-{os.getpid()}.bpf"
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            if lib.seccomp_export_bpf(ctx, fd) != 0:
                raise OSError("seccomp_export_bpf başarısız")
        finally:
            os.close(fd)
        return out
    finally:
        lib.seccomp_release(ctx)
