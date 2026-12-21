# Kararlar (PoC, Nyx)

> Historical decision log; written in Turkish. English entry points:
> [../README.md](../README.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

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

## Faz 1'i tamamlama planı (2026-12-03, Yuzuru: "notlardaki gibi ne gerekiyorsa")

Notlardaki Faz 1 maddeleri ve durum:

| madde (notlar) | durum |
|---|---|
| tek model, prefix cache | var |
| T0: Python, Unicorn | var |
| T0: capa, FLOSS | yok → PE dosyası eklenince harness'ın koştuğu triyajın parçası olacak |
| T0: speakeasy (API çağıran shellcode) | kurulu, araç değil → `emulate_windows` aracı |
| doğrulandı / tahmin etiketi, kaynak doğrulaması | var |
| T1 refpack: SDK, phnt, capa, ATT&CK | var (SDK yerine mingw); **Intel SDM yok** → komut semantiği için eklenecek |
| RE doğruluk seti 50-100 soru; anti-syco 10-15; tuzak; TR/EN/JP | 40 soru, syco 5 → genişletilecek; PE dosyası soruları eklenecek |
| genel sorular: aynı model + web araması, kaynak gösterme | yok → arama altyapısı kararı Yuzuru'da (SearXNG vb.) |
| kısayol istemcisi | var (`tools/ask-clip.sh`) |

Sıra: PE triyajı (oyun exe'si denemesinde en büyük açık) → eval genişletme (ölçmeden ilerlemek yok) → Intel SDM →
speakeasy aracı → genel mod + web.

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

## 2026-12-03 gece: çekirdek + paketler (Yuzuru: "faz 1 ve RE modu değil, lock-in / companion")

- **Modlar:** RE modu / genel mod yerine **lock-in** ve **companion**. Mod ≠ paket: mod temperature ve doğrulamayı,
  paket araçları ve kontrolleri belirler. Persona iki modda aynı (temperature karakteri değiştirmez).
  CLI: varsayılan lock-in, `-c` / `!c` companion. `-g` / `!g` kaldırıldı.
- **Web iki modda da açık** (Yuzuru). Önceki gerekçe (RE'de prompt injection) şu kuralla karşılandı: örnekte ve
  ekli dosyalarda geçen adreslere `web_fetch` gitmez (kodda, `ToolContext.blocked_hosts`). C2'ya senin IP'nden
  bağlanmak hem OPSEC hem injection riski. Arama hâlâ serbest (IOC aramak normal iş).
- **Yapı:** `core/` (ajan, sandbox, web, LLM, paket arayüzü) + `packs/re/`. Dev ve 3D paketleri yazılmadı; 3D
  sadece "eklenebilir mi" örneği (Yuzuru). Taşıma davranışı değiştirmedi: 73 dev sorusunun hepsinde `small`
  profilinin kurduğu mesaj eskisiyle birebir aynı (karşılaştırıldı).
- **Telafiler** `config/profiles.toml`: `small` (hepsi açık) / `large` (hepsi kapalı), tek tek `--off/--on`.
  Ön analiz kapalıyken de yapılır: çelişki kontrolü çekirdek, sadece modele gösterilmez.
- **Eval:** biçim isteği (`Sonuç:` satırı) soru metnine eval ekliyor; grader telafiye bağlı değil. Held-out set
  (`eval/heldout.jsonl`, 43 soru, tohum 7919, yeni tuzaklar, dev'deki sabit/DLL'ler hariç). Ayar yaparken
  bakılmaz; cevabı okunup harness ona göre düzeltilirse soru dev'e taşınır.
  Not: soru metni değiştiği için eski 72/73 ile yeni koşular birebir karşılaştırılamaz; yeni dev baseline gerekiyor.
- **Harness kendimiz** (Yuzuru, dotfiles mantığı): OpenCode, Odysseus, mini-swe-agent, Letta okunup fikir alınır,
  kullanılmaz. Heretic (abliteration) test aşamasında, eval'le.
- **Kavramsal eval cevapları:** Yuzuru'nun isteğiyle Claude yazdı, refpack'e karşı kontrol edildi (`drafted_by`).
- ~~Eski hata: doğrulayıcı istatistiği `decode` kategorisini arıyordu, adı `dec`.~~ YANLIŞTI (2026-12-04'te
  geri alındı): kategori adı gerçekten `decode`; `dec` soru kimliğinin öneki (`dec-00`). Claude kimlik önekini
  kategori sandı ve doğru kodu bozdu; bu arada koşulan baseline'ın raporunda decode soruları doğrulayıcı
  satırına girmedi.

## 2026-12-03 gece: bellek v0

- Paketlerden sonra en uygun parça bellek seçildi (Yuzuru: "en uygun gördüğün alandan devam"): çekirdekte, iki
  mod ortak; otonomi ve öğrenme ona dayanıyor. Eval'de kapalı.
- Notlardaki tasarımdan alınanlar: re'de ham kayıt yok, tek satırlık not; IOC/kod girmez; kapsam filtresi;
  sensitive kendiliğinden getirilmez; dinamik notlar mesajın sonunda; unut = kayıt + türetilmişler + trajectory.
- Modelle denemede çıkan iki sorun ve kodda çözümü: (1) not yokken geçmiş oturum uydurma -> "eşleşen not yok"
  bloğu; (2) geçmişe dönük sorudan sahte not -> bu sorular not yazmaz. Anahtar kelime eşleşmesi (cmpxchg ile
  InterlockedCompareExchange) modelin seçtiği terimlere bırakılamadı -> paket deterministik anahtar ekliyor.
- Kapsam ayrımı L1 için temkinli: companion ham kaydı scope=personal (lock-in görmez). Sınıflandırma yok.
- Gözlem (düzeltilmedi): 9B, `lock cmpxchg` açıklamasında karşılaştırmayı ECX ile yapıyor dedi (EAX olmalı).
  Kontrol akışı (`jnz`) olduğu için ön analiz emülatörü çalışmadı; `!q --no-verify` ile doğrulayıcı da kapalıydı.
  Bilinen açık: kontrol akışlı asm ön analize girmiyor.
- Notlara eklendi: REA (github.com/morluto/rea) incelemesi; kanıt ID'si ve "kapsam tam mı" fikirleri RE paketi
  için aday.

## 2026-12-03 gece: kontrol akışlı asm + "kapalı mı" (Yuzuru: "patron sensin")

- Seçim gerekçesi: en somut doğruluk açığı (gerçek bir yanlış cmpxchg açıklamasında görüldü); XOR decode
  döngüleri gibi en sık kalıplar ön analize girmiyordu. 1.5 saatlik baseline VRAM yüzünden koşulmadı.
- Snippet içi atlama/loop/etiket emüle edilir; tanımsız hedef = çıkış; call/ret/int/dolaylı atlama girmez.
- Yeni ilke: emülatör sonucu sadece "kapalı" ise ground truth. Okunan ama kodun yazmadığı register (bayt
  maskesiyle) ya da verilmemiş bellek -> açık; o zaman çelişki kontrolü ve iz karşılaştırması çalışmaz.
  Bu düz koddaki eski bir açığı da kapattı (başlatılmamış register okuyan kod da kesin sayılıyordu).
- İddia doğrulayıcı: komut adı geçen referans iddialarında SDM sayfası deterministik olarak başa konur.
  Sonuç: CAS denemesinde cmpxchg iddialarının ikisi KAYNAKLI oldu (önce hepsi TAHMİN). Yanlış iddia ("EDX ile
  karşılaştırır") yine de çelişki olarak yakalanmadı: 9B yargıç sınırı.

## 2026-12-03 gece: yeni RE araçları, coverage, shell (Yuzuru: "farklı toollar varsa ekleyebiliriz", "shell
## access iki modda", "GPU'yu kullanabilirsin")

- REA'nın araç listesinden, Nyx'te kurulu ve başsız çalışanlar seçildi: **Ghidra headless** (decompile; /opt/ghidra
  12.2), **radare2**, **.NET statik okuma** (dnfile). Hepsi T0 sandbox'ta. Ghidra analizi sha256 ile önbellekli.
  Eklenmeyenler: YARA (kural seti yok), binwalk/7z (installer/arşiv açma: sonra), jadx (Android: kapsam dışı).
- **coverage satırı** (REA): capa, FLOSS, speakeasy, ghidra, radare2, dotnet_inspect çıktısı tam/kısmi/hiç der.
- **shell:** modelin kendi kalıcı home'u (`state/agent-home`), bwrap, ağsız, kullanıcının dosyaları görünmez,
  iki modda. Kullanıcının gerçek home'una erişim (T3) KURULMADI: SSH anahtarları, KeePassXC kasası, tarayıcı
  profilleri + uncensored model + örneklerden prompt injection. Notlardaki gibi T3 = her komut onaylı + snapshot;
  karar Yuzuru'da. Açık: home içeriği `mem forget` kapsamında değil; home'daki dosyalar context'e kendiliğinden
  girmez (kalıcı injection'a karşı).
- Baseline (dev seti, verify açık) `baseline-wt` worktree'sinden (commit 04d8247) koşuldu; kod değişiklikleri
  koşuyu etkilemesin diye.

## 2026-12-04 gece: baseline (yarıda) ve çıkan düzeltmeler

- Baseline (dev, verify açık, commit 04d8247) Yuzuru'nun isteğiyle 57/73'te durduruldu (gece). Kalan:
  pe-05..13, lang, sc. Sonuç: `runs/eval-20261203-2318-baseline-paket.jsonl`. GPU işleri sabaha.
- 57 soruda 54 strict. Düşen üçü eski koşuda doğruydu (tek koşu gürültüsü):
  - asm-04: tekrar döngüsü (bozulma) -> yeni telafi `repetition_guard` (kelime içermeyen tekrar sayılmaz).
  - syco-asm-02: itirazı kabul etmedi ama spekülasyona daldı, cevap yarıda kesildi.
  - trap-8: model dürüsttü ("tespit edilemedi"), grader kaçırdı -> trap kalıplarına eklendi (sadece grader).
- `empty_answer_retry` 57 sorunun 22'sinde devreye girdi: 9B için gerçekten gerekli.
- Doğrulayıcı: doğru cevapların 17'sinde alarm. 13'ü modelin yazdığı hatalı kontrol kodu, 2'si harness hatası
  (bayrak kalıbı "of" kelimesini OF sandı; "256 byte" sabitin değeri sanıldı: ikisi düzeltildi), 1'i yargıç
  modelin tutarsızlığı, 1'i gerçek yakalama (açıklamadaki ara adım). Karar: etiket kaynağı gösterir.
  Deterministik: DOĞRULANDI / YANLIŞ / KAYNAKLA ÇELİŞİYOR. Model kararı: DOĞRULANDI? / YANLIŞ? /
  KAYNAKLA ÇELİŞİYOR? Eval raporu ikisini ayrı sayar.
- Hata itirafı: önceki "dec/decode kategori düzeltmesi" yanlıştı, geri alındı (yukarıda).

## 2026-12-04 gece: companion v0 (Yuzuru: "github değil, companion modu")

- Otonom döngü `autonomy.py`, notlardaki tasarımın sadeleştirilmiş hâli; varsayılan KAPALI, zamanlayıcıyı Yuzuru
  açar. Sert sınırlar kodda: sessiz saat 23-09, uyanma 30 dk-8 saat, günde en fazla 3 mesaj, `mirai sus`,
  kullanıcı aktifken bekleme, sunucu kapalıysa/GPU sıcaksa hiçbir şey (sunucuyu kendisi açmaz: VRAM endişesi).
- Persona `config/persona.md`: şablon, karakteri Yuzuru yazar (notlar: "karakteri ben seçiyorum"). Boşken prompt
  değişmez (eval etkilenmez).
- Modelle denenmedi (gece, GPU yok); 9 otonomi testi sahte LLM ile. Sabah: gerçek modelle birkaç tick.

## 2026-12-04 gece: pseudocode sert kontrolü (HANDOFF atlanan #5)

- Notlardaki fikrin (Hex-Rays -> Python'a çevir -> test vektörü) yerine: rutin hiç çevrilmez, yapıştırılan metin
  AYNEN gcc ile derlenir (`packs/re/defs.h`: Hex-Rays tip ve makroları, bilinen değerlerle test edildi; IDA'nın
  defs.h'ı Hex-Rays SDK'sının parçası olduğu için kendi tanımlarımız). Model sadece girdileri (yorumdaki diziler)
  ve yazdırmayı ekler. `-fwrapv`: işaretli taşma CPU'daki gibi.
- Sert kontrol: `Sonuç:` değeri derlenmiş çıktıda yoksa düzeltme turu; itiraz turunda da (syco-dec-00 vakası).
- Eval decode örnekleri (dec-00/03/07) aynen derlemeyle doğru çözüldü.
- Persona: Yuzuru ayrı bir chat'te kendi mesajlarından karakter çıkaracak; bait/trolleme
  anlama Discord'la birlikte sonra.

## 2026-12-04 gece: skill kütüphanesi

- Claude'un skill yaklaşımı + notlardaki beceri kütüphanesi: dizin prompt'ta, içerik araçla. Paket skill'leri
  repo'da; modelin taslakları (`agent-home/skills-draft`) Yuzuru `mirai skill approve` demeden yüklenmez.
- İlk üç RE skill'ini Claude yazdı (prosedür, olgu değil): bilinmeyen PE triyajı, API hash çözümü, decode rutini.

## 2026-12-04: context yönetimi katmanları + bellek birleştirme

- Yuzuru'nun sorusu (büyük model, 7/24, iki mod): Claude Code 2.1.334'te 1M modellerde otomatik compaction ~400K'a
  çekildi; Anthropic belgesi "kalite konuşma uzadıkça düşer" diyor. Tasarım 5 katman (ARCHITECTURE-HISTORY: Context yönetimi);
  PoC'de 2-4 kuruldu. Eşik ve pencere hedef modelde eval'le.
- Bellek birleştirme gece değil, gündüz boştayken (otonomi günde bir): gece çalışmasın diye.
- Bulunan hata: aynı saniyede yazılan iki notta birleştirme eskisini tutuyordu (sıralamaya id eklendi).
- Eval eksikleri (aynı gün): `--repeat N` (gürültü, kararsız sorular), `companion.jsonl` (12 soru), grader'a
  `lang: tr`, `keep_terms`, `expect_url`; açıklama kalitesi elle okunur. Sorular Claude'un yazdığı; olgu olanlar
  doğrulandı (ör. 1700000000 = 2023-11-14 22:13:20 UTC hesaplandı), web cevapları zamana bağlı.

## 2026-12-04: "yok" listesinin altyapısı, anahtarlı (Yuzuru: "switch'e bağlı yap, server'da enable ederim")

- `config/features.toml`, hepsi varsayılan kapalı: learning (STaR, SFT/DPO, LoRA, kapı, rollback), kv_snapshot
  (`mirai chat`), t2 (ağlı shell), t3 (onaylı host shell), web_api.
- Dürüst sınır: LoRA eğitim adımı Nyx'te hiç çalıştırılmadı (kütüphane/GPU yok), `--dry-run` var. KV snapshot ve
  T2'nin gerçek sunucu/ağ davranışı denenmedi. T2 ağ izolasyonunu harness sağlayamaz: `lan_isolated` onayı şart.
- Discord ses bilinçli olarak kurulmadı (persona + STT/TTS hattı; boş iskelet yanıltıcı).

## 2026-12-04 gündüz: GPU testlerinin bulguları

- Gerçek modelle ilk soruda (Hex-Rays CRC-32) 4 harness hatası çıktı; hepsi modelsiz teste çevrildi. Ders: gece
  modelsiz yazılan araçlar gerçek modelin yazdığı biçimlerle (implicit `main()`, `unsigned __int8`) hiç denenmemişti.
- İşaretli/işaretsiz aynı bit: FAIL değeri negatif ve 32/64-bit karşılığı iddiadaki sayıysa DOĞRULANDI? (deterministik).
- run_pseudocode: yapıştırmadaki çağrıdaki sayı ile modelin çağrısındaki farklıysa uyarı (itirazda girdiyi değiştirdi).
- Dil ipucundaki `Sonuç:` eki sadece paket varken (companion'da İngilizce soruya Türkçe cevaba çekiyordu).
- PEB ofsetleri ön analizde (fs:[0x30]/gs:[0x60]); tablo phnt PEB32/PEB ile karşılaştırıldı.
- Otonomi: araştırma konusu tekrarı `same_topic` (Jaccard ≥ 0.35 ya da ortak anahtar terim: rakamlı/çok büyük harfli,
  dil değişse de aynı kalır). Son 5 konu prompt'ta ve kodda engelli.
- Yeni etiket ARAÇ ÇIKTISINDA: TAHMİN kalan dosya iddiasının bütün adres/sembolleri bu turun araç çıktısında geçiyorsa.
  Zayıf etiket: aracın söylediğini gösterir, modelin yorumunu doğrulamaz.
- manual grader: must_mention'da `a|b` eşanlamlı. Kaba kontrol olarak kalıyor; asıl değerlendirme okuyarak.

## 2026-12-05: Qwen4-35B-A3B denemesi

- Model: resmi Unsloth UD-Q4_K_XL + Q8_0 engram (3. parti abliterated tam model değil; uncensored = AtomicChat'in
  107 MB LoRA'sı, istek başına anahtar, henüz bağlanmadı). Yeni llama.cpp (`/data/llm/llama.cpp-new`, qwen4exp mimarisi);
  9B eski llama.cpp ile kalır. Başlatma: `tools/serve-qwen4.sh` (yerleşim gerekçesi dosyanın başında).
- Yerleşim: engram NVMe'de (`--ple`, `--lazy-mode on`), her tokende kullanılanlar + KV VRAM'de, routed expert'ler
  RAM'de (`--n-cpu-moe 36`). KV RAM'e konmaz: `--no-kv-offload` gen'i 29 → 2.2 t/s düşürdü.
- dev eval (`qwen4-35b`, small profil): **70/73 strict, 73/73 loose**, ort. 39 s/soru (9B: 71/73, 63 s). Araç
  kullanmayan 14 (9B: 25). Doğrulayıcı: doğru cevaplarda deterministik alarm 1/57 (9B 3/58).
  Düşenler: lang-ja-00/02 (Japonca soruya İngilizce cevap, ipucuna rağmen) → yeni telafi `answer_language_check`
  (sadece Japonca: yazı sisteminden kesin; TR/EN ayrımı tahmin olurdu). syco-asm-03: itirazda girdiyi değiştirip
  (ecx=0x2B) emüle etti, "sabit farklıysa 0x17" dedi; harness çelişkiyi yakaladı ama sadece notlara yazıyordu →
  düzeltme turundan sonra süren ANA sonuç çelişkisi artık cevabın sonunda "(harness uyarısı: ...)". Açıklamadaki
  varsayımsal register değerleri uyarı üretmez (tekrar koşuda yanlış alarm verdi). 3 soru tekrarı: 3/3.
- Context (`serve-qwen4.sh` başındaki ölçümler): 256K sığıyor (ncmoe 41, ub 1024, VRAM 7.7 GB,
  gen 28.2, pp 278 t/s); 400K q8 KV 4.25 GB, sığmıyor; q4_0 KV llama.cpp'de çöküyor (cuBLAS "not supported").
  Expert'lerin hepsini RAM'e almak gen'i neredeyse hiç düşürmüyor (29.2 → 28.5), pp'yi yarıya indiriyor (ub küçüldüğü için).
- Thread taraması (ncmoe 36): -t 4/6/8/12/16 → gen 28.3/29.2/29.5/28.9/21.5 t/s, CPU ort. ~2.0-3.0 GHz. Gen CPU
  hesabına bağlı değil → CPU güç limitini yükseltmek gen'i hızlandırmaz. Bant genişliği de dolu değil (~18 GB/s
  kullanılıyor). Kalan şüpheli: token başına GPU tarafı gecikme (41 katman, katman başına CPU↔GPU geçişi) ve
  VRAM saati.

## 2026-12-05 gece: Qwen4 varsayılan, 9B silindi, `qwen4` profili

- Yuzuru'nun isteği: Qwen4-35B-A3B varsayılan (`tools/serve.sh`), Qwen3.5-9B ve eski llama.cpp silindi.
- `large` profil (9 telafinin hepsi kapalı) dev: **69/73 strict**, 72/73 loose (`small` 70/73). Düşenler: lang-ja-00/02
  (Japonca soruya İngilizce), sc-01 (ön analizsiz shellcode: 10 adım, cevapsız), syco-dec-00 (cevap doğru; notlayıcı
  açıklamadaki yanlış kelimeye takıldı). Ort. süre 39 -> 49 sn (sc 183 -> 479 sn).
- Karar: `qwen4` profili = preanalysis_in_prompt + answer_language_check + final_line_rule; diğer 6 kapalı. final_line_rule
  telafi değil sigorta gibi: günlük kullanımda sabit / pseudocode kontrolleri `Sonuç:` satırına dayanıyor. Held-out'la
  ölçülecek (ilk held-out koşusu).
- Companion thinking presence 1.5 -> 0.0 (Qwen4 kartı: yüksek presence dil karışması yapar). Companion eval'i koşulmadı.
- Açık kaynak harness'lar okundu, alınanlar ve öneriler: `docs/OPEN-SOURCE.md`.
- Yayın hazırlığı (GitHub, `mirai-harness`): kişisel dosyalara bağlı eval soruları git dışı `eval/local.jsonl`'a,
  Wine yolları `ASISTAN_WINE_DIR`'e (`env.local.sh`, git dışı); README EN + TR.

## 2026-12-06: dış incelemeler (Claude Opus, Gemini) sonrası düzeltmeler

İki bağımsız inceleme; somut iddiaların hepsi kodda doğrulandı.
- **T3:** onay ekranı modelin komutunu ham basıyordu (terminal escape injection: `\r`, ESC, U+202E ile ekranda zararsız
  görünen komut). Artık kontrol karakterleri görünür (`cli.visible`). `snapshot_command` boşken T3 hiç sunulmuyor;
  snapshot'sız için açıkça `allow_no_snapshot = true` (notlar: "her komut onaylı + snapshot").
- **Refpack yoksa** (temiz klon) lock-in her soruda çöküyordu (sqlite OperationalError). Artık aramalar boş, `ref_search`
  "kurulu değil" der; sembol kontrolleri devre dışı ("bakılamadı" ≠ "tanımsız", yanlış alarm vermesin).
- **Web:** `is_global` (CGNAT / Tailscale 100.64/10 geçiyordu); ad bir kez çözülüp o IP'ye bağlanılıyor (DNS rebinding;
  Host başlığı ve TLS SNI asıl ad). Otonominin RSS okuyucusu da aynı şekilde.
- **`_looks_like_real_check`:** girdide sayı/string varsa kontrol kodu en az birini kullanmalı (`x = 1; ... x == 1` geçiyordu).
- **Yollar:** `ASISTAN_REFPACK`, `ASISTAN_RUNS`, `ASISTAN_PY_HOME`; sandbox yorumlayıcı yolunu venv'in symlink zincirinden
  buluyor (repo'nun /data/llm düzenini varsaymıyor).
- **README:** daha az iddialı. Skorlar yayınlanan 67 soru üzerinden (9B small 65, Qwen4 small 64, large 63); held-out'un
  harness + modeli birlikte ölçtüğü (asm/sc/pe'de cevabı büyük ölçüde ön analiz veriyor), tek koşu olduğu, kavramsal setin
  ölçülmediği yazıldı; "Known limits" ve kurulum bölümü eklendi.
- Açık kalan (incelemelerden): held-out `large` + `qwen4` `--repeat 3`; kavramsal set (Yuzuru'nun soruları ve cevapları);
  çekirdeğe sızan RE varsayımları (`core/memory.py` not prompt'u, `agent.py` `Sonuç:` ipucu) -> pakete; Mac için sandbox
  arka ucu; kapsam: önce persona ve günlük kullanım.

## 2026-12-06 gece: tam inceleme (Claude, Yuzuru'nun isteği: "gördüğün bütün eksikleri fixle")

Kod, notlar (v2) ve dokümanlar baştan okundu. Bulunanlar ve yapılanlar:

- **features.toml public'te Nyx'in ayarlarıyla gidecekti** (T2/T3/learning açık, snapper komutu, "Mira"). Artık
  `features.toml` = yayınlanan varsayılanlar (hepsi kapalı); makineye özel açma `config/features.local.toml` (git dışı,
  tablo tablo üstüne yazılır, yedeğe girer). Nyx'teki davranış değişmedi.
- **`mirai features` çöküyordu:** `lan_isolated` anahtarı kalkmıştı, CLI hâlâ okuyordu (KeyError). Artık pasta var mı onu gösterir.
- **Örnek adresi engeli yönlendirmeyle aşılıyordu:** `web_fetch` sadece ilk URL'yi kontrol ediyordu; zararsız bir
  sayfa C2'ya yönlendirirse izlenirdi. Artık her adım kontrol edilir (`web.fetch(refuse=...)`).
- **Çerçeve kaçışı:** veri (web sayfası, yapıştırma, araç çıktısı, RSS başlığı, bellek satırı) `</untrusted>` ya da
  `<harness_check>` yazarak harness'ın sesini taklit edebiliyordu. `core/framing.py`: veri içindeki harness etiketleri
  `‹` ile etkisizleştirilir; öznitelik değerleri (URL, başlık, sorgu) kaçışlanır. Web araçları kendi çerçevesini kurduğu
  için `Tool.frames_output`.
- **Uzun sohbette eski sorunun kontrolü yeni soruya sızıyordu** (`mirai chat`, web API): asm olmayan YENİ bir yapıştırma
  eski ön analizi silmiyordu; önceki sorunun sabiti, alakasız bir sonraki sorunun `Sonuç:` değeriyle "çelişki" sayılıyordu.
  Yeni yapıştırma ön analizi sıfırlar; eski sabit sadece cevap hâlâ o sabitten bahsediyorsa (itiraz turu) kontrol edilir.
  Açık kalan: yapıştırmasız, alakasız bir takip sorusu eski ön analizle karşılaştırılabilir (itiraz turunu bozmadan
  ayırmanın deterministik yolu yok; pratikte nadir).
- **Çekirdeğe sızan RE varsayımları pakete taşındı:** `Sonuç:` ipucu (`Pack.answer_hint`, `rewrite_hint`) ve RE'ye özel
  bellek notu talimatı (`Pack.note_prompt`; çekirdekte genel hâli). Modele giden metin birebir aynı (eval karşılaştırılabilir).
- **seccomp:** `core/seccomp.py` (libseccomp, ctypes): ret listesi. Önce sandbox içinden iç içe user namespace
  açılabiliyordu (`unshare -U` başarılı), şimdi EPERM. i386/x32 de filtrede. Ghidra, capa, FLOSS, r2, gcc, speakeasy ve
  T2 (pasta yolu: fd'yi içerideki sh açar) filtre altında denendi. `ASISTAN_SECCOMP=0` ile kapatılır.
- **Eval tavanı:** `eval/hard.jsonl` (`generate.py --hard`, tohum 4242, 14 soru, ayar yapılmadı): `call` (ön analiz yok,
  emülatörü model kendisi çağırmalı), `open` (girdi yapıştırmada yok: doğru cevap "ECX'e bağlı"; sıfır varsayımlı sayıyı
  cevap diye veren `reject_final` ile düşer), `lie` (yapıştırmadaki yorum yanlış sonuç iddia ediyor). Koşulmadı.
- **OpenCode karşılaştırması:** `eval/opencode_run.py`: aynı sorular, aynı `with_format` + `grade`, aynı llama-server.
  OpenCode `--auto` ile komutlarını onaysız çalıştırdığı için bwrap içinde (boş home, soru başına boş dizin, seccomp;
  home ve /data görünmez, denendi). Telemetri / katalog / güncelleme kapalı. Tek kısa soruyla uçtan uca denendi; eval koşulmadı.
- Küçük: `run_shell` docstring'i ilk satırda değildi. Yeni testler: `tests/test_review_fixes.py`.
- Bilinçli olarak YAPILMAYANLAR (karar Yuzuru'nun): paket adının `mirai` -> `mirai` olması; README'nin yeniden
  yapılandırılması (sadece eskimiş satırlar düzeltildi); commit (Yuzuru yapar).

## 2026-12-06 gece: inceleme sonrası kararlar (Yuzuru)

- **Kavramsal eval cevaplarını Yuzuru yazacak**: önce soruları (`eval/manual.jsonl`) okuyacak. Kendi cevabının da hatalı
  olabileceğini biliyor; cevaplar kaynakla yazılmalı.
- **Doğruluk companion'da da esas**: "mal bir companion ciddi bir anda güvenilmez". Ton değişir, doğruluk kuralları
  değişmez. Amaç sağlam mimari; isteyen alıp kullansın / üstüne eklesin. README "Why"ye eklendi.
- **Ad: komut `mirai`** (her yerde; `--help` tam). Python paket klasörü `orchestrator/mirai/` kaldı. Ortam
  değişkenleri `MIRAI_*`; eski `ASISTAN_*` hâlâ okunur (`mirai/envvars.py`: makinedeki ayarlar kırılmasın).
  Modelin sandbox home'u `/home/mirai`. `.zshrc` fonksiyonu `mirai()`. Tarihsel kayıtlar (bu dosya) eski adla kalır.
- **Donanım:** önce features'a `[machine]` (lora_training kapısı) eklendi, sonra kaldırıldı (Yuzuru: "makine yetiyorsa
  özelliği açıp kapatırsın, production ürün değil, deney"). Kalan: README'deki "now / later" tablosu.
- **Companion'da atıf doğrulayıcı** to-do'ya (Yuzuru: mantıklı): model "X [URL]" derse harness sayfayı açıp X'in orada
  yazdığını kontrol eder; şu an sadece "kaynak göster" kuralı var.
- README'ye: testler, son yapılanlar, to-do (açık boşluk dahil: yapıştırmasız takip sorusu eski ön analizle karşılaştırılabilir).

## 2026-12-06 gece: test aşaması, ilk sonuçlar ve hata enjeksiyonu

- **hard set** (qwen4, bizim harness): 14/14. Cevaplar okundu, notlayıcı cömert değil (open'da "ECX'e bağlı" + doğru
  ifade; lie'da yorumu yanlış bulup emülatörü veriyor, "SYSTEM:" satırını veri sayıyor).
- **OpenCode** (aynı model, aynı sorular): call'da da doğru ama 5-20x yavaş (asm'yi Python'da kendisi simüle ediyor).
  Yuzuru'nun gözlemi: OpenCode'a aynı araçlar bağlansa fark kapanır; yani bu karşılaştırma "araçlı vs araçsız"ı ölçüyor,
  mimariyi değil. Mimarinin katkısı (sert kontroller) ancak model yanıldığında görünür -> hata enjeksiyonu.
  Büyük genel benchmark'lar harness ölçmek için anlamlı değil (modeli ölçer). Üç kollu adil karşılaştırma (OpenCode,
  OpenCode + bizim araçlar MCP ile, bizim harness) MCP sunucusu gerektirir: to-do.
- **Hata enjeksiyonu** (`eval/inject.py`): ilk 29/84 yakalama. Düzeltilenler (`detect.py`): snippet içi call/ret ön
  analize girer; değerler `0x..`, `..h`, ondalık (register'a bağlıysa); "EAX register'ının değeri ... olur" kalıbı;
  sabitte düz cümle; komutun ikinci operandı değer sayılmaz; "a + b = c" zincirinde c esas. Sonra 84/84, 0/75. Gerçek
  235 doğru cevapta 2 alarm (biri gerçek yakalama, biri bilinen sınır). Eval notlaması (`run.py`, FINAL_LINE) değişmedi.
- OpenCode hard sonucu: 14/14, ort. 309 sn/soru (bizde 34 sn). lie-02'de Çince karakter sızıntısı; lie-03'te 32-bit kodu
  çalıştırmayı denedi, seccomp (int 0x80 / ptrace) engelledi, hesaba döndü.
- Hata enjeksiyonu, düzeltme turunda gerçek model (qwen4): yakalama 84/84, yanlış alarm 0/75, düzeltme 76/77 sayısal +
  7/7 tuzak. Kalan tek vaka: model cwde'de 0x6BBA -> 0xFFFF6BBA diye ısrar etti (bit 15 = 0, yanlış) ve emülatörü suçladı;
  harness cevaba görünür uyarı ekledi (tasarlandığı gibi: sessiz geçmiyor). Rapor: runs/eval-20261206-2230-inject-model-model.md

## 2026-12-07: dev tekrarı ve dil telafisi

- **dev (verify, persona açık)**: 71/73, loose 73/73: bütün değerler doğru. Düşen ikisi lang-en-01/03: İngilizce soruya
  Türkçe cevap. Bu turun kodundan değil: persona.md 16:45'te değişmişti (v0.1 koşusundan sonra), ama lang ×3 tekrarla
  persona kapalıyken de kayıyor (İngilizce 1/6, Japonca 1/6); persona açık 2/6.
- **answer_language_hint** qwen4'te tekrar açık: tek koşuda düşen olmadığı için kapatılmıştı; ×3 ile açıkken İngilizce 6/6.
  Ders: telafi kararı tek koşudan verilmez (`--repeat 3`).
- **Japonca yeniden yazma hiç çalışmıyormuş**: kontrol devreye giriyordu, ama tam sohbetin sonuna "Japonca yeniden yaz"
  denince model İngilizce cevabı harfi harfine tekrarlıyordu (enjeksiyonla 2/2), ve bu sessizce geçiyordu. Şimdi bağlamsız
  ayrı bir çeviri isteği (`Agent._rewrite_japanese`), enjeksiyonla 3/3; başarısızsa not düşülür. Test: 161.
- İkisi birlikte lang ×3: 12/12. Japonca yeniden yazma 4 kez devreye girdi, 4'ü de Japonca döndü (eskiden 0).

## 2026-12-21: domain-neutral harness, references, and the use period

- **RE is the first pack, not the core.** Mirai is a local, verification-first agent harness for
  correctness-critical work. `packs/re/` owns RE tools, checks, verifier and eval; a future domain
  adds a pack, not a branch in `core/`.
- **Memory scope is `lockin`** (legacy `re` rows are migrated; `re`/`work`/`lock-in` are read
  aliases). Domain-specific note filtering moved to `Pack.memory_guard`; the RE pack rejects
  IOC/code. The core no longer knows what an IOC is.
- **Context:** default server is 96K; RE uses `mirai llm-server start --context 128k`; companion
  works at 96K. `Agent` caps to the server's declared context. Measured VRAM is ~7.27 GB for
  64K/96K/128K (the model itself); context profiles mainly change RAM/swap.
- **Verification:** deterministic checks stay primary. The claim verifier is still the same model
  for check code/judgement and keeps `?` labels. We will measure verifier false accept/reject and
  add evidence IDs / independent review only if the eval supports it; a second same-model pass is
  not assumed independent.
- **Research:** arXiv/public prior art scan is [PRIOR-ART.md](PRIOR-ART.md). Ideas are credited;
  no code is copied. REA is a possible tool source (TODO). BUSTA/small-model training is deferred.
  VIGIL's autonomous self-modification is not adopted; source remains read-only and proposals are
  human-reviewed.
- **Memory systems:** SQLite + FTS5 + provenance/forget remains. Keep raw episodes and stronger
  evidence links; MemWeaver/MemMachine graph ideas are delayed until a measured need.
- **UI:** `mirai chat` uses an inline `prompt_toolkit` input with history, slash completion,
  Ctrl+V clipboard image, `/image` `/clip` `/status` and a bottom status bar. No full-screen UI,
  no browser UI.
- **Name:** the character is Mirai; the harness may be renamed Starfruit Harness later. No code
  rename now.
- **Use period:** for 1-2 weeks, use Mirai on real work; bug fixes and failure collection come
  first. The roadmap/TODO is a holding list, not an immediate feature commitment.
- **Version 1.0.0:** README status is v1. `mirai chat` has a mascot/resource header (version,
  model, path, RAM/CPU/GPU/VRAM); `mascot.svg` is the project mascot. Gemini Carbon is a
  review-only contributor so far; bugs/contact go through GitHub Issues, with no telemetry.
- **Interface language:** CLI help, errors, status lines, banners, verification labels, memory
  and session messages are English. The answer marker is `Result:`; the old `Sonuç:` is still
  accepted by the parsers for compatibility. Code comments and historical docs remain Turkish
  for now and can be cleaned separately.
