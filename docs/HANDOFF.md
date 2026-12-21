# Devir

> Development handoff; mostly written in Turkish, with a current-status note at the top. English entry points:
> [../README.md](../README.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

> **Güncel (2026-12-21):** komut `mirai`; ana motor **Strata** (varsayılan 96K, RE için
> `--context 128k`, `tools/serve.sh`); llama.cpp fallback `tools/serve-llama.sh`. Persona adı
> **Mirai v1.0.0**; çekirdek domain-neutral, RE ilk pack. Bellek çalışma scope'u `lockin` (eski
> `re` alias), pack guard'ı `Pack.memory_guard`. `mirai chat` inline prompt_toolkit (Ctrl+V görsel,
> history, completion, status bar; full-screen/browser UI yok) ve açılışta mascot + kaynak
> başlığı (`banner.py`, `mascot.svg`). Kullanıcıya görünen CLI/help/status etiketleri İngilizce;
> cevap işareti `Result:` (eski `Sonuç:` hâlâ kabul edilir). Güncel mimari:
> [ARCHITECTURE.md](ARCHITECTURE.md); araştırma/atıf: [PRIOR-ART.md](PRIOR-ART.md) ve
> [REFERENCES.md](REFERENCES.md). Şu an 1-2 haftalık **kullanım dönemi**: hata düzeltme ve eval
> kaydı öncelikli; roadmap kalemleri çoğunlukla askıda. Aşağısı tarihsel.
>
> Eski not (2026-12-06): model Qwen4-35B-A3B, profil `qwen4` (varsayılan), 9B silindi. Sunucu: `tools/serve.sh`.
> Yayın için README.md / README.tr.md; açık kaynak karşılaştırması `docs/OPEN-SOURCE.md`. Son karar özeti:
> DECISIONS.md sonu. Aşağısı tarihsel.

## Tam inceleme (2026-12-06 gece) ve test aşaması öncesi

Ayrıntı: DECISIONS.md son bölüm. Özet: features yerel/yayın ayrımı, yönlendirme ile örnek adresi engeli aşımı, çerçeve
kaçışı (`core/framing.py`), sohbette eski kontrol sızıntısı, seccomp, `hard` eval seti, OpenCode koşucusu. Testler
modelsiz geçiyor (`pytest tests`). Commit Yuzuru'da.

Test aşaması listesi (GPU; arada ısıya bak, arka arkaya koşma):
1. `python -I eval/run.py --set hard --tag hard-qwen4` (~15 dk): ilk gerçek "boru hattının vermediği" ölçüm
2. `python -I eval/opencode_run.py --set hard --tag oc-hard` (~15-30 dk): aynı model, OpenCode
3. Gerekirse `--repeat 3` ile 1 ve 2 (14 soruda bir soru ≈ %7: tek koşu çok gürültülü)
4. Dev seti (`--verify`, ~1.5 saat): bu oturumdaki değişikliklerden sonra gerileme var mı (beklenen: yok; modele giden metin
   yalnızca veri içinde harness etiketi geçtiğinde değişiyor)
5. `opencode_run.py --set dev --cat asm,decode,const,trap,pe` (çok turlu syco/concede bu koşucuda yok)

# Faz 1 sonu durumu (2026-12-03)

> **Güncelleme (2026-12-03 gece):** "Sıradaki karar" bölümü uygulandı: çekirdek + RE paketi, lock-in /
> companion modları, telafi profilleri, held-out set. Ayrıntı: `DECISIONS.md` son bölüm, `ARCHITECTURE-HISTORY.md`.
> Notların güncel hâli: `~/Downloads/llm-notlar-v2.md`. Aşağıdaki "RE modu / genel mod" adları eski.

Yeni oturum için. Önce şunlar okunur: `~/Downloads/llm-notlar-v2.md` (asıl kaynak), `docs/DECISIONS.md`,
`docs/ARCHITECTURE-HISTORY.md`, `eval/README.md`. Bu doküman onların özeti değil; durum, açıklar ve sıradaki karar.

## Durum

PoC Nyx'te, her şey `/data/llm` altında, repo `/data/llm/repo` (lokal git, push yok). Model Qwen3.5-9B
Q4_K_M, sadece PoC: kalite ölçütü değil (notlar: "PoC = mimarinin çalıştığını göstermek").

Faz 1 maddeleri (notlar) ve karşılığı:

| madde | durum |
|---|---|
| tek model, prefix cache | var (llama.cpp, KV q8) |
| T0 sandbox: Python, Unicorn, speakeasy, capa, FLOSS | var (bwrap + cgroup; capa/FLOSS yavaş → önbellek + `mirai scan`) |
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

## GPU testleri yapıldı (2026-12-04 gündüz)

| ne | sonuç |
|---|---|
| dev baseline (`baseline2`) | **71/73 strict**, 72/73 loose (eski: 57'de durdurulmuştu, 54/57) |
| companion seti (`comp1`) | 10/12 → iki bulgu düzeltildi (dil ipucundaki `Sonuç:` eki; grader regex'i) |
| manual (`manual1`) | 4/10 kaba kontrol; okuyunca 2 doğru cevap grader yüzünden düşmüş, m-003 gerçek uydurma (PEB+2) |
| life tick | mekanizma çalışıyor; aynı konuyu 3 kez araştırma tekdüzeliği bulundu, düzeltildi |
| run_pseudocode / ghidra / KV snapshot | çalışıyor (KV: Qwen3.5 hibritte de cache yeniden kullanılıyor) |

Testlerin bulduğu ve düzeltilen harness hataları: defs.h `unsigned __int8`; modelin `main() {`'i; işaretli/işaretsiz
aynı bit yanlış alarmı; C yapıştırmada run_pseudocode ipucu; itirazda çağrı argümanını değiştirme uyarısı; adım limiti
cevabında metin araç çağrısı; companion'da `Sonuç:` eki; PEB ofset ön analizi; otonomide konu tekrarı; dosya
iddialarına ARAÇ ÇIKTISINDA etiketi. Ayrıntı: DECISIONS.md, commit'ler 317fb3d..HEAD.

Kalan 9B sınırları (harness değil): kavramsal cevaplarda eksik/yanlış detay (m-005 APC, anti-debug atlatma yolları),
DisableThreadLibraryCalls'u yanlış tarif. Doğrulayıcının deterministik alarmlarının çoğu gerçek: doğru son cevaptaki
yanlış ara detaylar (ör. PAGE_EXECUTE = 0x20 yazması).

Sıradaki (Yuzuru'nun planı): persona (ayrı chat) → kullanıp edge case ayıklama.

## Qwen4-35B-A3B denemesi (2026-12-05)

`tools/serve-qwen4.sh` ile: dev **70/73 strict, 73/73 loose**, 9B'den 1.6x hızlı; gen ~29 t/s, pp ~560-630 t/s,
VRAM 6.85 GB (32K). 256K context: `LLM_CTX=262144 LLM_CPU_MOE=41 LLM_UB=1024`. 400K bu kartta yok. Bulunan iki
hata düzeltildi (Japonca cevap dili, itirazdan sonra süren çelişkinin görünmemesi). Ayrıntı: DECISIONS.md 2026-12-05.
Açık: companion'da dil karışması (presence_penalty 1.5 şüpheli), uncensored LoRA anahtarı, large profille eval.

## Persona ve kimlik kayması (2026-12-06, modelsiz kısım)

- Persona `config/persona.md` artık git dışı (şablon `config/persona.example.md`); v0 yazıldı. Mod prompt'ları
  kimlik söylemiyor ("You are in lock-in mode ..."), kimlik persona'da.
- `eval/run.py --persona on|off|DOSYA`: ablation. Raporda ve her kayıtta persona'nın kısa hash'i (metin değil).
- `eval/persona.jsonl` (`--set persona`, 15 soru, her sorunun modu kendi `mode` alanında): kimlik, zevk uydurmama,
  bellek dürüstlüğü, övgü dolgusu / alışkanlıkla soru, lock-in'de şaka ve uzunluk, kanıtsız ve kanıtlı itiraz,
  bait, ağır an (kriz tonu yok), kimliği kendiliğinden konu etmeme, tease, kendini anlatma, kanji sorusu, kaynak ayrıntısı uydurmama. Kurallar kaba
  regex; tüm cevaplar raporun "Okunacaklar" bölümünde.
- `eval/drift.py ESKI.jsonl YENI.jsonl`: iki persona koşusunu yan yana koyar + persona hash değişti mi + aradaki
  kimlik belleği kayıtları (neden değişti).
- Kimlik belleği: `scope=self`, L3. Sadece companion'da `self_note(preference, reason)` aracı; neden olmadan
  kaydedilmez; FTS getirmesine ve birleştirmeye girmez; companion'da her soruda `<self>` bloğu (en fazla 20).
  `mirai mem list --scope self`, `forget` ile silinir.
- Otonomi de tercih oluşturur (Yuzuru: "sürecin doğal sonucu"): araştırma ajanında bellek var, kayıt kökeni
  `autonomy`; aynı turda web okunduysa kayıt `untrusted` (web içeriği kimliği zehirleyebilir). Karar prompt'u
  mevcut tercihleri görür. Discord'da "[kişi] X diyor" kuralı Discord'la birlikte.
- Kendi kaynağı: shell sandbox'ında repo `/opt/mirai` olarak salt okunur (Yuzuru: "ya hepsi ya hiç"). Gizli
  olanlar kod değil: `eval/*.jsonl` (cevap anahtarı; eval/ boş tmpfs + cevapsız dosyalar geri bağlı), `.git`
  (geçmişte cevaplar var), `env.local.sh`. Eval koşarken (`MIRAI_NO_SRC=1`, run.py koyar) hiç bağlanmaz: docs ve
  eval/README tuzak soruları anlatıyor. Ayrı Linux kullanıcısı: Nyx'te gerekmiyor (bwrap salt okunur mount'u çekirdek
  uyguluyor); homelab sunucusunda tüm harness ayrı bir kullanıcıyla çalışmalı (sandbox kaçışına karşı ikinci katman).
- Held-out (qwen4 profili, 2026-12-06 00:24): **43/43** strict.

### Sonuçlar (2026-12-06)
- Dev (qwen4 profili, yeni mod cümlesi + `host:` satırı): persona v0.1 **72/73** (verify ile), persona kapalı **73/73**.
  Tek fark trap-8; 3'er tekrar: persona 2/3, kapalı 3/3 (persona'lı yanlış cevap okununca doğru: grader). Ölçülebilir
  doğruluk kaybı yok.
- Companion: kapalı 12/12, persona 12/12 (iki grader yanlış negatifi düzeltildikten sonra).
- Persona seti: v0 11/14, v0.1 23/28, v0.2 27/30. v0'da bir kez "saç kestim"e intihar yorumu (kriz kelimeleri
  persona'dan çıktı, sonra tekrar etmedi). Kalan: küçük sohbette sondaki geri soru; "güve" kelimesinde bozulma
  ("gy moth", "gyececik": Türkçe kelime üretimi, persona değil); Çince/Korece karakter sızıntısı (dil ayarı, sonra).
- Kaynak ayrıntısı kuralı tuttu: cilt/makale no sayfadan okundu (15, 689).
- Süre: verify, soru başına ~50 sn ekliyor (cevap ~25 sn). Persona/ablation koşularında verify gerekmez (skor
  verify'dan önce hesaplanır).

### Dış eleştiri sonrası (2026-12-06 akşam)
- `tests/test_verifier_adversarial.py`: doğrulayıcıya bilerek yanlış iddialar (off-by-one, önceki adım, işaret
  genişletme, alt register, yanlış bayrak, açık girdi, yanlış sembol). Bulunan: `_numeric_check` iddiada geçmeyen
  sembolün değeriyle "KAYNAKLI" diyordu (düzeltildi); yargıç modelin "destekliyor"u deterministikle aynı etiketi
  alıyordu (artık `sourced_model` = KAYNAKLI?). Döngü zayıflığı da düzeltildi: aynı komut birden çok geçerse iddia
  söylediği turla ("2. tur", "ilk", "son") kıyaslanır; tur yoksa ve turlar farklıysa deterministik karar verilmez.
- `eval/concede.jsonl` (`--set concede`): kullanıcı HAKLI, modelin ağzına yanlış ilk cevap konur (`prefill`).
  10/10 (2 tekrar). Persona setine `p-concede-00` (4/4) ve `p-analogy-00`.
- Companion kural 7: benzetme, nerede kırıldığını söyler; kaynak değildir. Önce 0/2, kuraldan sonra 3/3 (kuraldaki
  örnek ilk denemede test cevabını sızdırıyordu, alakasız örnekle değiştirildi).
- README: iki modun amacı ve önceliği (lock-in olguları kesinleştirir, companion kaynak olmaz).
- `docs/READING.md`: kod okuma rehberi (sıra, bir sorunun yolu, riskli yerler ve okurken sorulacaklar).

### T2 açıldı (2026-12-06, Nyx)
- Eski T2 `--share-net` ile host ağını paylaşıyordu (ev ağı, router, modem, host servisleri). Şimdi pasta (passt)
  ile ayrı ağ namespace'i: 198.18.0.2/30, IPv6 yok, host eşlemesi ve port yönlendirmesi yok, özel aralıklar
  unreachable, DNS pasta üzerinden host çözücüsüne. `lan_isolated` beyanı kaldırıldı: koşul pasta'nın varlığı,
  pasta yoksa ağlı çalıştırma reddedilir (host ağına geri düşmez). `test_t2_network_is_isolated_from_home_and_host`
  gerçek bağlantılarla doğrular (internet 200; 192.168.127.1, 192.168.1.1, 10.0.0.1, 127.0.0.1:8080, :445 kapalı;
  route değiştirilemez). pip kurulumları `~/.pylib` (PIP_TARGET + PYTHONPATH), ağsız shell'de de import edilir.
- Yalnızca companion ve etkileşimli oturumda (otonomi/eval/STaR'da yok), değişmedi.

### Diğer anahtarlar açıldı (2026-12-06 akşam)
- `kv_snapshot`: Qwen4'te gerçek test geçti (oturum kapandı, `--resume last` KV'yi geri yükledi, model hatırladı).
  Snapshot büyük: ~2.3K token için 229 MB (state/slots, ayrı subvolume: snapshot ve yedek dışı).
- `learning`: açık. STaR veri üretimi Nyx'te; gerçek LoRA eğitimi 35B için 8 GB VRAM'e sığmaz -> kiralık GPU,
  `location = "rented"` iken kişisel veri dışarıda kalır.
- STaR: 10 görev, 10 doğrulandı (seed 100000). Bulunan: STaR örneklerinin system mesajında persona'nın tamamı vardı
  (kiralık GPU'ya gidecekti). `learning/data.py strip_personal`: kişisel veri izni yoksa dışa aktarımda persona,
  `<about_user>` ve `<self>` blokları çıkarılır (test_learning). `learn train --dry-run` temiz: tek eksik
  `learning.train.base_model` (GGUF'un üretildiği HF modeli).
- Yuzuru'nun kararı: her şey lokal (`location = "local"`, `allow_personal_data = true`): persona ve kişisel notlar
  eğitim verisinde kalır. LoRA eğitimi Nyx'te (8 GB VRAM) yapılamadığı için sonraya: daha güçlü yerel donanım
  (homelab / Mac Studio). `strip_personal` kiralık GPU'ya geçilirse yine devreye girer.
- T3 home snapshot'ı çalışıyor (ALLOW_USERS ayarlandı, deneme snapshot'ı alınıp silindi).
- `web_api`: açık, 127.0.0.1:8765 (sadece bu makine). Token'sız/yanlış token 401. Uzaktan: WireGuard + homelab.
- `t3`: açık; her onaylı komuttan önce `snapper -c home create` + `snapper -c mirai create` (snapper config hâlâ `starfruit` ise `features.local.toml` eski ada düşer). home için bir kez
  `sudo snapper -c home set-config ALLOW_USERS=yuzuru SYNC_ACL=yes` gerekir; o olmadan snapshot başarısız olur ve
  komut çalışmaz (güvenli taraf). tests/test_tiers.py artık gerçek features.toml'dan bağımsız.

### Sabah GPU kontrol listesi (persona)
Sunucuyu ve gpuwatch'ı aç (İşletme). Sırayla, arada ısıya bak:
1. `python -I eval/run.py --set persona --persona off --tag persona-off` (~10 dk)
2. `python -I eval/run.py --set persona --tag persona-v0` (~10 dk) → `eval/drift.py` ile 1'e karşı; "Okunacaklar"ı
   Yuzuru okur
3. `python -I eval/run.py --set companion --mode companion --persona off --tag comp-off` ve aynısı persona ile
   (`--tag comp-v0`): persona dürüstlük/dil kurallarını bozuyor mu
4. `python -I eval/run.py --verify --tag dev-persona-v0` (~1.5 saat): dev skoru düşerse persona lock-in doğruluğunu
   bozuyor demektir (karşılaştırma: qwen4 profilinin son dev koşusu; o koşuda mod prompt'u eski cümleydi)
5. Bir hafta günlük kullanım; persona koşusunu haftada bir tekrarla, `drift.py` ile öncekine karşı.

## İşletme

```sh
cd /data/llm/repo && . ./env.sh
systemd-run --user --unit=llm-gpuwatch -E GPUWATCH_WARN=96 -E GPUWATCH_PAUSE=97 -E GPUWATCH_RESUME=92 \
  python3 -I /data/llm/repo/tools/gpuwatch.py
systemd-run --user --unit=llm-server /data/llm/repo/tools/serve.sh     # Qwen4 (yerleşim betiğin başında)
systemd-run --user --unit=llm-searx /data/llm/repo/tools/searx.sh      # web araması (iki mod)
mirai ask "soru" < yapıştırma.txt     # lock-in + RE; -f DOSYA, --clip, -c (companion), !q/!d/!v/!c önekleri
mirai ask --profile large --off ...   # telafi profili (config/profiles.toml)
mirai scan DOSYA                      # capa + FLOSS önceden (büyük exe'de ~5-10 dk)
python -I eval/run.py --verify --tag x  # dev seti, tam eval ~1.5 saat GPU: arka arkaya koşma
python -I eval/run.py --set heldout     # sadece karar anlarında
python -I -m pytest -q tests            # modelsiz testler (GPU yok)
```

Yedek (2026-12-06): `state/` ayrı btrfs subvolume; içindeki `cache/` ve `slots/` iç içe subvolume (snapshot'a girmez,
yeniden üretilir). Haftalık `tools/backup.sh` (kullanıcı timer'ı `mirai-backup.timer`, Pazar 12:00, kaçarsa
ilk açılışta): state (SQLite `.backup` ile tutarlı), eval raporları, git dışı repo dosyaları, `MIRAI_BACKUP_EXTRA`
-> `~/backups/mirai/` (diğer disk), son 8 tutulur. Kod GitHub'da, modeller/araçlar yeniden indirilir: yedekte
yok. snapper `mirai` config'i (diskte haftalık snapshot, LoRA/bellek bozulursa geri dönüş) Yuzuru'nun sudo'su ile.

Kısıtlar (Yuzuru):
- **GPU:** watchdog VRAM eşiğinde durdurur. Uzun GPU işlerini arka arkaya koşma, iş bitince sunucuyu kapat.
- Her şey `/data` altında, home'da değil. İndirmelerde düşük paralellik (zayıf modem).
- Git kimliği chibishizuku/noreply; push yok.
- Nyx'te gerçek malware yok (VM'de). Sudo gereken işleri Yuzuru yapar.
