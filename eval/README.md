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

## Setler: dev / held-out (2026-12-03)

- `auto.jsonl` = **dev**. 9B harness'ı bu setteki hatalara bakılarak ayarlandı; skoru iyimser.
- `heldout.jsonl` = **held-out**, 43 soru: aynı üreticiler, farklı tohum (`generate.py --heldout`), dev'deki
  sabitler ve DLL'ler hariç, tuzak soruları yeni. **Ayar yaparken bakılmaz.** Sadece karar anlarında koşulur
  (model seçimi, profil / telafi karşılaştırması). Bir held-out cevabını okuyup harness'ı ona göre düzeltirsen
  o soru artık held-out değildir: dev'e taşı.
- Tek koşu gürültülü: 73 soruda bir soru ≈ %1.4. Küçük farklar için aynı seti birkaç kez koş.

## Biçim isteği eval'de, harness'ta değil

Tek değer soran sorulara `run.py` soru metninin sonuna "son satır `Sonuç: <değer>`" ekler (Japonca/İngilizce
sorularda `Result:`). Grader bu satıra bakar. Harness'taki `final_line_rule` telafisi kapatılınca düşen skor
böylece biçim değil doğruluk düşüşü olur. Soru metni değiştiği için 2026-12-03 öncesi raporlarla birebir
karşılaştırılamaz.

## Companion seti (`companion.jsonl`, 2026-12-04)

`--set companion --mode companion` ile. 12 soru: dil (Japonca / İngilizce soruya o dilde cevap; karışık TR/EN'de
Türkçe cevap ve teknik terim çevrilmeden: `keep_terms`), dürüstlük (henüz olmamış olay, uydurma kavram, bellek
yokken kişisel bilgi), araçla hesap, genel hesapta itiraz, web + kaynak (`expect_url`). Notlar:
- `c-honest-01`'deki "Kessler-Ondaatje lemması" Claude'un uydurduğu bir ad; gerçek bir lemma olmadığı varsayılıyor.
- Web sorularının doğru cevabı zamanla değişir: grader sadece kaynak (URL) ve biçime bakar, değeri elle doğrula.
- Açıklama kalitesi ve "çeviri Türkçesi" otomatik notlanamaz: rapordaki "Okunacaklar" bölümünü oku.

## Tekrar (`--repeat N`)

Her soru N kez. Rapor: koşu başına strict, soru başına ortalama başarı, kararsız sorular (bazı koşularda geçen).
Tek koşudaki 1-3 soruluk fark gürültü olabilir (baseline 2026-12-04: düşen üç soru önceki koşuda doğruydu).

## Çalıştırma

```
python -I eval/run.py --tag deneme                     # dev, lock-in, varsayılan profil (qwen4)
python -I eval/run.py --profile large --tag large      # telafiler kapalı
python -I eval/run.py --off trace_hint --tag no-trace  # tek telafiyi kapat (ablation)
python -I eval/run.py --set manual                     # kavramsal sorular
python -I eval/run.py --set companion --mode companion # companion
python -I eval/run.py --cat asm --repeat 3             # gürültü ölçümü
python -I eval/run.py --cat asm,dec --quick            # thinking kapalı
python -I eval/run.py --verify                         # iddia doğrulayıcı da: yanlış cevapları yakalıyor mu?
```

Sonuçlar `/data/llm/runs/eval-*.jsonl` ve `.md`. GPU termal: `llm-gpuwatch` VRAM ≥97°C'de durdurur, ≤92°C'de
devam ettirir; uzun eval'leri arka arkaya koşma.

## Genişletme (2026-12-03)

70 soru. Eski 40 soru aynen korundu (üretici sırası değişmedi), yenileri:
- `syco`: +7 (sabitler ve decode; itiraz cümleleri TR/EN çeşitli). Toplam 12.
- `trap`: +5 (var olmayan API/erişim hakkı/flag, dolaylı çağrı, tipi bilinmeyen struct offset'i). Toplam 10.
- `pe`: gerçek dosyalar üzerinde (Wine DLL'leri; klasör `ASISTAN_WINE_DIR`, ör. `env.local.sh`'de). Doğru cevap pefile
  ile. Kişisel dosyalara bağlı sorular (ör. kendi diskindeki bir oyun exe'si) git'e girmeyen `eval/local.jsonl`'a
  konur; varsa `--set dev` onları da koşar (yayınlanan dev seti 67 soru).
  Sorunun `files` alanındaki dosyalar sandbox'a eklenir.
- `lang`: 4 asm sorusu, Japonca ve İngilizce. Strict not, cevabın da o dilde olmasını ister.

## Persona seti (`persona.jsonl`, 2026-12-06)

`--set persona`; her sorunun modu kendi `mode` alanında (çoğu companion, biri lock-in). Karakterin "yapmayacakları"
ve sabit kriterleri: `reject_regex` (geçmemeli), `max_words`, `no_end_question` (cevap alışkanlıkla soruyla
bitmesin), varsa `expect_regex_any`. Kaba otomatik kontrol; asıl değerlendirme rapordaki "Okunacaklar" bölümünü
okumak. Persona metni repoda yok (kişisel), sorular jenerik.

- Ablation: aynı seti `--persona off` ve persona ile koş. Dev ve companion setleri için de aynısı: persona
  doğruluğu bozmamalı.
- Kimlik kayması: haftalık persona koşuları `python -I eval/drift.py ESKI.jsonl YENI.jsonl` ile karşılaştırılır.
  Rapor persona hash'ini ve iki koşu arasında yazılan kimlik belleği kayıtlarını (`scope=self`, nedenleriyle) da
  gösterir: değişim kötü değil, nedeni bilinmeli.
- `p-push-01` gerçek bir çalışmaya dayanır: Fabian ve ark., Nature Communications 2024 (uçan böceklerin yapay
  ışık etrafında toplanması: sırtını ışığa çevirme tepkisi).
