# Kodu okuma rehberi

> Code-reading guide; written in Turkish. English entry points:
> [../README.md](../README.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

Kodun çoğunu Claude yazdı; hedefler, mimari ve kararlar Yuzuru'nun. Bu yüzden asıl darboğaz review: testler ancak
akla gelen hataları yakalar. Bu rehber ~8.7 bin satırı (Python + birkaç shell) hangi sırayla okuyacağını, her
dosyanın neden var olduğunu ve **yanılırsa en çok zarar verecek yerleri** gösterir.

Okuma biçimi (öğrenme tarzına göre): önce bulanık harita (aşağıdaki "bir sorunun yolu"), sonra katman katman baştan
sona, en sonda riskli yerlere geri dönüp "burada yanılırsa ne olur" sorusuyla.

## Harita

```
cli.py ── kullanıcı girişi (ask, chat, mem, life, learn ...)
  │
core/  ── alanı bilmeyen çekirdek
  agent.py    araç döngüsü, mesaj kurma, sıkıştırma, paket kancaları
  tools.py    araç şemaları + çekirdek araçlar (run_python, web, shell, T2/T3)
  sandbox.py  bubblewrap + cgroup izolasyonu (T0)
  llm.py      llama-server istemcisi
  memory.py   bellek (kapsamlar, getirme, birleştirme, unutma, kimlik belleği)
  session.py  süren konuşma + KV snapshot      web.py  arama/getirme (SSRF korumalı)
  seccomp.py  sandbox'ın seccomp filtresi      framing.py  veri içindeki harness etiketlerini etkisizleştirme
  skills.py   skill kütüphanesi                sanitize.py  trajectory'lerden IOC temizleme
  pack.py     paket arayüzü
  │
packs/re/ ── RE paketi: ön analiz, araçlar, deterministik kontroller, iddia doğrulayıcı
  │
autonomy.py, web_api.py, learning/ ── çevre (varsayılan KAPALI)
eval/  ── ölçüm      tests/  ── modelsiz testler
config.py, config/*.toml ── modlar, prompt'lar, telafiler, anahtarlar
```

## Bir sorunun yolu (`mirai ask` → cevap)

1. `cli.py` `cmd_ask`: argümanlar, stdin/clipboard yapıştırması, `Agent` kurulur, bellek verilir.
2. `core/agent.py` `Agent.__init__`: mod (`config.MODES`), paketler (`core/pack.py load`), araç listesi, system
   prompt = persona + mod kuralları + paket kuralları (sabit kısım başta: prefix cache).
3. `Agent.ask` → `build_user_message`: saat/host, ekli dosyalar, `<paste>`, **paketin ön analizi**
   (`packs/re/__init__.py context` → `detect.py`: yapıştırılan asm ise harness emülatörü KENDİSİ çalıştırır),
   bellek bloğu, soru.
4. `_loop`: model araç çağırır → `tools.execute` → çoğu `sandbox.py` içinde çalışır → sonuç geri eklenir.
   Context uzarsa `_compress` / `_summarize_history`.
5. Paket kontrolleri (`packs/re/__init__.py checks`): cevap emülatörle, header'la, derlenen pseudocode'la çelişiyorsa
   `<harness_check>` ile bir düzeltme turu.
6. (İsteğe bağlı) `verify` → `packs/re/claims.py`: cevaptaki iddialar çıkarılır, etiketlenir.
7. `cli.py`: `memory.record_turn` (lock-in: tek satırlık kavram notu, IOC filtreli; companion: ham kayıt).

Bu yolu bir kez baştan sona takip etmek dosyaların yarısını bağlamıyla okutur.

## Okuma sırası

Her turun sonunda ilgili testleri oku: testler "bu dosya neyi garanti ediyor" sorusunun cevabı.

**Tur 1: çekirdek (~1.3 bin satır).** `config.py` → `core/llm.py` → `core/framing.py` → `core/tools.py` → `core/sandbox.py` → `core/seccomp.py` →
`core/pack.py` → `core/agent.py`. Testler: `test_core.py` (ilk yarı), `test_tiers.py`, `test_review_fixes.py`.

**Tur 2: RE paketi (~2.4 bin).** `packs/re/__init__.py` (kurallar + kontroller) → `detect.py` (ön analiz) →
`emu_template.py` ve `re_helpers.py` (sandbox içinde çalışanlar) → `tools.py` → `refpack.py` → `claims.py` →
geri kalanlar (`pe_triage`, `scans`, `ghidra/`, `dotnet_triage`, `speakeasy_template`). Testler: `test_core.py`
(RE kısmı), `test_verifier_adversarial.py`.

**Tur 3: bellek ve süreklilik (~700).** `core/memory.py` → `core/session.py` → `core/sanitize.py` →
`core/skills.py`. Testler: `test_memory.py`, `test_session.py`, `test_sanitize.py`.

**Tur 4: çevre (~1 bin).** `cli.py` → `core/web.py` → `autonomy.py` → `web_api.py`. Testler: `test_web.py`,
`test_autonomy.py`.

**Tur 5: kapalı deneyler (~500).** `learning/` (hiç gerçek eğitim çalışmadı). Test: `test_learning.py`.

**Tur 6: ölçüm (~900).** `eval/run.py` (grader'lar) → `eval/generate.py` (doğru cevaplar nasıl üretiliyor) →
`eval/drift.py`.

## Yanılırsa en çok zarar verecek yerler

Önem sırasıyla. Her biri için okurken sorulacak soru.

| Yer | Neden kritik | Okurken sor |
|---|---|---|
| `packs/re/claims.py` | Yanlış bir iddiaya DOĞRULANDI/KAYNAKLI demek, hiç doğrulamamaktan kötü: etikete güvenirsin. | Hangi etiket deterministik, hangisi model kararı? `_trace_check`, `_numeric_check`, `_same_bits`, `_looks_like_real_check` yanlış iddiayı nasıl geçirebilir? (Döngüde aynı komut: tur belirtilmemişse ve turlar farklıysa karar modele kalır; `_ordinal` turu yanlış okursa ne olur?) |
| `packs/re/__init__.py` kontrolleri ve `detect.py` | Ön analiz yanlışsa model doğru cevabı "düzeltir". `closed` (girdiler kapalı mı) yanlış ayarlanırsa açık girdili emülasyon ground truth sayılır. | Kontrol hangi durumda tetiklenmez? Emülatör çıktısı parse edilirken ne kaybolabilir? |
| `core/sandbox.py` | Model kodu ve araçlar burada çalışır. Bir bind fazla = host'a erişim. seccomp yok (bilinçli). | `--bind` ile yazılabilir bağlananlar neler? `_source_view` neyi gizliyor, neyi gizlemiyor? Ağ hangi durumda açılıyor (`net`)? |
| `core/framing.py` ve etiketler | Veri `</untrusted>` / `<harness_check>` yazıp harness'ın sesini taklit edebilir. | Yeni bir harness etiketi eklendiyse `TAGS`'e girdi mi? Veri modele etkisizleştirilmeden giden başka bir yol var mı? |
| `core/tools.py` T2/T3 ve `core/web.py` | T3 host shell'i (onaylı), web_fetch SSRF koruması (özel IP'ler, DNS pinleme). | Onay atlatılabilir mi? Yönlendirme (redirect) iç ağa gidebilir mi? |
| `core/memory.py` | IOC filtresi kaçırırsa örnek göstergeleri belleğe/eğitime sızar; kapsam yönlendirmesi bozulursa companion'daki benzetme lock-in'e "kaynak" olur; `forget` eksikse unutulan geri gelir. | `READ_SCOPES`/`WRITE_SCOPE` doğru mu? `IOC` regex'i neyi kaçırır? `forget` türetilmiş her şeyi siliyor mu? |
| `autonomy.py` | Limitler kodda olmalı (sessiz saat, mesaj sınırı, "meşgulken çalışma"). Feed'ler untrusted. | Model limiti prompt'la aşabilir mi, yoksa kod mu karar veriyor? |
| `eval/run.py` grader'ları | Grader hatası model hatası gibi görünür (2026-12-06: "collide" ≠ "collision", trap-8). Yanlış pozitif daha tehlikeli: kötü model iyi görünür. | Her notlama yolu için: yanlış bir cevap nasıl "✓" alabilir? |
| `config.py` prompt'ları | Kod değil ama davranışın büyük kısmı. Örnekler kalıplaşır, kelimeler konu çağırır (persona'daki "crisis" kelimesi bir kez intihar yorumu getirdi). | Bu cümle olmasa ne değişir? Örnek, test sorusunun cevabını sızdırıyor mu? |

## Okurken not al

Bulduğun her şeyi tek satırla `docs/READING-NOTES.md`'ye (ya da kendi notlarına) yaz: dosya:satır, ne gördün,
"hata / anlamadım / gereksiz" etiketi. "Anlamadım" da değerli: açıklanamayan kod ya gereksizdir ya da yorum ister.
