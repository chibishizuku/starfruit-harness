"""Mimari haritasını Obsidian Canvas (JSON Canvas) olarak üretir: docs/mimari.canvas

  python3 docs/mimari_canvas.py

İki harita yan yana: ŞU AN (sadece var olanlar) ve NİHAİ (tahmin; var olanlar + eklenecekler).
Renkler: çerçevesiz = var ve çalışıyor, turuncu = var ama eksik / denenmedi, kırmızı = yok, nihai hâlde olacak.
Mimari değişince bu dosyadaki NODES / EDGES güncellenir, script yeniden çalıştırılır.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OK, PARTIAL, FUTURE = "ok", "partial", "future"
COLOR = {OK: None, PARTIAL: "2", FUTURE: "1"}  # Obsidian: 1 kırmızı, 2 turuncu

# Bölümler: (anahtar, başlık, sütun). Sütun içinde yukarıdan aşağı sıralanır.
SECTIONS = [
    ("if", "Arayüzler", 0),
    ("inf", "Inference (model sunucusu)", 0),
    ("auto", "Otonomi (companion tarafı)", 0),
    ("cfg", "Ayar: mod + persona + telafi", 1),
    ("core", "Çekirdek  orchestrator/asistan/core/", 1),
    ("mem", "Bellek (çekirdek, iki mod ortak)", 1),
    ("pk", "Paketler  packs/", 2),
    ("pkb", "Paket yazım hattı", 2),
    ("learn", "Kayıt + öğrenme döngüsü", 3),
    ("eval", "Eval", 3),
    ("ops", "İşletme / güvenlik", 3),
]

# (id, bölüm, durum, metin)
NODES = [
    # ---- arayüzler
    ("cli", "if", OK, "**CLI `starfruit`**\n- `ask` lock-in (varsayılan)\n- `ask -c` / `!c` companion\n- `!q` hızlı, `!d` derin\n- `scan`, `fb` (geri bildirim)"),
    ("clip", "if", PARTIAL, "**Kısayol istemcisi** `ask-clip.sh`\nclipboard -> soru. Uçtan uca denenmedi"),
    ("shot", "if", FUTURE, "**Ekran görüntüsü + görsel model**\nertelendi; şimdilik ss atmak yeterli"),
    ("remote", "if", PARTIAL, "**Web API** `starfruit web` (anahtarlı)\ntoken'lı, 127.0.0.1; uzaktan = WireGuard IP\nWireGuard ayrı kurulur"),
    ("notify", "if", OK, "**Bildirim** notify-send + inbox\nkendiliğinden mesaj, günde en fazla 3"),
    ("discord", "if", FUTURE, "**Discord ses**\nSTT (Whisper) -> LLM -> TTS\nkullanıcı başına ses akışı, `[isim]:` etiketi\nsadece sen kullanıcı, diğerleri untrusted"),
    # ---- inference
    ("llama", "inf", OK, "**llama-server** (llama.cpp)\nQwen3.5-9B Q4_K_M (PoC)\nprefix cache, KV q8, JSON gramer\nOpenAI uyumlu API -> sunucu değiştirilebilir"),
    ("testsrv", "inf", FUTURE, "**Test: kiralık sunucu**\nbüyük modeller eval ile denenir\nvLLM / SGLang / llama.cpp"),
    ("mac", "inf", FUTURE, "**Hedef: Mac Studio**\n7/24, llama.cpp (Metal) / MLX"),
    ("abl", "inf", FUTURE, "**Orijinal vs abliterated**\nHeretic ile, aynı eval'le ölçülür"),
    ("kvsnap", "inf", PARTIAL, "**KV snapshot** (anahtar: kv_snapshot)\n`starfruit chat --resume`, model değişince atılır\nhız optimizasyonu, süreklilik değil"),
    # ---- otonomi
    ("loop", "auto", PARTIAL, "**Otonom döngü v0** `autonomy.py`\nuyku / hayal / araştırma / mesaj\n`starfruit life tick` (zamanlayıcı), varsayılan kapalı\nYOK: olaylarla uyanma"),
    ("feed", "auto", PARTIAL, "**Taze besleme**\nconfig/autonomy.toml feeds (boş)\nRSS/Atom başlıkları, untrusted"),
    ("limits", "auto", OK, "**Sert sınırlar (kodda)**\nmin. aralık, sessiz saat, mesaj limiti\n\"3 saat sus\", sen yazınca dur\notonomi T1'in üstüne çıkmaz"),
    ("dream", "auto", PARTIAL, "**Hayal kurma** `starfruit journal`\nokunabilir günlük, tekrar kontrolü\nYOK: sleep-time compute (bellek düzenleme,\nolası soruları önceden düşünme)"),
    # ---- ayar
    ("modes", "cfg", OK, "**Modlar** `config.py`\nlock-in: temp 0.6, doğrulama açık, paket re\ncompanion: temp 1.0, paket yok\nweb iki modda açık"),
    ("persona", "cfg", PARTIAL, "**Persona** `config/persona.md`\nşablon hazır, Yuzuru dolduracak\niki modda aynı; tutmazsa LoRA"),
    ("profiles", "cfg", OK, "**Telafiler** `config/profiles.toml`\nsmall (9B, hepsi açık) / large\n`--off X` ile ablation"),
    ("router", "cfg", FUTURE, "**Router** (ihtiyaç ölçülürse)\nzorluk / alan sınıflandırma, effort seçimi\nşimdilik `!q/!d` yeterli"),
    # ---- çekirdek
    ("agent", "core", OK, "**agent.py**\nmesaj kurma (sabitler başta: cache)\naraç döngüsü\npaket kontrollerini çalıştırma\n<harness_check> düzeltme turu"),
    ("packapi", "core", OK, "**pack.py** paket arayüzü\nrules / tools / context / checks / verify"),
    ("ctools", "core", OK, "**Çekirdek araçlar** `tools.py`\nrun_python (T0)\nweb_search, web_fetch (salt okunur)\nörnekteki adreslere gitmez"),
    ("sandbox", "core", OK, "**T0 sandbox** `sandbox.py`\nbwrap + cgroup + seccomp (ret listesi)\nağsız, her seferinde boş"),
    ("shell", "core", OK, "**shell: modelin kendi home'u**\nstate/agent-home -> /home/starfruit, kalıcı\nağsız, host görünmez, iki modda açık"),
    ("t2t3", "core", PARTIAL, "**T2 shell_net, T3 host_shell** (anahtarlı)\nT2: pasta ile ayrı ağ ns + companion\nT3: her komut onaylı + snapshot\nNyx'te açık (features.local.toml)"),
    ("queue", "core", FUTURE, "**Kuyruk / kesme**\nyeni mesaj context'in sonuna\nsen yazınca arka plan GPU'yu bırakır"),
    ("compress", "core", OK, "**Context yönetimi** (5 katman)\nkısalt -> not defteri -> özet compaction\nhedef + son turlar aynen; eşik eval'le"),
    # ---- bellek
    ("l1", "mem", PARTIAL, "**Bellek v0.1** `core/memory.py`\nlock-in: tek satırlık not + anahtar terimler\ncompanion: ham -> günlük özet (consolidate)\nbirleştir, önem düşür, üst sınır\nYOK: çelişki işaretleme"),
    ("l3", "mem", FUTURE, "**L3 kalıcı bilgi (onaylı) + L4 hedefler/günlük**"),
    ("scope", "mem", PARTIAL, "**Kapsam etiketleri**\nre, personal, sensitive, general + untrusted işareti\nlock-in: re+general, companion: general+personal\nsensitive kendiliğinden hiç getirilmez"),
    ("retr", "mem", PARTIAL, "**Getirme**\nFTS5 + yakınlık + önem, mesajın sonuna\npaket anahtarları (refpack'te bilinen semboller)\nnot yoksa \"hatırlamıyorum de\" kuralı\nYOK: embedding benzerliği"),
    ("forget", "mem", PARTIAL, "**Kullanıcı kontrolleri** `starfruit mem`\nlist, forget (kayıt + indeks + trajectory\n+ geri bildirim). YOK: düzenleme, KV/snapshot"),
    # ---- paketler
    ("re", "pk", OK, "**RE paketi** `packs/re/`\nref_search, emulate_x86, emulate_windows,\ncapa_scan, floss_scan, ghidra (decompile),\nradare2, dotnet_inspect\nher çıktı `coverage:` satırıyla biter"),
    ("recontext", "pk", OK, "**RE context: ön analiz**\nasm (döngü/atlama dahil) -> emülatör,\nbyte -> speakeasy, PE -> triyaj\nkapalı mı? bilinmeyen girdi varsa\nsonuç örnek, kontrol dayatılmaz"),
    ("rechecks", "pk", OK, "**RE sert kontroller**\nemülatör çelişkisi, sabit #define,\nvar olmayan sembol"),
    ("reverify", "pk", PARTIAL, "**İddia doğrulayıcı** `claims.py`\nDOĞRULANDI / YANLIŞ / KAYNAKLI / TAHMİN\nkontrol kodunu aynı model yazıyor\n(korelasyonlu hata)"),
    ("refpack", "pk", PARTIAL, "**T1 refpack** (SQLite FTS5)\nIntel SDM 2017, phnt, mingw-w64,\ncapa, ATT&CK. Gerçek SDK yok"),
    ("pseudo", "pk", OK, "**Pseudocode sert kontrol** `run_pseudocode`\nyapıştırılan AYNEN gcc + defs.h\nSonuç çıktıda yoksa düzeltme turu"),
    ("sdk", "pk", FUTURE, "**Gerçek Windows SDK** (xwin)\nmingw yeniden yazımının önüne"),
    ("vmbridge", "pk", FUTURE, "**VM köprüsü**\ngerçek Windows'ta küçük test (kaynak tier 1)"),
    ("dev", "pk", FUTURE, "**dev paketi** (örnek, ara sıra)\nderleyici, testler; doğrulayıcı = testler"),
    ("p3d", "pk", FUTURE, "**3D paketi** (sadece örnek)\nheadless Blender; mesh geçerli mi, ölçüler"),
    ("skills", "pk", OK, "**Skill kütüphanesi** `core/skills.py`\ndizin prompt'ta, içerik `skill` aracıyla\nRE: 3 prosedür; model taslağı onaysız yüklenmez"),
    # ---- paket yazım hattı
    ("authors", "pkb", PARTIAL, "**Kim yazar**\nsen / Claude Code (geliştirirken) /\nlokal model: shell'de dener, skills-draft yazar\n(skill hattı var; paket kodu hattı yok)"),
    ("gate", "pkb", FUTURE, "**Kapı**\ntestler + o paketin eval'i + senin onayın\neval sorularını paketi yazan model yazmaz"),
    # ---- kayıt + öğrenme
    ("traj", "learn", OK, "**Trajectory + geri bildirim**\nstate/trajectories (mod, paket, profil)\n`starfruit fb` iyi/kötü"),
    ("sanit", "learn", PARTIAL, "**Temizleyici** `starfruit sanitize`\nIOC -> yer tutucu, sadece re kapsamı\nkodlanmış IOC tanınmaz: gözden geçir"),
    ("star", "learn", PARTIAL, "**STaR + LoRA** (anahtar: learning)\n`learn star`: doğrulanan denemeler\n`learn train`: TRL/MLX, eğitim hiç koşmadı"),
    ("dpo", "learn", PARTIAL, "**DPO** `fb ID bad --fix`\naçık düzeltme çiftleri -> DPO verisi"),
    ("golden", "learn", OK, "**Kapı + rollback** `learn gate/activate`\nheld-out adapter'lı/adapter'sız; replay karışımı"),
    ("train", "learn", PARTIAL, "**Eğitim** (anahtarlı, denenmedi)\nkiralık GPU: kişisel veri girmez\nMLX: yerel, kişisel veri izinle"),
    # ---- eval
    ("evdev", "eval", OK, "**dev** `auto.jsonl` (73)\nasm, dec, const, pe, sc, trap, syco, lang"),
    ("evheld", "eval", OK, "**held-out** `heldout.jsonl` (43)\nayar yaparken bakılmaz"),
    ("evman", "eval", PARTIAL, "**kavramsal** `manual.jsonl` (10)\ncevapları Claude yazdı, kaba not"),
    ("evrun", "eval", PARTIAL, "**run.py** grader\nbiçim isteği eval'de (telafiden bağımsız)\nyeni dev baseline koşulmadı"),
    ("evmore", "eval", PARTIAL, "**companion seti + --repeat**\ndil, terim, dürüstlük, itiraz, kaynak\nYOK: açıklama kalitesi (elle okunur)"),
    ("tests", "eval", OK, "**tests/** modelsiz testler\nsahte LLM, gerçek sandbox + refpack"),
    # ---- işletme
    ("gpuw", "ops", OK, "**gpuwatch** VRAM ≥97°C durdurur"),
    ("searx", "ops", OK, "**SearXNG** yerel arama 127.0.0.1:8888"),
    ("vm", "ops", FUTURE, "**Malware VM** snapshot + geri dön\n(Nyx host'ta gerçek malware yok)"),
    ("disk", "ops", FUTURE, "**Disk şifreleme** (FileVault vb.)\nhedef makinede"),
]

EDGES = [
    ("cli", "agent", ""), ("clip", "cli", ""), ("shot", "cli", ""), ("remote", "agent", ""),
    ("discord", "agent", "companion"), ("agent", "notify", ""),
    ("modes", "agent", ""), ("persona", "agent", "prefix"), ("profiles", "agent", ""), ("router", "agent", ""),
    ("agent", "llama", "chat API"), ("llama", "testsrv", "model seçimi"), ("testsrv", "mac", ""),
    ("abl", "testsrv", ""), ("kvsnap", "llama", ""),
    ("agent", "ctools", ""), ("ctools", "shell", ""), ("ctools", "sandbox", ""), ("agent", "packapi", ""), ("agent", "t2t3", ""),
    ("agent", "queue", ""), ("agent", "compress", ""),
    ("packapi", "re", ""), ("re", "recontext", ""), ("re", "rechecks", ""), ("re", "reverify", ""),
    ("re", "refpack", ""), ("rechecks", "pseudo", ""), ("refpack", "sdk", ""), ("reverify", "vmbridge", ""),
    ("vmbridge", "vm", ""), ("packapi", "dev", ""), ("packapi", "p3d", ""), ("re", "skills", ""),
    ("authors", "gate", ""), ("gate", "packapi", "yeni paket"),
    ("agent", "l1", "getir / yaz"), ("l1", "l3", ""), ("scope", "retr", ""), ("retr", "agent", ""),
    ("forget", "l1", ""),
    ("loop", "agent", "zamanlayıcı"), ("feed", "loop", ""), ("limits", "loop", ""), ("dream", "l1", "düzenler"),
    ("agent", "traj", ""), ("traj", "sanit", ""), ("sanit", "star", ""), ("traj", "dpo", ""),
    ("star", "train", ""), ("dpo", "train", ""), ("golden", "train", ""), ("train", "llama", "LoRA"),
    ("evrun", "agent", "ölçer"), ("evdev", "evrun", ""), ("evheld", "evrun", ""), ("evman", "evrun", ""),
    ("evmore", "evrun", ""), ("golden", "evheld", ""), ("tests", "agent", ""),
    ("gpuw", "llama", ""), ("searx", "ctools", ""),
]

W, GAP, COLW, PAD, HEAD = 340, 24, 420, 30, 50


def height(text: str) -> int:
    lines = sum(max(1, math.ceil(len(l) / 38)) for l in text.split("\n"))
    return 36 + lines * 24


def build(ox: int, oy: int, include_future: bool, prefix: str, title: str) -> tuple[list, list]:
    nodes, edges, pos = [], [], {}
    col_y = {c: oy + 120 for c in range(4)}
    for key, label, col in SECTIONS:
        items = [n for n in NODES if n[1] == key and (include_future or n[2] != FUTURE)]
        if not items:
            continue
        x, y0 = ox + col * COLW, col_y[col]
        y = y0 + HEAD
        for nid, _, status, text in items:
            h = height(text)
            node = {"id": prefix + nid, "type": "text", "text": text, "x": x + PAD, "y": y, "width": W, "height": h}
            if COLOR[status]:
                node["color"] = COLOR[status]
            nodes.append(node)
            pos[nid] = node
            y += h + GAP
        all_future = all(n[2] == FUTURE for n in items)
        group = {"id": prefix + "g-" + key, "type": "group", "label": label, "x": x, "y": y0,
                 "width": W + 2 * PAD, "height": y - y0 + PAD - GAP}
        if all_future:
            group["color"] = "1"
        nodes.insert(0, group)
        col_y[col] = y + PAD + 60
    legend = ("**Renkler**\n- çerçevesiz: var, çalışıyor\n- turuncu: var ama eksik / denenmedi\n"
              + ("- kırmızı: yok, nihai hâlde olacak (bağlandığı yere okla)" if include_future else ""))
    nodes.append({"id": prefix + "title", "type": "text", "text": f"# {title}", "x": ox, "y": oy,
                  "width": 2 * COLW - 80, "height": 90})
    nodes.append({"id": prefix + "legend", "type": "text", "text": legend, "x": ox + 2 * COLW, "y": oy,
                  "width": 2 * COLW - 80, "height": 110})
    for i, (a, b, label) in enumerate(EDGES):
        if a not in pos or b not in pos:
            continue
        na, nb = pos[a], pos[b]
        if abs(na["x"] - nb["x"]) < 10:
            fs, ts = ("bottom", "top") if na["y"] < nb["y"] else ("top", "bottom")
        else:
            fs, ts = ("right", "left") if na["x"] < nb["x"] else ("left", "right")
        e = {"id": f"{prefix}e{i}", "fromNode": prefix + a, "fromSide": fs, "toNode": prefix + b, "toSide": ts}
        if label:
            e["label"] = label
        if include_future and (dict((n[0], n[2]) for n in NODES)[a] == FUTURE or
                               dict((n[0], n[2]) for n in NODES)[b] == FUTURE):
            e["color"] = "1"
        edges.append(e)
    return nodes, edges


def main() -> None:
    n1, e1 = build(0, 0, False, "now-", "ŞU AN (2026-12-03)")
    n2, e2 = build(4 * COLW + 400, 0, True, "fin-", "NİHAİ HÂL (tahmin) — kırmızılar eklenecek")
    out = Path(__file__).with_name("mimari.canvas")
    out.write_text(json.dumps({"nodes": n1 + n2, "edges": e1 + e2}, ensure_ascii=False, indent=1))
    print(f"{out}: {len(n1) + len(n2)} düğüm, {len(e1) + len(e2)} ok")


if __name__ == "__main__":
    main()
