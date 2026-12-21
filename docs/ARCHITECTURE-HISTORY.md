# Mimari (PoC, Nyx)

> Historical note: this document is in Turkish and describes the llama.cpp / Qwen3.5-9B period.
> For the current English overview see [ARCHITECTURE.md](ARCHITECTURE.md).
>
> **Tarihsel (2026-12-06):** Bu belge llama.cpp / Qwen3.5-9B dönemine aittir. Güncel kurulum:
> [ARCHITECTURE.md](ARCHITECTURE.md) — komut `mirai`, ana motor Strata, 128K context.

Notlardaki genel mimarinin şu an çalışan dilimi. Kararlar: `DECISIONS.md`. Notlar: `~/Downloads/llm-notlar-v2.md`.

## Büyük resim: çekirdek + paketler

```mermaid
flowchart TD
  U[CLI: mirai ask / ask -c / scan\ntools/ask-clip.sh] --> A[core/agent.py: araç döngüsü]
  CFG[config.py: modlar, persona\nconfig/profiles.toml: telafiler] --> A
  A <--> S[llama-server: OpenAI uyumlu API\nQwen3.5-9B Q4_K_M, prefix cache, KV q8]
  A --> CT[çekirdek araçlar\nrun_python T0, web_search, web_fetch]
  A --> P[paketler: packs/re\ndev, 3D ... aynı arayüzle]
  P --> PT[paket araçları\nref_search, emulate_x86, emulate_windows, capa, floss]
  P --> PC[context: ön analiz blokları]
  P --> CH[checks: deterministik kontroller]
  P --> V[verify: iddia doğrulayıcı]
  CH -->|tutmuyor| R[harness_check + kısa düzeltme turu]
  R --> A
  A --> TR[state/trajectories]
```

- **Çekirdek (`orchestrator/mirai/core/`)** alanı bilmez: ajan döngüsü, sandbox, web, LLM istemcisi,
  paket arayüzü, bellek.
- **Paket (`orchestrator/mirai/packs/<ad>/`)** bir alanın her şeyi: araçlar, kurallar, ön analiz, sert
  kontroller, iddia doğrulayıcı. Yeni alan = yeni klasör + `core/pack.py:load`'a bir satır; çekirdeğe dokunulmaz.
- **Mod** nasıl çalıştığını belirler (temperature, doğrulama), **paket** neyle çalıştığını. İkisi bağımsız:
  `mirai ask -c --pack re` companion modunda RE paketiyle çalışır.

## Dosyalar

```
config/profiles.toml          telafi anahtarları (small / large), her birinin hangi hatadan doğduğu
orchestrator/mirai/
  cli.py                      mirai ask / scan / fb
  config.py                   modlar (lockin, companion), persona, sampling, profil yükleyici
  core/
    agent.py                  Agent: mesaj kurma, araç döngüsü, paket kontrollerini çalıştırma
    pack.py                   Pack arayüzü + Repair (kontrolün modele geri beslediği düzeltme)
    tools.py                  Tool, ToolContext, run_python, web_search, web_fetch (+ örnek adresi engeli), shell
    llm.py                    llama-server istemcisi (/v1/chat/completions)
    memory.py                 bellek v0: not / ham kayıt, kapsam, getirme, unut
    sandbox.py                T0: bwrap + cgroup + seccomp, ağsız, her çalıştırmada boş /work; run_shell: modelin kalıcı home'u
    seccomp.py                sandbox'ın seccomp ret listesi (libseccomp, ctypes)
    framing.py                veri içindeki harness etiketlerini etkisizleştirme (`</untrusted>`, `<harness_check>` ...)
    web.py                    SearXNG araması, sayfa getirme (sadece GET, yerel ağ reddi)
  packs/re/
    __init__.py               REPack: kurallar, context, checks, verify
    tools.py                  RE araçları
    detect.py                 yapıştırılanın türü -> ön analiz; çelişki / sabit / sembol kontrolleri
    claims.py                 iddia çıkarıcı + doğrulayıcı
    refpack.py                T1 referans paketi (SQLite FTS5)
    scans.py                  capa / FLOSS (yavaş, önbellekli)
    ghidra/                   Ghidra headless: fonksiyon listesi + decompile (analiz sha256 ile önbellekli)
    dotnet_triage.py          .NET metadata (dnfile; sandbox içinde)
    box.py                    paketin sandbox çağrısı (yardımcı modüllerle)
    pe_triage.py re_helpers.py emu_template.py speakeasy_template.py   sandbox İÇİNDE çalışan kod
eval/                         generate.py, run.py, opencode_run.py, auto.jsonl (dev), heldout.jsonl, hard.jsonl, manual.jsonl
tests/                        modelsiz testler (sahte LLM; sandbox, refpack ve SQLite gerçek)
tools/                        serve.sh, gpuwatch.py, searx.sh, ask-clip.sh
```

## Araçlar ve kapsam (coverage)

| araç | nerede | ne |
|---|---|---|
| run_python | çekirdek, T0 | hesap, sandbox'ta hazır RE kütüphaneleri |
| web_search, web_fetch | çekirdek, salt okunur | SearXNG; örnekte geçen adreslere gidilmez |
| shell | çekirdek, kalıcı ama ağsız | modelin kendi home'u `state/agent-home` -> `/home/mirai`; host görünmez |
| ref_search | RE, T1 | refpack |
| emulate_x86, emulate_windows | RE, T0 | Unicorn (girdi takibiyle), speakeasy |
| capa_scan, floss_scan | RE, T0 | yetenek tespiti, gizlenmiş string'ler (önbellekli) |
| ghidra | RE, T0 | fonksiyon listesi, decompile (analiz önbellekli; `mirai scan` önceden yapar) |
| radare2 | RE, T0 | hızlı disasm, xref, string/section/import sorguları |
| dotnet_inspect | RE, T0 | .NET: referanslar, P/Invoke, tipler/metotlar, #US string'ler, kaynaklar |
| run_pseudocode | RE, T0 | yapıştırılan C / Hex-Rays pseudocode'u AYNEN gcc ile derler (`defs.h`); model sadece girdileri ve yazdırmayı ekler |

Her analiz aracının çıktısı `coverage:` satırıyla biter (REA'dan): tam / kısmi / hiç ve neyin görülmediği.
Amaç: "bulunamadı" ile "bakılmadı" karışmasın (capa zaman aşımı = "yetenek yok" değil; speakeasy sadece çalışan
yolu görür).

Ghidra notu: sandbox'ta çalışması için `/opt/ghidra` ve `/etc/java-openjdk` (Arch'ta JDK ayarları) salt okunur
bağlanır; proje önbelleği tek yazılabilir dizin.

## Modlar

| | lock-in | companion |
|---|---|---|
| ne için | odak isteyen iş, çoğunlukla RE | full focus gerektirmeyen işler, random konular |
| sampling (thinking) | temp 0.6, top_p 0.95 | temp 1.0, top_p 0.95, presence 1.5 |
| varsayılan paket | re | yok |
| iddia doğrulayıcı | açık | kapalı (doğrulama = kaynak göstermek) |
| web | açık | açık |
| persona | aynı (`config.PERSONA`, henüz boş) | aynı |

Temperature persona değil: yüksek temperature olası olmayan devamları da seçtirir; sohbette iyi, RE'de alakasız
şeyleri bağlatır. Sampling değerleri modele özel (Qwen önerileri); model değişince kontrol edilir.

## Bir sorunun yolu

1. **Mesaj kurulur** (`Agent.build_user_message`). Sabitler başta: persona + mod kuralları + paket kuralları +
   araç şemaları; her istekte aynı olduğu için prefix cache'ten gelir. Değişenler sonda: saat, ekli dosyalar,
   `<paste>`, paketlerin ön analiz blokları, soru, (telafi) cevap dili ipucu.
2. **Paket context'i** (`REPack.context`).
   - Yapıştırılan şey asm ise emülatör, ham byte ise disasm + speakeasy, PE dosyası eklendiyse triyaj
     (`detect.py`). Asm'de snippet içi kontrol akışı da emüle edilir (koşullu/koşulsuz atlama, `loop`, etiketler,
     IDA'nın `short` biçimi). Yapıştırmada tanımı olmayan hedefe atlama "snippet'ten çıkış" olarak raporlanır;
     `call`/`ret`/`int`/dolaylı atlama ön analize girmez. 10000 komut sınırı.
   - **Kapalı mı:** emülatör her komutun okuduğu register'ları (Capstone, bayt maskesiyle: `mov al,5 / cwde`
     AH'yi okur) ve verilmemiş bellek okumalarını izler. Kod kendi yazmadığı bir değere bağlıysa sonuç "NOT
     closed": modele "varsayılan girdilerle örnek koşu" diye gösterilir, emülatör çelişki kontrolü ve iz
     karşılaştırması devreye GİRMEZ (bilinmeyen girdide emülatörün değeri cevap değil; dayatmak yanlış öğretir).
     Dev + held-out'taki 34 asm sorusunun hepsi kapalı ve beklenen değerle aynı (kontrol edildi). Ön analiz **her zaman** yapılır (çelişki kontrolü ona dayanıyor); modele gösterilmesi
     telafidir (`preanalysis_in_prompt`). İlk eval'de 9B asm'yi Python'a elle çevirip yanlış yapmıştı.
   - Sorudaki Windows sembolleri refpack'te aranır; bulunamayanlar not olarak eklenir (telafi
     `unknown_symbol_notice`).
   - Örnekte ve ekli dosyalarda geçen adresler (URL, domain, IP) `web_fetch`'e kapatılır (tam eşleşme).
3. **Araç döngüsü.** Model araç çağırır, harness çalıştırır. Telafiler: metin içinde yazılmış araç çağrısını
   yakalamak (`raw_tool_call_catch`), boş cevapta thinking kapalı tekrar (`empty_answer_retry`). Sunucu
   500'leri ve adım limiti telafi değil, sağlamlık; her zaman açık.
4. **Sert kontroller** (`REPack.checks`, sırayla, güncel cevap üzerinde). Tutmuyorsa `<harness_check>` ile kısa
   bir düzeltme turu (öz-düzeltme sadece dış sinyalle, Huang vd.):
   - emülatör çelişkisi: cevaptaki register değeri emülatörle tutmuyor. Telafi `trace_hint` açıksa mesaj, yanlış
     değerin hangi komuttan sonraki ara değer olduğunu da söyler (syco 548 sn -> 216 sn).
   - sabit çelişkisi: cevabın değeri kaynaktaki `#define`'la tutmuyor (int olarak, kodda karşılaştırılır).
   - bilinmeyen sembol: refpack'te olmayan bir sembol cevapta varmış gibi anlatılıyor.
   - pseudocode çelişkisi: cevabın `Sonuç:` değeri, yapıştırılan rutinin aynen derlenmiş çıktısında yok. Çıktı aynı
     yapıştırma için oturum boyunca geçerli (itiraz turunda araç tekrar çağrılmasa da). Rutin modelden bağımsız;
     girdiler ve yazdırma modelin, yani o kısım hâlâ yanılabilir (coverage satırı bunu söyler).
5. **İddia doğrulama** (`claims.py`, lock-in modunda). Cevap iddialara bölünür:
   - hesaplanabilir: her iddiaya **ayrı** kontrol kodu yazdırılır, sandbox'ta çalışır (tek çağrıda model aynı
     kodu kopyalıyordu). Asm ara adım iddiaları modelsiz, emülatör iziyle karşılaştırılır.
   - referans: refpack'te aranır; sabit değerleri kodda karşılaştırılır, diğerlerinde yargıç model. İddiada
     SDM'de tanımlı bir komut geçiyorsa (önekler hariç; önce `backtick` içi) o komutun SDM sayfası başa konur:
     modelin sorgusu "lock cmpxchg" önek yüzünden alakasız mingw header'larına gidiyordu.
   - kavramsal: TAHMİN.
   - Etiket kararın kaynağını gösterir: emülatör izi ve `#define` karşılaştırması deterministik (DOĞRULANDI,
     YANLIŞ, KAYNAKLA ÇELİŞİYOR); modelin yazdığı kontrol kodu ya da yargıç model `?` ile (DOĞRULANDI?, YANLIŞ?,
     KAYNAKLA ÇELİŞİYOR?). Baseline'da doğru cevaplardaki alarmların çoğu modelin hatalı kontrol kodundandı.
6. **Kayıt.** `state/trajectories/` (mod, paketler, profil dahil). `sanitized: false`. Eğitim verisi öncesi
   `mirai sanitize` -> `state/trajectories-clean/` (`core/sanitize.py`): URL, domain (bilinen uzantılarla),
   IP, e-posta, hash, Windows/UNC yolu, registry, kullanıcının kendi yolları yer tutucuyla değişir; dosya
   hash'leri atılır; asm ve akıl yürütme kalır. Sadece scope=re; kişisel kapsamlar hiç işlenmez (kiralık GPU'ya
   gitmez). Kodlanmış IOC'leri tanımaz: ihracat öncesi gözden geçirme şart. `mem forget` temiz kopyayı da siler. `mirai fb <id> good|bad "not"` açık geri bildirim.

## Skill kütüphanesi (`core/skills.py`)

Skill = prosedür dokümanı (`name:`, `description:` + içerik). System prompt'a sadece dizin girer (sıralı, sabit:
prefix cache bozulmaz); içerik `skill` aracıyla gerektiğinde gelir. Yetenek eklemez, yol gösterir; doğruluğu sert
kontroller belirler.

- Paketle gelen: `packs/re/skills/` (unknown-pe-triage, api-hash-resolution, decode-routine). Olgu değil prosedür.
- Onaylı: `state/skills/`. Modelin taslakları kendi home'unda `skills-draft/`; `mirai skill approve AD` içeriği
  gösterip onay ister. Onaysız taslak yüklenmez (örnekten gelen injection kalıcı talimat olamaz).
- Notlardaki "araç öğrenme: dene (shell) -> beceri notu yaz (taslak) -> doğrula -> kütüphaneye ekle (onay)".

## Context yönetimi (uzun görevler; büyük model için de geçerli tasarım)

Notlar: "context uzun görev ortasında doluyor -> sıkıştırma; görevin hedefi ve son adımlar korunur". Anthropic'in
yaklaşımıyla aynı yön: büyük context daha iyi değil, kalite uzadıkça düşüyor (Claude Code 1M modellerde ~400K'da
sıkıştırıyor). Katmanlar, ucuzdan pahalıya:

1. **Context'e sokmamak:** büyük araç çıktısı kırpılı (sandbox 16K karakter), coverage satırıyla; Ghidra/capa
   sonuçları önbellekte, tekrar istenebilir. (Nihai: REA gibi özet + sayfalı görünüm + kanıt ID'si.)
2. **Eski araç çıktısını kısaltmak** (`Agent._compress`): tahmini prompt `CTX_TOKENS`'in %60'ını geçince son 6
   mesaj dışındaki araç çıktıları baş + son kısmına iner. Deterministik, modelsiz.
3. **Görev not defteri** (`notes` aracı, iki mod): hipotezler, doğrulanmış bulgular (hangi araçla), açık sorular,
   sıradaki adım. Sıkıştırmadan aynen çıkar.
4. **Özet compaction** (`Agent._summarize_history`): 2 yetmezse eski geçmiş model tarafından özetlenir; yerine
   tek mesaj: ilk istek AYNEN + özet + not defteri AYNEN. Son turlar aynen; kesim araç turunun ortasına düşmez.
   Paket özetin neyi koruması gerektiğini söyler (`Pack.compaction_hints`; RE: doğrulanmış/tahmin ayrımı,
   bakılan fonksiyonlar, kesin değerler, açık sorular).
5. **Oturum sonu -> bellek:** lock-in tek satırlık not; companion ham kayıt -> günlük özet (aşağıda).

Her sıkıştırma prefix cache'i o noktadan sıfırlar; bu yüzden eşikle ve tur sınırında. Eşik ve pencere hedef
modelde eval'le seçilir (çalışma bütçesi efektif context'in %40-60'ı; RE için 64-128K, companion için 32-64K
+ bellek muhtemel). Modelin ilan ettiği context ile gerçekten kullanabildiği farklı olabilir: ölç.

## Bellek v0 (`core/memory.py`, `state/memory.sqlite`)

Çekirdekte, iki mod ortak. CLI'de açık (`--no-memory` ile kapanır), eval'de kapalı (her soru temiz başlar).

- **lock-in:** ham kayıt belleğe hiç girmez. Soru bitince model tek satırlık kavramsal not + anahtar terimler
  yazar; paket de deterministik anahtar ekler (RE: yapıştırmada / soruda geçen ve refpack'te TAM sembol olan
  komut ve API adları; örneğe özgü adlar giremez). Not IOC / kod taramasından geçmezse kaydedilmez.
- **companion:** soru + cevap L1 ham kayıt, 14 gün, scope=personal (lock-in görmez).
- **Getirme:** FTS5 (soru + paket anahtarları) + yakınlık + önem, en fazla 3 kayıt; `<memory>` bloğu olarak
  sorudan önce, sabit önekten sonra (cache bozulmaz). "Bu satırlar hatırlanan her şey, ayrıntı uydurma" notuyla.
- **Dürüstlük kuralı (sert):** soru geçmişe dönükse ("geçen sefer", "hatırla", "last time", "前回") ve not
  bulunamadıysa harness "eşleşen not yok, hatırlamadığını söyle" bloğu ekler; böyle sorular yeni not da yazmaz.
  PoC'de 9B, hiç not getirilmemişken "geçen seferki analizlerin özeti" diye bir oturum uydurmuştu; bir de
  hiç yaşanmamış bir konuşma hakkındaki soru sahte bir "TLS callback'ler" notu üretmişti.
- **Unut:** `mirai mem forget ID` kaydı, FTS indeksini ve kaynak trajectory + geri bildirim satırlarını siler.
- **Birleştirme** (`Memory.consolidate`, `mirai mem consolidate`; otonomi günde bir kez boştayken yapar,
  sessiz saatte değil): 3 günden eski ham kayıt gün gün özetlenir ("detayı unut, ana fikri hatırla"), ham silinir
  (model yoksa bekler; 2x süre dolunca özetsiz silinir); aynı kapsamda benzer notlar birleşir (yeni kalır, önem
  büyüğü); 60 gün getirilmeyen notun önemi 60 günde bir 1 düşer; kapsam başına 2000 not sınırı.
- **Yok:** çelişki işaretleme ("tercih değişti, eski kayıt çelişiyor"), L3/L4 yazımı, embedding'ler, sensitive'i
  "sen açınca" getirme, KV snapshot geçersiz kılma (snapshot henüz yok).

## Otonom döngü v0 (companion, `autonomy.py`)

Notlar: "kendiliğinden davranış = harness'ın modeli zamanlayıcıyla çağırması"; "yumuşak karar modelde, sert sınır
kodda". Varsayılan KAPALI. Ayarlar `config/autonomy.toml`, durum `state/autonomy/`.

Her `mirai life tick`:
1. **Sert sınırlar (kod, model aşamaz; biri tutarsa model hiç çağrılmaz):** kapalı mı; susturuldu mu
   (`mirai sus 3h`); uyanma zamanı geldi mi; sessiz saat (23:00-09:00); kullanıcı son 15 dakikada `ask`
   kullandı mı (sen yazarken arka plan durur); model sunucusu açık mı (otonomi sunucuyu AÇMAZ); GPU watchdog
   "ok" mi.
2. **Yumuşak karar (model, JSON şema):** uyku / hayal / araştırma / mesaj + sonraki uyanma önerisi + yeni merak.
   Girdi: son düşünceler, merak listesi, bellekten son notlar, seçilmiş akışların başlıkları (untrusted). Persona
   ve companion kuralları system prompt'ta. Temperature 1.1.
3. **Kod uygular:** uyanma 30 dk - 8 saat arasına sıkıştırılır; mesaj günlük 3 ile sınırlı (aşarsa günlüğe
   düşer); son düşüncelere çok benzeyen düşünce atılır ve uyanma ertelenir (tekdüzelik); araştırma sonucu
   günlüğe + belleğe `untrusted` girer (L3'e yükselmez).

Yetki: T1 (web salt okunur, bellek okuma) + ağsız shell/sandbox. Çıktılar: `mirai journal` (günlük),
`mirai journal --inbox` (gelen mesajlar), masaüstü bildirimi (`notify-send`).

Çalıştırma (zamanlayıcı; açmak senin kararın):
```sh
mirai life on
systemd-run --user --unit=llm-life --on-calendar='*:0/5' -E MIRAI_SEARX=http://127.0.0.1:8888 \
  /data/llm/repo/.venv/bin/mirai life tick
```

Persona: `config/persona.md` (Yuzuru yazar; git'e girmez, şablon `config/persona.example.md`; HTML yorumları modele gitmez; boşsa persona yok). İki modda aynı.

Yok (nihai): sleep-time compute (gece bellek birleştirme, olası soruları önceden düşünme), uyanma kararının
olaylara bağlanması (ör. yeni RSS girdisi), KV snapshot'tan uyanma, bildirime cevap verme.

## Altyapısı hazır, varsayılan kapalı özellikler (`config/features.toml`, `mirai features`)

Hedef sunucuda / Mac'te anahtarla açılır. `features.toml` yayınlanan varsayılanlar (hepsi kapalı); makineye özel
açma `config/features.local.toml`'da (git dışı, üstüne yazılır).
Komut adı `mirai` (paket klasörü `mirai`), ortam değişkenleri `MIRAI_*` (eski `ASISTAN_*`
de okunur). Hepsi modelsiz testlerle sınandı; gerçek ortamda ilk açılışta
kontrol edilmeli.

| özellik | ne | önkoşul / sınır |
|---|---|---|
| `learning` | Seviye 2 düzeltme çiftleri (`fb --fix`), STaR (`learn star`), SFT/DPO dışa aktarım, LoRA eğitimi (`learn train`: TRL ya da MLX), GGUF'a çevirme, held-out kapısı, `activate` / `rollback`; `serve.sh` etkin adapter'ı `--lora` ile yükler | `base_model` = GGUF'un HF karşılığı. **Eğitim adımı Nyx'te hiç çalıştırılmadı** (`--dry-run` doğrular). Kiralık GPU'da kişisel veri hiçbir ayarla girmez. Her eğitim tüm veriyle sıfırdan |
| `kv_snapshot` | `mirai chat` oturumu kapanınca slot KV'si diske, `--resume` ile geri | model değiştiyse atılır; `mem forget` hepsini siler. Hibrit modelde (Qwen3.5) slot kaydının davranışı denenmedi |
| `t2` | `shell_net`: modelin home'u + internet | pasta ile ayrı ağ namespace'i (ev ağı/host görünmez; pasta yoksa sunulmaz), izinli mod (companion), kullanıcının başlattığı oturum |
| `t3` | `host_shell`: gerçek sistem, her komut terminalden onaylı | onaysız çalışmaz; `snapshot_command` yoksa T3 hiç sunulmaz (snapshot'sız için açıkça `allow_no_snapshot = true`), başarısızsa komut çalışmaz; onay ekranında kontrol karakterleri görünür (`cli.visible`); `state/t3-log.jsonl`; otonomi / web / eval'de yok |
| `web_api` | `mirai web`: sayfa + `POST /api/ask` (token) | varsayılan 127.0.0.1; uzaktan = WireGuard IP'si (TLS yok, şifreleme WireGuard'da); T3 yok |

Süren konuşma `mirai chat` anahtarsız çalışır (oturum metni kaydedilir, `--resume ID|last`).
Discord ses kurulmadı: persona'ya ve ses hattına bağlı; içi boş iskelet yanıltıcı olurdu.

## Telafiler (compensations)

Zayıf bir modelin belli bir hatasını harness'ta kapatan yamalar; `config/profiles.toml`'da tek tek anahtar.
`small` (PoC 9B) hepsi açık, `large` hepsi kapalı. Hangisinin gerekli olduğuna eval karar verir:
`eval/run.py --profile small --off trace_hint` ile tek birini kapatıp aynı seti koşmak.

Telafi **olmayanlar**: sandbox ve yetki seviyeleri, deterministik kontroller (4. adım), iddia doğrulayıcı,
refpack, örnek adresi engeli. Büyük modeller de kafadan hex'te yanılır; bunlar sigorta.

## Eval

- `auto.jsonl` = **dev** (67 yayınlanan + yerel sorular, 9B'yi ayarlarken kullanıldı), `heldout.jsonl` = **held-out**
  (43 soru, farklı tohum, yeni tuzaklar; hiç bakılmadı), `hard.jsonl` = ön analizin cevabı vermediği sorular (14: call,
  open, lie), `manual.jsonl` = kavramsal.
- `opencode_run.py`: aynı soruları aynı notlayıcıyla OpenCode'a sorar (harness farkı; OpenCode bwrap içinde).
- Biçim isteği (`Sonuç: <değer>` satırı) eval'in kendisinde, soru metnine `run.py` ekliyor. Grader harness'ın
  `final_line_rule` telafisine bağlı değil.
- `companion.jsonl` (12): dil, terim korunması, dürüstlük, itiraz, web + kaynak. `--repeat N` gürültüyü ve
  kararsız soruları ölçer. Açıklama kalitesi rapordaki "Okunacaklar"da elle okunur.
- Rapor başında set, mod ve profil yazar. Ayrıntı: `eval/README.md`.

## Eval'den çıkan ders

9B model kuralı bilse de uygulamıyor. Emülatör sonucunu görüp kendi hesabını yazıyor, araç "yok" deyince yine
de uyduruyor, sayıları kafadan çeviriyor. İşe yarayan her düzeltme aynı kalıpta: modelin doğru davranmasını
beklemek yerine harness'ın deterministik bir kontrolle yakalayıp geri beslemesi. Notlardaki "yumuşak karar
modelde, sert sınır kodda".

## Bilinen zayıflıklar

- **Korelasyonlu hata.** İddia doğrulayıcının kontrol kodunu cevabı yazan model yazıyor. Asm (emülatör) ve
  pseudocode (aynen derleme) için deterministik çelişki kontrolü bunu kısmen aşıyor; girdileri yine model veriyor.
- **9B'nin önbilgisi araç çıktısını ezebiliyor.** Notlardaki "bu açığı asıl kapatan modelin büyüklüğü".
  Örnek (2026-12-03): CAS döngüsünde 9B "`cmpxchg` `[esi]`'yi EDX ile karşılaştırır" dedi (EAX olmalı). SDM sayfası
  yargıca gösterildiği hâlde 9B yargıç bunu çelişki değil TAHMİN olarak etiketledi. Komut semantiği iddiası açık
  girdili kodda emülatörle deterministik yakalanamıyor; kontrol kodunu yine aynı model yazar.
- **Hibrit model (Qwen3.5) + prefix cache.** Çalışıyor, ama recurrent durum yüzünden ortadan kısmi geri kullanım
  saf transformer kadar esnek değil.
- **Seccomp ret listesi, allowlist değil** (2026-12-06): iç içe namespace, mount, ptrace, bpf, io_uring, keyring, kernel
  modülü EPERM. Sandbox model kodu için, malware için değil.
- **Veri / talimat ayrımı metinde:** veri içindeki harness etiketleri etkisizleştirilir (`core/framing.py`), ama model
  yine de veri içindeki düz metin talimatlara uyabilir; bunu prompt kuralları ve sert sınırlar (T2/T3 yok, örnek adresi
  engeli) karşılıyor, kod tam çözemez.
- **Web:** genel olmayan adresler (`is_global`, CGNAT dahil) reddedilir; ad bir kez çözülüp o IP'ye bağlanılır (DNS
  rebinding kapandı, 2026-12-06). Örnek adresi engeli, örnekte geçen adı ve onun alt alan adlarını kapatır; örnekte
  geçmeyen başka bir alan adını engellemez. Sorgular arama motorlarına senin IP'nden gider.

## Servisler

| unit (`systemctl --user`) | ne |
|---|---|
| `llm-server` | `tools/serve.sh` → llama-server 127.0.0.1:8080 |
| `llm-gpuwatch` | `tools/gpuwatch.py`, VRAM eşiğinde llama süreçlerini durdurur |
| `llm-searx` | `tools/searx.sh` → SearXNG 127.0.0.1:8888 (web araması, iki mod) |

`systemd-run` ile geçici unit; reboot'ta gider. Komutlar: `HANDOFF.md` İşletme.
