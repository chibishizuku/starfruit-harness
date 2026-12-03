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
# Yapıştırmada tanımı olmayan atlama hedefleri: harness kodun sonuna bir ayırıcı `nop` (doğal son) ve her hedef
# için birer `nop` ("snippet'ten çıkış") ekler. i. çıkışın adresi = son - len(exits) + i.
exits = inp.get("exits") or []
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


# ---------------------------------------------------------------- girdi takibi
# Sonuç "kapalı" mı: kod sadece kendi yazdığı register / belleği mi okudu? Okumadığı bir başlangıç değerine
# (0 varsayılan register, verilmemiş bellek) bağlıysa son değerler sadece o varsayım için geçerli.
FAM = {}
for f in "abcd":
    FAM.update({f"r{f}x": (f, 0xFF), f"e{f}x": (f, 0x0F), f"{f}x": (f, 0x03), f"{f}l": (f, 0x01), f"{f}h": (f, 0x02)})
for f in ("si", "di", "bp", "sp"):
    FAM.update({f"r{f}": (f, 0xFF), f"e{f}": (f, 0x0F), f: (f, 0x03), f"{f}l": (f, 0x01)})
for i in range(8, 16):
    FAM.update({f"r{i}": (f"r{i}", 0xFF), f"r{i}d": (f"r{i}", 0x0F), f"r{i}w": (f"r{i}", 0x03), f"r{i}b": (f"r{i}", 0x01)})
init = {"sp": 0xFF}  # stack işaretçisini harness kurar
for k in regs_in:
    if k in FAM:
        fam, m = FAM[k]
        init[fam] = init.get(fam, 0) | (0xFF if m == 0x0F else m)
known_mem = set()  # kodun kendisi, verilen bellek ve kodun yazdığı baytlar: okunması girdi değil
input_regs, input_mem, auto_pages = [], [], []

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
    known_mem.update(range(addr, addr + len(data)))
known_mem.update(range(BASE, BASE + len(code)))
for k, v in regs_in.items():
    mu.reg_write(rid(k), v)

before = {n: mu.reg_read(rid(n)) for n in names}
md = capstone.Cs(capstone.CS_ARCH_X86, cs_mode)
md.detail = True
trace = []  # (metin, komuttan ÖNCEKİ register durumu)
executed = 0
END = BASE + len(code) - (len(exits) + 1 if exits else 0)  # doğal son (ayırıcı nop'un adresi)
EXIT_AT = {END + 1 + i: name for i, name in enumerate(exits)}
left_via = None


def track_regs(ins):
    reads, writes = ins.regs_access()
    rn = [md.reg_name(r) for r in reads]
    wn = [md.reg_name(r) for r in writes]
    same = ins.mnemonic in ("xor", "sub", "sbb", "pxor") and len(ins.operands) == 2 and \
        ins.op_str.split(",")[0].strip() == ins.op_str.split(",")[1].strip()  # sıfırlama deyimi: okuma sayılmaz
    if not same:
        for r in rn:
            if r in FAM:
                fam, m = FAM[r]
                if m & ~init.get(fam, 0) and r not in input_regs:
                    input_regs.append(r)
    for r in wn:
        if r in FAM:
            fam, m = FAM[r]
            init[fam] = init.get(fam, 0) | (0xFF if (m == 0x0F and bits == 64) or m == 0xFF else m)


def hook(uc, addr, size, _):
    global executed, left_via
    if addr in EXIT_AT:
        left_via = EXIT_AT[addr]
        uc.emu_stop()
        return
    executed += 1
    ins = next(md.disasm(bytes(uc.mem_read(addr, size)), addr), None)
    if ins is not None:
        track_regs(ins)
    if len(trace) < 120:
        trace.append((f"{addr:#x}: {ins.mnemonic} {ins.op_str}".rstrip() if ins else f"{addr:#x}: ?",
                      {n: uc.reg_read(rid(n)) for n in names}))


def on_unmapped(uc, access, addr, size, value, _):
    page = addr & ~0xFFF
    uc.mem_map(page, 0x1000)  # verilmemiş bellek: sıfır baytlarla açılır, okunursa girdi sayılır
    auto_pages.append(page)
    return True


def on_read(uc, access, addr, size, value, _):
    unknown = [a for a in range(addr, addr + size) if a not in known_mem]
    if unknown and len(input_mem) < 16:
        input_mem.append(addr)


def on_write(uc, access, addr, size, value, _):
    known_mem.update(range(addr, addr + size))


mu.hook_add(unicorn.UC_HOOK_CODE, hook)
mu.hook_add(unicorn.UC_HOOK_MEM_READ_UNMAPPED | unicorn.UC_HOOK_MEM_WRITE_UNMAPPED, on_unmapped)
mu.hook_add(unicorn.UC_HOOK_MEM_READ, on_read)
mu.hook_add(unicorn.UC_HOOK_MEM_WRITE, on_write)
err = None
try:
    mu.emu_start(BASE, END, count=max_insn)
except unicorn.UcError as e:
    err = str(e)
hit_limit = executed >= max_insn and left_via is None
after_pc = mu.reg_read(X.UC_X86_REG_RIP if bits == 64 else X.UC_X86_REG_EIP)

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
if left_via:
    print(f"exit: left the pasted code by jumping to `{left_via}` (not defined in the paste); values are at that point")
if hit_limit:
    print(f"stopped: instruction limit ({max_insn}) reached; a loop count may depend on unknown input")
closed = not (input_regs or input_mem or hit_limit or err)
if closed:
    print("inputs: closed (the result does not depend on any unknown initial value)")
else:
    why = []
    if input_regs:
        why.append("reads initial " + ", ".join(input_regs) + " (not set by the code; assumed 0)")
    if input_mem:
        why.append("reads memory not provided at " + ", ".join(f"{a:#x}" for a in input_mem[:6]) + " (assumed zero bytes)")
    if hit_limit:
        why.append("did not finish")
    if err:
        why.append("emulation error")
    print("inputs: NOT closed: " + "; ".join(why) + ". The values below hold only for these assumed inputs.")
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
