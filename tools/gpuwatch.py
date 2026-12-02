#!/usr/bin/env python3
"""GPU sıcaklık bekçisi (Nyx / RTX 4060 Laptop).

NVML bu kartta VRAM sıcaklığını vermiyor; LACT veriyor. Bu yüzden `lact cli stats` okunur.

- Her POLL saniyede GPU, hotspot, VRAM sıcaklığı ve güç CSV'ye yazılır.
- VRAM >= WARN  -> bildirim (bir kez, soğuyunca tekrar silahlanır)
- VRAM >= PAUSE -> llama-server süreçleri SIGSTOP (KV cache bellekte kalır), bildirim
- VRAM <= RESUME -> SIGCONT
- state dosyası (runs/gpu-state.json): eval/orkestratör uzun işten önce buna bakıp bekler.

Sadece stdlib. Çalıştır: python3 -I tools/gpuwatch.py
"""
import csv, json, os, re, signal, subprocess, sys, time
from datetime import datetime
from pathlib import Path

GPU_ID = os.environ.get("GPUWATCH_ID", "10DE:28A0-1025:1758-0000:01:00.0")
POLL = float(os.environ.get("GPUWATCH_POLL", "2"))
WARN = int(os.environ.get("GPUWATCH_WARN", "88"))
PAUSE = int(os.environ.get("GPUWATCH_PAUSE", "94"))
RESUME = int(os.environ.get("GPUWATCH_RESUME", "80"))
RUNS = Path(os.environ.get("GPUWATCH_RUNS", "/data/llm/runs"))
NOTIFY = Path.home() / ".claude/hooks/notify.sh"
PROC_NAMES = ("llama-server", "llama-bench", "llama-cli")

TEMP_RE = re.compile(r"(GPU|GPU Hotspot|VRAM): (\d+)")


def read_stats():
    out = subprocess.run(["lact", "cli", "-g", GPU_ID, "stats"], capture_output=True,
                         text=True, timeout=10).stdout
    temps = {k: int(v) for k, v in TEMP_RE.findall(out)}
    clk = re.search(r"VRAM Clockspeed: (\d+)", out)
    try:
        pw = subprocess.run(["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                            capture_output=True, text=True, timeout=10).stdout.strip()
        power = float(pw)
    except (ValueError, subprocess.SubprocessError):
        power = None
    return {"gpu": temps.get("GPU"), "hotspot": temps.get("GPU Hotspot"), "vram": temps.get("VRAM"),
            "vram_clk": int(clk.group(1)) if clk else None, "power_w": power}


def target_pids():
    pids = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                if (p / "comm").read_text().strip() in PROC_NAMES:
                    pids.append(int(p.name))
            except OSError:
                pass
    return pids


def signal_all(sig):
    for pid in target_pids():
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def notify(msg):
    subprocess.run([str(NOTIFY), msg], check=False)


def main():
    RUNS.mkdir(parents=True, exist_ok=True)
    log = RUNS / f"gpu-{datetime.now():%Y%m%d}.csv"
    state_file = RUNS / "gpu-state.json"
    new = not log.exists()
    f = open(log, "a", newline="")
    w = csv.writer(f)
    if new:
        w.writerow(["time", "gpu", "hotspot", "vram", "vram_clk", "power_w", "state"])
    state, warned, peak = "ok", False, 0
    # Çıkışta durdurulmuş süreç bırakma.
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: (signal_all(signal.SIGCONT), sys.exit(0)))
    while True:
        try:
            st = read_stats()
        except subprocess.SubprocessError:
            time.sleep(POLL)
            continue
        v = st["vram"]
        if v is not None:
            peak = max(peak, v)
            if state == "ok" and v >= PAUSE:
                state = "paused"
                signal_all(signal.SIGSTOP)
                notify(f"VRAM {v}°C ≥ {PAUSE}: llama süreçleri durduruldu, {RESUME}°C altında devam")
            elif state == "paused" and v <= RESUME:
                state = "ok"
                signal_all(signal.SIGCONT)
                notify(f"VRAM {v}°C: devam ediliyor")
            if not warned and v >= WARN:
                warned = True
                notify(f"VRAM {v}°C ≥ {WARN} uyarı eşiği")
            elif warned and v <= RESUME:
                warned = False
        w.writerow([datetime.now().isoformat(timespec="seconds"), st["gpu"], st["hotspot"], v,
                    st["vram_clk"], st["power_w"], state])
        f.flush()
        state_file.write_text(json.dumps({**st, "state": state, "peak_vram": peak,
                                          "time": time.time()}))
        time.sleep(POLL)


if __name__ == "__main__":
    main()
