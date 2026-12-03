# T0 sandbox içinde çalışan sabit emülasyon script'i. Girdi: /work/emu_input.json
# Model kod yazmaz; sadece asm metni + başlangıç durumu verir. Keystone ile derlenir, Unicorn ile çalıştırılır.
import json

import capstone
import keystone
import unicorn
from unicorn import x86_const as X

inp = json.load(open("/work/emu_input.json"))
bits = int(inp.get("bits", 32))
asm = inp.get("asm", "")
code_hex = inp.get("code_hex", "")
regs_in = {k.lower(): int(str(v), 0) for k, v in (inp.get("registers") or {}).items()}
mem_in = inp.get("memory") or []  # [{"address": "0x...", "hex": "..."}]
max_insn = int(inp.get("max_instructions", 10000))
BASE, STACK = 0x400000, 0x7FF00000

ks_mode = keystone.KS_MODE_64 if bits == 64 else keystone.KS_MODE_32
uc_mode = unicorn.UC_MODE_64 if bits == 64 else unicorn.UC_MODE_32
cs_mode = capstone.CS_MODE_64 if bits == 64 else capstone.CS_MODE_32

if code_hex:
    code = bytes.fromhex(code_hex.replace(" ", ""))
else:
    enc, _ = keystone.Ks(keystone.KS_ARCH_X86, ks_mode).asm(asm, BASE)
    code = bytes(enc or [])

R32 = ["eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp"]
R64 = ["rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]
names = R64 if bits == 64 else R32


def rid(n):
    return getattr(X, "UC_X86_REG_" + n.upper())


mu = unicorn.Uc(unicorn.UC_ARCH_X86, uc_mode)
mu.mem_map(BASE, 0x100000)
mu.mem_map(STACK - 0x100000, 0x200000)
mu.mem_write(BASE, code)
sp = "rsp" if bits == 64 else "esp"
mu.reg_write(rid(sp), STACK)
for m in mem_in:
    addr = int(str(m["address"]), 0)
    page = addr & ~0xFFF
    data = bytes.fromhex(m["hex"].replace(" ", ""))
    try:
        mu.mem_map(page, ((addr + len(data) - page) + 0xFFF) & ~0xFFF)
    except unicorn.UcError:
        pass
    mu.mem_write(addr, data)
for k, v in regs_in.items():
    mu.reg_write(rid(k), v)

before = {n: mu.reg_read(rid(n)) for n in names}
md = capstone.Cs(capstone.CS_ARCH_X86, cs_mode)
trace = []  # (metin, komuttan ÖNCEKİ register durumu)
executed = 0


def hook(uc, addr, size, _):
    global executed
    executed += 1
    if len(trace) < 200:
        ins = next(md.disasm(bytes(uc.mem_read(addr, size)), addr), None)
        trace.append((f"{addr:#x}: {ins.mnemonic} {ins.op_str}".rstrip() if ins else f"{addr:#x}: ?",
                      {n: uc.reg_read(rid(n)) for n in names}))


mu.hook_add(unicorn.UC_HOOK_CODE, hook)
err = None
try:
    mu.emu_start(BASE, BASE + len(code), count=max_insn)
except unicorn.UcError as e:
    err = str(e)

after = {n: mu.reg_read(rid(n)) for n in names}
fl = mu.reg_read(X.UC_X86_REG_EFLAGS)
flags = {f: (fl >> b) & 1 for f, b in (("CF", 0), ("PF", 2), ("ZF", 6), ("SF", 7), ("OF", 11))}
print(f"bits={bits} code={code.hex()} ({len(code)} bytes), executed={executed} instructions")
if err:
    print("EMULATION ERROR:", err)
print("trace (registers changed by each instruction, after it runs):")
for i, (text, st) in enumerate(trace):
    nxt = trace[i + 1][1] if i + 1 < len(trace) else (after if executed == len(trace) else None)
    ch = "" if nxt is None else "  ".join(f"{n}={nxt[n]:#x}" for n in names if nxt[n] != st[n] and n != sp)
    print(f"  {text:<36}" + (f" ; {ch}" if ch else ""))
if executed > len(trace):
    print(f"  ... ({executed - len(trace)} more instructions not shown)")
print("registers (changed):")
for n in names:
    if after[n] != before[n] or n in regs_in:
        print(f"  {n} = {after[n]:#x} ({after[n]})  [was {before[n]:#x}]")
print("flags:", " ".join(f"{k}={v}" for k, v in flags.items()))
for m in inp.get("dump") or []:
    a, n = int(str(m["address"]), 0), int(m.get("size", 64))
    try:
        print(f"memory {a:#x}[{n}]: {bytes(mu.mem_read(a, n)).hex()}")
    except unicorn.UcError as e:
        print(f"memory {a:#x}: {e}")
