# Sandbox'taki kontrol/analiz kodları için hazır yardımcılar (/work/re_helpers.py olarak konur).
# Model Unicorn/Keystone API'sini sık sık yanlış hatırlıyor; bu fonksiyonlar doğru kullanımı sabitler.
import keystone
import unicorn
from unicorn import x86_const as X

R32 = ["eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp"]
R64 = ["rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]


def emulate(asm: str, bits: int = 32, registers: dict | None = None) -> dict:
    """Intel sözdizimli asm'i çalıştırır; son register değerlerini ve 'eflags'ı dict olarak döndürür.
    emulate("mov eax, 5\\nshl eax, 2")["eax"] == 20"""
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_64 if bits == 64 else keystone.KS_MODE_32)
    code = bytes(ks.asm(asm, 0x400000)[0] or [])
    mu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_64 if bits == 64 else unicorn.UC_MODE_32)
    mu.mem_map(0x400000, 0x100000)
    mu.mem_map(0x7FE00000, 0x200000)
    mu.mem_write(0x400000, code)
    names = R64 if bits == 64 else R32
    mu.reg_write(getattr(X, "UC_X86_REG_" + ("RSP" if bits == 64 else "ESP")), 0x7FF00000)
    for k, v in (registers or {}).items():
        mu.reg_write(getattr(X, "UC_X86_REG_" + k.upper()), int(str(v), 0))
    mu.emu_start(0x400000, 0x400000 + len(code))
    out = {n: mu.reg_read(getattr(X, "UC_X86_REG_" + n.upper())) for n in names}
    out["eflags"] = mu.reg_read(X.UC_X86_REG_EFLAGS)
    return out
