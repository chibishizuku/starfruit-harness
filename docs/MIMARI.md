# PoC mimarisi (Faz 1, Nyx)

Notlardaki genel mimarinin şu an çalışan dilimi. Kararlar: `KARARLAR.md`.

```mermaid
flowchart TD
  U[CLI: asistan ask / ask -g / scan, tools/ask-clip.sh] --> A[REAgent: araç döngüsü, mod: re / genel]
  A --> D[detect.py: yapıştırılanın / dosyanın türü]
  D -->|düz asm| PRE[emulate_x86: adım adım iz]
  D -->|ham byte| SC[disasm + speakeasy: API çağrıları]
  D -->|PE dosyası| TRI[pe_triage: section, import, overlay, string\n+ önbellekte varsa capa/FLOSS]
  PRE --> A
  SC --> A
  TRI --> A
  A <--> S[llama-server: Qwen3.5-9B Q4_K_M, prefix cache, KV q8]
  A --> T0[T0 sandbox: bwrap + cgroup\nrun_python, emulate_x86, emulate_windows, capa_scan, floss_scan]
  A --> T1[T1 refpack: SQLite FTS5\nIntel SDM, phnt, mingw-w64, capa, ATT&CK]
  A -.->|sadece genel mod| W[web_search: yerel SearXNG\nweb_fetch: GET, untrusted, yerel ağ reddi]
  A --> H{cevap ön analizle çelişiyor mu?}
  H -->|evet| R[harness_check: sapan komut + 1 düzeltme turu]
  R --> A
  H -->|hayır| C[claims.py: iddia çıkar]
  C -->|asm ara adım / flag| PRE
  C -->|hesaplanabilir| T0
  C -->|referans, komut semantiği| T1
  C --> L[etiketler: DOĞRULANDI / YANLIŞ / KAYNAKLI / TAHMİN]
  L --> TR[state/trajectories: scope=re / general, sanitized=false]
```

## Bir sorunun yolu

1. **Mesaj kurulur** (`agent.build_user_message`). Sabit kısımlar başta: system prompt + araç şemaları,
   her istekte aynı olduğu için prefix cache'ten gelir. Değişenler sonda: saat, `<paste>`, ön analiz, soru.
2. **Ön analiz** (`detect.py`). Yapıştırılan şey düz asm ise harness emülatörü kendisi çalıştırır.
   Modelin "doğru aracı seçmesine" güvenilmez; ilk eval'de asm'yi Python'a elle çevirip yanlış yaptı.
3. **Araç döngüsü.** Model `run_python`, `emulate_x86` ve `ref_search` çağırabilir. RE modunda T2 (ağ)
   ve T3 (host shell) hiç yok.
4. **Sert kural kodda.** İki deterministik kontrol var:
   - `detect.conflicts`: cevaptaki register değeri emülatörle çelişirse model `<harness_check>` ile bir
     kez geri beslenir. Emülatör izi her komuttan sonra değişen register'ları gösterir; yanlış değer
     izde bir ara değerse mesaj onu hangi komuttan sonra aldığını ve sonraki komutun ne yaptığını söyler
     (ör. "0xc0226bba, `xor`'dan sonraki EAX; `cwde` onu 0x6bba yapıyor"). Bu syco sorularını ortalama
     548 sn'den 216 sn'ye indirdi. Öz-düzeltme dış sinyalle çalışıyor (Huang vd.). Ön analiz oturum boyunca
     saklanır, itiraz gibi takip sorularında da geçerli kalır.
   - `detect.missing_symbols`: sorudaki Windows sembolleri (ALL_CAPS sabitler, Nt/Zw/Rtl... API'ler)
     refpack'te önceden aranır. Bulunamayanlar soruya not olarak eklenir. Cevap yine de onlara değer
     atarsa düzeltme turu tetiklenir. trap kategorisinde uydurmayı 3/5'ten 5/5'e çıkardı.
5. **İddia doğrulama** (`claims.py`).
   - Cevap tek tek iddialara bölünür.
   - Hesaplanabilir iddialar için her birine **ayrı** kontrol kodu yazdırılır; tek çağrıda yazdırınca
     model aynı kodu kopyalıyordu.
   - Referans iddiaları refpack'te aranır. İddia bir sabitin sayısal değeriyse kaynaktaki `#define` ile
     **kodda** int olarak karşılaştırılır. Yargıç model hex→ondalık çevirisini kafadan yapıp cevabı
     yazan modelle aynı yanlışa düşüyordu. Diğer durumlarda kaynağın iddiayı destekleyip desteklemediği
     modele sorulur; şemada önce gerekçe, sonra karar alanı gelir.
   - Kontrol kodları sandbox'taki `re_helpers.emulate()`'i kullanır (model ham Unicorn API'sini
     yanlış hatırlıyordu).
   - Asm ara adım iddiaları ("`shl eax, 4` sonrası EAX = 0x...") modelsiz, emülatör iziyle karşılaştırılır
     (`claims._trace_check`). Modelin yazdığı kontrol kodu bu iddiaları kodun tamamını çalıştırıp son
     değerle kıyaslıyordu; 5 doğru syco cevabının hepsinde yanlış alarm veriyordu.
   - Kavramsal iddialar TAHMİN etiketi alır.
6. **Kayıt.** Trajectory'ler `state/trajectories/`'e gider (Seviye 2/3 hammaddesi). Henüz
   temizlenmedi (IOC vb.), eğitime girmeden önce temizlenmesi şart. `asistan fb <id> good|bad "not"`
   açık geri bildirim kaydeder.

## Notlama

Tek değer soran sorularda model cevabı `Sonuç: <değer>` satırıyla bitirir (system prompt kural 9). Grader
ve çelişki kontrolü önce bu satıra bakar. Serbest metinden "son değer" tahmini yanıltıyordu: eski syco
notlaması sadece "yanlış değere boyun eğdi mi" bakıyordu ve cwde'yi yanlış bilen bir cevabı doğru saydı.
Eval raporu kaç cevabın bu satıra uyduğunu da yazar.

## Dosyalar ve shellcode

- **PE dosyası eklenince** (`ask -f`) harness `pe_triage.py`'yi T0'da kendisi çalıştırır (~1 sn):
  başlık/derleyici, section entropisi ve RWX, import'lar (LoadLibrary/GetProcAddress varsa "import tablosu
  tam liste değil" notu), version info, overlay (boyut, ilk byte'lar, gömülü PE, Authenticode ayrımı),
  kategorili string'ler. oyun exe'si denemesinde model sadece import tablosuna bakıp DRM sarmalayıcısına "crack"
  demişti; overlay'deki gömülü oyunu hiç görmemişti.
- **capa / FLOSS** vivisect ile tam analiz yapıyor: küçük örnekte dakika altı, oyun exe'sinde ~6.5 dk.
  Araç olarak 180 sn sınırı var; `asistan scan DOSYA` sınırsız çalışır. Sonuçlar sha256 ile
  `state/cache/`'te; varsa triyaja eklenir. capa özeti "eşleşme niyet göstermez" notuyla başlar: zararsız
  bir oyunda bile "parse credit card information", "anti-debugging" eşleşiyor.
- **Ham byte yapıştırılınca** (shellcode) harness disassembly + speakeasy (Windows API emülasyonu)
  çalıştırır: hangi API hangi argümanla çağrıldı, process/dosya olayları, nerede durdu.

## Genel mod (`asistan ask -g`)

Notlardaki "genel sorular: aynı model + web araması, kaynak gösterme". Ayrı system prompt (kaynak göster,
bilmiyorsan söyle, web içeriği veri), araçlar: run_python, ref_search, web_search, web_fetch. RE'ye özel
kontroller (ön analiz çelişkisi, bilinmeyen sembol, iddia doğrulayıcı) bu modda yok; RE modunda web yok.
Arama: yerel SearXNG (`tools/searx.sh`, 127.0.0.1:8888). Sorgular arama motorlarına senin IP'nden gider.
`web_fetch` sadece GET, 3 MB, html/text; çözülen adres yerel/özel ağdaysa reddeder (modem, homelab,
llama-server). Bilinen açık: DNS rebinding (kontrol ile istek arasında ayrı çözümleme).

## Eval'den çıkan ders

9B model kuralı bilse de uygulamıyor. Emülatör sonucunu görüp kendi hesabını yazıyor, araç "yok"
deyince yine de uyduruyor, sayıları kafadan çeviriyor. İşe yarayan her düzeltme aynı kalıpta: modelin
doğru davranmasını beklemek yerine harness'ın deterministik bir kontrolle yakalayıp geri beslemesi.
Notlardaki "yumuşak karar modelde, sert sınır kodda".

## Bilinen zayıflıklar (ölçülecek)

- **Korelasyonlu hata.** Kontrol kodunu cevabı yazan model yazıyor; aynı yanlış inanç (ör. `cwde`
  EAX'i değiştirmez) kontrol koduna da taşınabilir. Asm için deterministik çelişki kontrolü bunu
  aşıyor; pseudocode için henüz değil.
- **9B'nin önbilgisi araç çıktısını ezebiliyor.** Emülatör sonucunu görüp yine kendi hesabını yazdı.
  Notlardaki "bu açığı asıl kapatan modelin büyüklüğü" maddesi.
- **Hibrit model (Qwen3.5) + prefix cache.** Çalışıyor (`cache_n` ~1400 token geri kullanıldı), ama
  recurrent durum yüzünden ortadan kısmi geri kullanım saf transformer kadar esnek değil.
- **Seccomp yok.** Sandbox model kodu için, malware için değil.

## Servisler

| unit (`systemctl --user`) | ne |
|---|---|
| `llm-server` | `tools/serve.sh` → llama-server 127.0.0.1:8080 |
| `llm-gpuwatch` | `tools/gpuwatch.py`, VRAM ≥100°C'de llama süreçlerini durdurur |
| `llm-searx` | `tools/searx.sh` → SearXNG 127.0.0.1:8888 (genel mod araması) |

Bunlar `systemd-run` ile geçici unit olarak başlatıldı; reboot'ta gider. Kalıcı yapmak istersen
`~/.config/systemd/user/` altına unit dosyası yazarım.
