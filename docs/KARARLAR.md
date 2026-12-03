# Kararlar (PoC, Nyx)

Mimari notların asıl kaynağı: `llm-notlar.md` (Yuzuru). Bu dosya sadece PoC sırasında alınan kararları tutar.

## 2026-12-03

- **Sıra:** önce Faz 1 (RE asistanı dikey dilimi), sonra Faz 2 (bellek, otonomi, LoRA).
- **Yer:** her şey `/data/llm` altında (home'da değil).
  - `repo/` kod + eval + dokümanlar (git, push yok)
  - `llama.cpp/` build (release tag'e sabit)
  - `models/` GGUF + SHA256SUMS
  - `refpack/` T1 referans kaynakları + SQLite FTS indeksi
  - `runs/` loglar, eval sonuçları, GPU logu
  - `state/` slot snapshot'ları, trajectory/geri bildirim kaydı (ileride bellek DB)
- **Inference:** llama.cpp `llama-server`, CUDA (sm_89), release `b12932`.
  - Neden: tek kullanıcı + 8GB VRAM + MoE CPU offload seçeneği; prefix cache, slot save/restore,
    JSON şema/gramer, KV quantization hazır. vLLM tek kullanıcıda ve offload'da zayıf.
  - ik_llama.cpp: MoE CPU offload'da daha hızlı olabilir; PoC'de değil, test aşamasında ölçülür.
- **PoC modeli:** `unsloth/Qwen3.5-9B-GGUF` Q4_K_M (Apache-2.0, ~5.7GB, tamamı GPU'da).
  - Kalite ölçütü değil; model config'ten değiştirilebilir.
  - Not: Qwen3.5 hibrit (lineer attention + full attention) → recurrent durum. Prefix cache /
    slot davranışı saf transformer'dan farklı; notlardaki "hibrit/recurrent durum desteği" maddesi
    burada gerçek hayatta görülecek.
  - Orijinal model önce; abliterated/uncensored varyantlar eval setiyle karşılaştırılır.
- **T1 Windows header'ları:** mingw-w64 (etiket: `kaynak: mingw-w64, yeniden yazım`). Gerçek SDK (xwin) sonra.
- **Test verisi:** Nyx host'ta gerçek malware yok. Kendi derlediğimiz snippet'ler, açık örnekler,
  zararsız binary'ler (ör. bir oyun exe'si) kullanılabilir.
- **GPU sıcaklığı:** NVML bu kartta VRAM sıcaklığını vermiyor; LACT veriyor. `tools/gpuwatch.py`
  (user service `llm-gpuwatch`) VRAM eşiğinde llama süreçlerini durdurur (SIGSTOP), soğuyunca devam ettirir.
- **Bildirim:** `~/.claude/hooks/notify.sh` (Claude Code Notification hook + watchdog).
- **Faz 1'de kalıcı kayıt:** sadece trajectory + açık geri bildirim logu (notlar: Seviye 2 ve STaR verisi
  "baştan"). Bellek katmanları (L1-L4) Faz 2'de.

## Sonra bakılacaklar

- **Pseudocode için sert kontrol.** Notlardaki plan: Hex-Rays decode/crypto rutini → Python'a çevir, test
  vektörüyle çalıştır. Şu an çeviriyi model yapıyor (decode eval'i 10/10), harness'ın deterministik bir
  yakalayıcısı yok; asm'deki neg/cwde hatasının aynısı burada da olabilir. Fikir: pseudocode'u Hex-Rays
  `defs.h` makrolarıyla T0'da gcc ile derleyip çalıştırmak (çeviri modelden çıkar). Kontrol akışı olan asm de
  ön analize girmiyor (model emulate_x86'yı kendisi çağırıyor).
- **Model değişince eval yeniden koşulacak.** Bazı ayarlar Qwen3.5-9B'ye özel: sampling değerleri,
  reasoning budget, metin içi araç çağrısı yakalayıcısı, system prompt kuralları 9B'nin hatalarına göre.
  Büyük modelde bazıları gereksiz kalabilir ya da ters tepebilir.
- **Korelasyonlu hata.** Cevabı yazan model iddiaların kontrol kodunu ve yargıcını da yazıyor; büyük modelde
  oran düşer ama yapı aynı kalır. Seçenek: doğrulayıcıyı ayrı (farklı aileden) bir modele vermek.
  Ölçüm: eval raporundaki "doğrulayıcı yanlış alarm / yakalama" satırları.
- **Refpack gerçek Windows SDK değil.** mingw-w64 yeniden yazım; bazı değerler gerçek Windows'tan farklı
  olabilir. Plan: xwin ile gerçek SDK header'ları (tier 4'ün önüne).
