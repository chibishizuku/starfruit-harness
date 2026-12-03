# Devir: Faz 1 sonu durumu (2026-12-03)

> **Güncelleme (2026-12-03 gece):** "Sıradaki karar" bölümü uygulandı: çekirdek + RE paketi, lock-in /
> companion modları, telafi profilleri, held-out set. Ayrıntı: `KARARLAR.md` son bölüm, `MIMARI.md`.
> Notların güncel hâli: `~/Downloads/llm-notlar-v2.md`. Aşağıdaki "RE modu / genel mod" adları eski.

Yeni oturum için. Önce şunlar okunur: `~/Downloads/llm-notlar-v2.md` (asıl kaynak), `docs/KARARLAR.md`,
`docs/MIMARI.md`, `eval/README.md`. Bu doküman onların özeti değil; durum, açıklar ve sıradaki karar.

## Durum

PoC Nyx'te, her şey `/data/llm` altında, repo `/data/llm/repo` (lokal git, push yok). Model Qwen3.5-9B
Q4_K_M, sadece PoC: kalite ölçütü değil (notlar: "PoC = mimarinin çalıştığını göstermek").

Faz 1 maddeleri (notlar) ve karşılığı:

| madde | durum |
|---|---|
| tek model, prefix cache | var (llama.cpp, KV q8) |
| T0 sandbox: Python, Unicorn, speakeasy, capa, FLOSS | var (bwrap + cgroup; capa/FLOSS yavaş → önbellek + `asistan scan`) |
| doğrulandı / tahmin etiketi | var (`claims.py`) |
| kavramsal iddialar için kaynak doğrulaması | var (refpack + yargıç; sabitlerde deterministik `#define` karşılaştırması) |
| T1 refpack | Intel SDM (2017), phnt, mingw-w64, capa kuralları, ATT&CK. Gerçek SDK yok |
| RE doğruluk seti 50-100 | 73 otomatik soru; kavramsal kısım boş (aşağıda) |
| genel sorular: aynı model + web + kaynak | kuruldu (`ask -g`, yerel SearXNG), **modelle hiç denenmedi** |
| kısayol istemcisi | `tools/ask-clip.sh` var, **uçtan uca denenmedi** |

Son eval (73 soru): 72/73 strict. Kaynak: `runs/eval-20261203-1720-v4-73.md` + düzeltme sonrası tekrarlar
`runs/eval-20261203-1912-v4-fix.md`, `runs/eval-20261203-2010-v4-fix2.md`. Tek soru koşusu, rastgelelik ölçülmedi.

## Faz 1'de atlananlar (yeni oturumda kontrol edilecek)

1. **Genel mod modelle denenmedi**, eval'de genel soru yok. Notlardaki "geniş bilgi + akıl yürütme" ve
   "TR/EN/JP karışık" (çeviri Türkçesi) ölçülmüyor.
2. **Kısayol istemcisi** uçtan uca denenmedi (ekrandaki kodu sorma, RE asistanının ilk amacı).
3. **Kaynak sırasındaki 1. katman** ("gerçek Windows'ta test, VM'de") yok; VM köprüsü gerekir.
4. **Trajectory temizleyici** yok; kayıtlar `sanitized: false`. LoRA'dan (Faz 2) önce şart.
5. **Pseudocode için sert kontrol** yok: çeviriyi model yapıyor. Fikir: Hex-Rays çıktısını `defs.h` ile T0'da
   gcc'yle derleyip çalıştırmak. Eval'de itirazdan sonra decode'u bozduğu görüldü (syco-dec-00).
6. **Gerçek Windows SDK** (xwin) yok; mingw yeniden yazım.
7. **Kavramsal eval**: `eval/manual.jsonl`'da 10 soru adayı var (Claude sadece soruyu yazdı, kaynak
   işaretçisiyle). Referans cevapları Yuzuru yazacak; LLM yazmaz (eval setine yanlış öğrenme taşınmasın).
8. **Doğrulayıcının dosya iddiaları**: modelin yazdığı kontrol kodları sık hatalı (yanlış alarm,
   "kontrol edilemedi"). Korelasyonlu hata sorunu sürüyor.

## Öğrenilen: 9B'de ne işe yaradı

Kuralı prompt'a yazmak işe yaramadı; işe yarayan her düzeltme harness'ın deterministik bir kontrolle yakalayıp
geri beslemesiydi (notlar: "yumuşak karar modelde, sert sınır kodda"): emülatör çelişkisi + sapan komutu
gösteren iz, var olmayan sembol, sabitte `#define` karşılaştırması, harness'ın koştuğu ön analizler, cevap
dilinin tespiti. 9B kavramsal yargıda zayıf: bir oyun exe'sinde DRM sarmalayıcısına yine "crack edilmiş" dedi.

## Sıradaki karar: mimariyi paketlere ayırmak

Soru (Yuzuru): Hedef büyük bir model olacaksa Faz 1'i RE'ye gömmek yerine daha basit ve esnek tutmak daha
mantıklı değil mi? Claude nasıl yapıyor?

Claude'un yaptığı: az ve genel araç (shell, dosya, arama) + ajan olarak eğitilmiş büyük model + gerektiğinde
yüklenen skill'ler (talimat dokümanı; yetenek eklemez, prosedür ekler) + her adımda çıktıyı kontrol etmek.
"Çalıştır, doğrula" kalıbı aynı; büyük modelde kalıp modelin içinde, 9B'de kodda.

Bugünkü harness iki parçadan oluşuyor:

- **9B koltuk değnekleri** (büyük modelde muhtemelen gereksiz): ön analizi zorla koşturmak, metin içi araç
  çağrısı / boş cevap yakalayıcıları, cevap dili ipucu, `Sonuç:` satırı dayatması, adım adım iz mesajları.
- **Modelden bağımsız değerli olanlar** (kalmalı): sandbox ve yetki seviyeleri (güvenlik: uncensored model,
  malware string'leri), hesaplanabilir iddiaların deterministik kontrolü (büyük modeller de kafadan hex'te
  yanılır; "en büyük risk yanlış öğrenmek"), lokal refpack, eval seti.

Önerilen yön: RE'yi harness'ın içinden çıkarıp pakete dönüştürmek.

```
çekirdek: ajan döngüsü + sandbox (T0-T3) + doğrulama kancaları + bellek + eval altyapısı
paketler: RE  = araçlar (pefile, capa, emülatörler) + skill'ler + doğrulayıcılar + eval
          dev = araçlar (derleyici, test) + skill'ler + doğrulayıcı (testler)
          3D  = araçlar (headless Blender, Python API) + skill'ler + doğrulayıcı (mesh geçerli mi,
                ölçüler, kapalı yüzey; render → görsel model)
```

Skill'ler (yumuşak) ile harness kontrolleri (sert) rakip değil: skill yol gösterir, kontrol doğruluğu
garanti eder. Notlardaki "Seviye 1: beceri kütüphanesi" ve "araç öğrenme: --help → dene → beceri notu yaz →
testle doğrula → kütüphaneye ekle" bu paket yapısına oturuyor.

Hangi koltuk değneğinin atılacağına sezgi değil eval karar verir: hedef model kiralık sunucuda aynı eval'le
koşulur, değnekler tek tek kapatılır, skor düşmüyorsa o değnek gereksizdir. Hedef model de bu ölçümle
seçilir (notlar: "aday modeller ... değerlendirme setiyle, test aşamasında").

Faz 2 (bellek, otonomi, LoRA) notlarda "deney" olarak tanımlı. Yoldaş tarafı var ama bellek RE'ye de hizmet
ediyor ("InterlockedCompareExchange ile ilgili bir şey sormuştun"). Paket ayrımı Faz 2'den önce yapılırsa
bellek de çekirdeğe girer, paketler ondan yararlanır.

## Sabah (GPU) kontrol listesi (2026-12-04)

Gece GPU'suz yazılanlar gerçek modelle hiç denenmedi. Sırayla, aralarda VRAM'e bakarak:

```sh
systemd-run --user --unit=llm-server /data/llm/repo/tools/serve.sh
python -I eval/run.py --verify --tag baseline2               # tam dev baseline (~1.5 saat); karşılaştır: eval-*-baseline-paket
python -I eval/run.py --set companion --mode companion --tag comp1
python -I eval/run.py --set manual --tag manual1              # kavramsal; "Okunacaklar"ı oku
asistan life on && asistan life tick && asistan journal       # birkaç tick: ne karar veriyor?
asistan ask "bu ne yapıyor?" < pseudocode.txt                  # run_pseudocode'u model kullanıyor mu?
asistan ask -f ornek.dll "fonksiyonları listele, DllMain'i decompile et"   # ghidra aracı
```

Bakılacaklar: model yeni araçları (run_pseudocode, ghidra, notes, skill) çağırıyor mu; doğrulayıcının "?"
etiketleri; otonomi kararlarının makullüğü; uzun bir görevde sıkıştırma/özet notları.

## İşletme

```sh
cd /data/llm/repo && . ./env.sh
systemd-run --user --unit=llm-gpuwatch -E GPUWATCH_WARN=96 -E GPUWATCH_PAUSE=97 -E GPUWATCH_RESUME=92 \
  python3 -I /data/llm/repo/tools/gpuwatch.py
systemd-run --user --unit=llm-server /data/llm/repo/tools/serve.sh
systemd-run --user --unit=llm-searx /data/llm/repo/tools/searx.sh      # web araması (iki mod)
asistan ask "soru" < yapıştırma.txt     # lock-in + RE; -f DOSYA, --clip, -c (companion), !q/!d/!v/!c önekleri
asistan ask --profile large --off ...   # telafi profili (config/profiles.toml)
asistan scan DOSYA                      # capa + FLOSS önceden (büyük exe'de ~5-10 dk)
python -I eval/run.py --verify --tag x  # dev seti, tam eval ~1.5 saat GPU: arka arkaya koşma
python -I eval/run.py --set heldout     # sadece karar anlarında
python -I -m pytest -q tests            # modelsiz testler (GPU yok)
```

Kısıtlar (Yuzuru):
- **GPU:** watchdog VRAM eşiğinde durdurur. Uzun GPU işlerini arka arkaya koşma, iş bitince sunucuyu kapat.
- Her şey `/data` altında, home'da değil. İndirmelerde düşük paralellik (zayıf modem).
- Git kimliği chibishizuku/noreply; push yok.
- Nyx'te gerçek malware yok (VM'de). Sudo gereken işleri Yuzuru yapar.
