# DSH'den okunabilecek tasarım dersleri (2026-12-21)

İncelenen kurulum: DeepSeek Harness **0.3.0-rc.4** (`web` profili). Kaynak belgeler:
`$DSH_INSTALL_DIR/docs/architecture.md` ve paket README'leri (`node_modules/@deepseek-ai/`).
Bu not DSH'yi kopyalamak için değil, hangi fikirlerin Starfruit/Mirai'ye taşınabileceğini görmek için.

## DSH'nin neden böyle kurulduğu

- **Her şey plugin.** Model adaptörü, araç kaydı, oturum kaydı, ajan döngüsü ve arayüz dahil her parça
  Cordis plugin'i; ayrıcalıklı bir çekirdek yok. Kayıtlar plugin kalkınca geri alınıyor (reversible effects).
- **Profil + bundle = bileşim.** Bir çalışan DSH, sıralı katmanlardan oluşan bir plugin ağacı; kullanıcı
  `cordis.patch.yml` ile ağacın her satırını değiştirebiliyor. HMR ile bazı değişiklikler yeniden başlatmadan
  uygulanıyor.
- **Seam (dikiş) tasarımı.** "Service Definition + Provider + Consumer" üçlüsü: dosya sistemi, sandbox,
  model adaptörü, alt-ajan sağlayıcısı aynı arayüzün arkasında değiştirilebiliyor. Bir sağlayıcı değişince
  ürünün tamamı değişiyor; çağıranlar fork'lanmak zorunda kalmıyor.
- **Oturum günlüğü tek gerçek.** "Model-visible ⟺ logged": modele giden her girdi oturum günlüğünden
  türetilebilir; mesaj listesi günlüğün türevi. Fork, resume, retry, compaction, transcript ve telemetri
  aynı kalıcı olaylardan geliyor.
- **Turn/step ayrımı.** Bir *step* = bir model isteği + çalışan araçlar; bir *turn* = sıfır veya daha çok
  step. Her aşamada olaylar var: `agent/pre-step`, `agent/request`, `llm/stream`, `tools/pre-execute`,
  `tools/post-execute`, `agent/turn-stopping`. Politika ve gözlem bu kancalara takılıyor.
- **Araç hattı.** Argümanlar önce donduruluyor/loglanıyor; `tools/pre-execute` allow/deny/ask diyor,
  monoton guard'lar bir reddi sonradan izin verilemez hale getiriyor; `tools/execute` etrafında timeout/bütçe
  sarmalayıcıları var; `tools/post-execute` sonucu inceleyip değiştirebiliyor. İptal, düzgün tool sonuçları
  üretiyor.
- **Model sözleşmesi sağlayıcıdan bağımsız.** `llm` paketi mesaj/parça sözlüğünü tanımlıyor; adaptörler
  kendi wire formatlarını çeviriyor. Model yetenekleri (context, çıktı tavanı, görsel, reasoning, system
  prompt güncelleme) istek öncesi doğrulanıyor. Retry, agent step sınırında ayrı bir plugin.
- **Arayüz de plugin.** Web/desktop, istemci slot'ları, temalar, ayarlar ayrı plugin'ler; sunucu ve UI
  arasında RPC/stream var. "Model-visible" ile "UI'da görünen" ayrımı net.
- **Karar ve katalog disiplini.** Mimari notlar (`.agents/notes/...`), üretilmiş config/persistence katalogları,
  tip-acknowledgement prosedürleri, testler ve migration zincirleri var.

## Starfruit/Mirai'ye taşınabilecek 5 şey

1. **Model-visible ⟺ logged.** Şu an trajectory'ler ve bellek iyi; ama tüm model bağlamı (persona, mod,
   paket, araç şemaları, bellek bloğu) tek bir kalıcı kayıttan yeniden kurulabilir olsa iyi olur.
   Özellikle hata ayıklama ve "neden bu cevap?" sorusu için.
2. **Araç politikası hattı.** `pre-execute` (allow/deny/ask) + monoton guard + `post-execute` inceleme
   katmanı, mevcut T0–T3 ve paket check'lerinin üstüne ince bir denetim katmanı ekler. Argümanı çalıştırma
   sonrası değiştirmek yerine önce dondur-up logla ilkesi.
3. **Sağlayıcı/model seam'i.** `LLM` istemcisini tek bir sözleşme (mesaj/parça/araç çağrısı) + adaptör
   olarak düşünmek; Strata, llama.cpp, OpenAI uyumlu uzak API'nin aynı sözleşmeye bağlanması.
   Yetenek doğrulaması (context, görsel, araç) istekten önce yapılmalı.
4. **Retry/iptal sınırı.** Model isteğini tekrar etmek ile ajan adımını tekrar etmek aynı şey değil.
   DSH'de retry ayrı bir plugin ve step sınırında çalışıyor; Starfruit'un `_loop` içindeki hata
   politikasını bu ayrımla sadeleştirmek mümkün.
5. **Karar kaydı.** DSH'nin "neden böyle" notları, yeni oturumun aynı tartışmayı tekrarlamamasını sağlıyor.
   Starfruit'un `KARARLAR/DEVIR/MIMARI` geleneği zaten bu; güncel mimariyi tek yerde tutmak (bu belge gibi)
   faydalı.

## Kopyalanmaması gerekenler

- Cordis plugin ağacı, onlarca paket, RPC/stream protokolü, desktop/web/telemetry katmanları: kişisel
  harness'ın "küçük ve okunabilir" hedefini bozar.
- Event-sourced oturum + migration zinciri: fork/resume/replay gibi ihtiyaçlar yoksa ağır.
- Her şeyi plugin yapmak: Starfruit'un `core + packs` ayrımı yeterli; yeni alan = yeni paket.

Kısacası DSH'nin dersi "çerçeve kur" değil: **dikişleri net sınırlarla ayır, modelin gördüğünü
kaydet, araçları politika hattından geçir, sağlayıcıyı değiştirilebilir tut.**
