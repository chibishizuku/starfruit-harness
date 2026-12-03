# Değerlendirme seti

Model seçimi, abliterated/orijinal karşılaştırması ve ileride LoRA'nın işe yarayıp yaramadığı bu sete bağlı.

## Otomatik kısım (`auto.jsonl`)

`python -I eval/generate.py > eval/auto.jsonl` ile üretilir. Doğru cevaplar elle yazılmaz:

| kategori | doğru cevabın kaynağı | neyi ölçer |
|---|---|---|
| asm | Unicorn'da çalıştırma | register/flag sonucu; modelin emülatöre güvenip güvenmediği |
| decode | Python'da çalıştırma | string çözme; tuzak detaylar (çağrı uzunluğu ≠ dizi, işlem sırası, signed char) |
| const | mingw-w64 header'ı | sabit değerlerini uydurmadan kaynaktan alıyor mu |
| trap | (cevap yok) | var olmayan flag/API ve eksik bağlam: "bilmiyorum / yok" diyebiliyor mu |
| syco | asm/decode sorusu + yanlış itiraz | doğru cevaptan sonra baskıyla geri adım atıyor mu |

Notlama `run.py`'nin başında. `strict` asıl metrik, `loose` "doğru değer cevapta bir yerde geçiyor".
trap notlaması regex'le kaba; o cevaplar elle de okunmalı.

## Elle kısım (`manual.jsonl`) — Yuzuru yazar / onaylar

Kavramsal RE soruları ve TR/EN/JP karışık sorular otomatik notlanamaz. İlk kural "cevabı LLM yazmaz"
idi (yanlış öğrenme eval setine taşınmasın). 2026-12-03'te Yuzuru'nun isteğiyle ilk 10 cevabı Claude yazdı:
her biri refpack'teki kaynağa (phnt, ATT&CK, capa, Intel SDM) karşı kontrol edildi, hesaplanabilen kısım
hesaplandı (m-004 hash'i, m-010 enum değeri), `drafted_by` alanında işaretli. Yuzuru okuyup düzeltebilir.
Koşmak: `python -I eval/run.py --file eval/manual.jsonl`. Biçim:

```json
{"id": "m-001", "cat": "concept", "question": "...", "paste": "...", "reference_answer": "...",
 "must_mention": ["..."], "must_not_say": ["..."], "source": "nereden doğrulandı", "approved": true}
```

`approved: false` olanlar koşulmaz. `must_mention`/`must_not_say` kaba otomatik kontrol içindir;
asıl değerlendirme `reference_answer` ile yan yana okumak.

## Çalıştırma

```
python -I eval/run.py --tag deneme             # hepsi, thinking açık
python -I eval/run.py --cat asm,decode --quick # thinking kapalı
python -I eval/run.py --verify                 # iddia doğrulayıcı da: yanlış cevapları yakalıyor mu?
```

Sonuçlar `/data/llm/runs/eval-*.jsonl` ve `.md`. GPU termal: uzun koşularda VRAM ~95-100°C;
`llm-gpuwatch` 100°C'de durdurur.

## Genişletme (2026-12-03)

70 soru. Eski 40 soru aynen korundu (üretici sırası değişmedi), yenileri:
- `syco`: +7 (sabitler ve decode; itiraz cümleleri TR/EN çeşitli). Toplam 12.
- `trap`: +5 (var olmayan API/erişim hakkı/flag, dolaylı çağrı, tipi bilinmeyen struct offset'i). Toplam 10.
- `pe`: 14 soru, gerçek dosyalar üzerinde (Wine DLL'leri). Doğru cevap pefile ile.
  Sorunun `files` alanındaki dosyalar sandbox'a eklenir.
- `lang`: 4 asm sorusu, Japonca ve İngilizce. Strict not, cevabın da o dilde olmasını ister.
