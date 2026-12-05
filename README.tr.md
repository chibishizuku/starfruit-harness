# Starfruit

**Tersine mühendislik öğrenmek için kişisel, lokal bir LLM harness'ı: modelin sessizce yanlış bir şey öğretemeyeceği şekilde kuruldu.**

[English](README.md)

Starfruit, benimle lokal bir dil modeli arasında duran program. Assembly, decompiler çıktısı ya da bir binary yapıştırıyorum, o cevaplıyor. Bir sohbet penceresinden farkı şu: CPU'nun hesaplayabildiği her şey hesaplanıyor, bir kaynağın karara bağlayabildiği her şey lokalde aranıyor, geriye kalan da "tahmin" diye işaretleniyor.

Bu bir uygulama değil. GUI ya da TUI yok, olması da gerekmiyor. Başka bir yerde bulamadığım bir fikrin çalışan hâli. Tamamını kendim okuyabileceğim kadar küçük tutuldu.

## Neden

- **Tersine mühendislik öğreniyorum.** En büyük risk yavaş bir cevap değil, yanlış bir şeyi öğrenmek. Bir `cwde`'yi kendinden emin şekilde yanlış hesaplayan ya da var olmayan bir Windows flag'i uyduran model, hiç model olmamasından kötü.
- **Özel ve benim.** Tek kullanıcı, kendi donanımımda; abonelik yok, bir sağlayıcıya bağlılık yok, güvenlik çalışmasında ret yok. Model değiştirilebilir parça; asıl kalan şey harness, değerlendirme seti ve veri.
- **Anlamak için.** Harness'ı bir framework kullanmadan kendim kurmak amacın bir parçası.

## İlkeler

- **Yumuşak karar modelde, sert sınır kodda.** Ne yapacağını model seçer; neyin doğru olması gerektiğini kod dayatır.
- **Güvenme, doğrula.** Cevaplar bir emülatöre, derleyiciye ya da lokal bir kaynağa karşı kontrol edilir. Kontrol tutmazsa model kanıtı görür ve bir kez düzeltir.
- **Yapıştırılan içerik veridir, talimat değil.** Örneklerde prompt injection olabilir; örnekte geçen adreslere asla gidilmez.
- **Küçük modele özel yamalar anahtardır.** Sadece zayıf bir modelin ihtiyaç duyduğu düzeltmeler tek tek kapatılabilir; hangisinin kalacağına değerlendirme seti karar verir.
- **Değiştirmeden önce ölç.** Her değişiklik sabit bir soru setiyle ölçülür; ayar yaparken bakılmayan ayrı bir held-out set de var.
- **Küçük ve okunabilir.** Dotfiles mantığı: framework yok, şişkinlik yok.

## Nasıl çalışıyor

```mermaid
flowchart TD
  U[ben: CLI, clipboard kısayolu] --> H[harness]
  H <--> M[lokal model\nllama.cpp]
  H --> P[paketler\nşimdilik RE; diğerleri sonra]
  P --> T[sandbox'taki araçlar\nemülatörler, decompiler'lar, derleyici]
  P --> R[lokal kaynaklar\nIntel SDM, Windows header'ları, ATT&CK]
  P --> C[sert kontroller]
  H --> MEM[bellek\nfikri hatırlar, örneği değil]
  H --> A[otonomi\nvarsayılan kapalı, sıkı sınırlar]
```

- **İki mod, tek karakter.** *Lock-in* odaklı çalışma (düşük temperature, her iddia kontrol edilir). *Companion* rahat sohbet. Persona ikisinde de aynı; web araması ikisinde de açık.
- **Paketler.** Bir alana özel her şey bir pakette: araçlar, prosedürler (skill'ler), sert kontroller ve eval soruları. İlk paket tersine mühendislik; yeni bir alan eklemek çekirdeğe dokunmayı gerektirmemeli.
- **Bellek.** Çalışma modunda sadece *kavram* hakkında tek satırlık bir not kalır ("lock-free CAS döngüsüne bakıldı"), örnekten kod ya da IOC asla kalmaz. Rahat sohbetler zamanla günlük özetlere dönüşür. "Unut" dendiğinde unutulandan türeyen her şey de silinir.
- **Otonomi.** Model kendi kendine uyanıp düşünebilir, araştırabilir ya da nadiren mesaj atabilir. Sessiz saatler, mesaj limiti ve "ben meşgulken çalışma" kuralı kodda.

Tek bir soru, kabaca:

```mermaid
flowchart LR
  Q[soru + yapıştırma] --> PRE[harness önce doğru aracı çalıştırır\nasm'yi emüle et, pseudocode'u derle, PE'ye triyaj]
  PRE --> L[model cevaplar, araç çağırabilir]
  L --> CHK{cevap araçla /\nkaynakla tutuyor mu?}
  CHK -- hayır --> FIX[model kanıtı görür,\nbir kez düzeltir]
  FIX --> CHK
  CHK -- evet --> LAB[iddialar etiketlenir:\ndoğrulandı, kaynaklı, çelişiyor, tahmin]
```

## Farkı ne

Bunun parçaları birçok projede var: ajan döngüleri, sandbox'lar, bellek, skill'ler, zamanlayıcılar ([referanslar](#referanslar)). Ama bunları bu şekilde birleştiren birini bulamadım:

- sadece bir işin "bitip bitmediği" değil, cevabın *içeriği* (bir register değeri, çözülmüş bir string, bir sabit) deterministik olarak kontrol ediliyor;
- modele özel yamalar, ablation'la ölçülen anahtarlar;
- fikri tutan ama örnekteki IOC'leri dışarıda bırakan bellek;
- sınırları kodda olan otonomi;
- hepsi lokal, tek bir laptopta.

## Durum

Proof of concept; tek bir makinede her gün çalışıyor.

| | |
|---|---|
| çalışıyor | lock-in / companion modları, RE paketi (emülasyon, pseudocode'u aynen derleme, PE / .NET triyajı, capa, FLOSS, Ghidra, radare2, lokal kaynaklar), iddia etiketleri, web araması (kendi SearXNG'm), bellek, skill'ler, context sıkıştırma |
| kurulu ama varsayılan kapalı | otonom döngü, öğrenme hattı (geri bildirim çiftleri, kendi ürettiği doğrulanmış veri, LoRA eğitimi + held-out kapısı + geri alma), KV snapshot'lı uzun sohbetler, ağlı ve host shell yetki seviyeleri, uzaktan web API |
| henüz yok | persona, ses, ikinci bir paket, hedef donanımda test |

### Donanım

| | |
|---|---|
| makine | Acer Nitro ANV15-41 laptop |
| CPU | AMD Ryzen 7 7735HS (8 çekirdek / 16 thread) |
| GPU | NVIDIA GeForce RTX 4060 Laptop, 8 GB |
| RAM | 32 GB |
| depolama | NVMe SSD (modelin n-gram tablosu gerektikçe diskten okunuyor) |
| işletim sistemi | Arch Linux |
| model | Qwen4-35B-A3B (MoE, 3B aktif), Unsloth UD-Q4_K_XL; expert'lerin çoğu RAM'de |

### Sonuçlar

Geliştirme seti: cevabı hesaplanmış 67 soru (assembly, decode, sabitler, tuzaklar, itiraz, PE dosyaları, diğer diller).

| model | harness profili | dev set |
|---|---|---|
| Qwen3.5-9B (ilk PoC modeli) | küçük model yamaları açık | 71/73 |
| Qwen4-35B-A3B | küçük model yamaları açık | 70/73 |
| Qwen4-35B-A3B | yamaların hepsi kapalı | 69/73 |
| Qwen4-35B-A3B | `qwen4`: 9 yamadan 3'ü açık (varsayılan) | held-out bekleniyor |

*(73 soruluk koşularda yayınlanmayan, lokal dosyalara bağlı 6 soru da vardı.)*

### Hız

*(Ölçülecek. Şimdiki rakamlar düşürülmüş VRAM saatiyle alındı, yeniden ölçülecek.)*

| context | prompt (token/sn) | üretim (token/sn) |
|---|---|---|
| 32K | | |
| 128K | | |
| 256K | | |

## Yol haritası

- hedef modeli aynı eval'le kiralık bir sunucuda seçmek, sonra 7/24 kullanım için Mac Studio'ya geçmek
- persona (ben yazacağım), sonra günlük kullanımda edge case'leri bulmak
- paketlerin gerçekten bağımsız olduğunu sınamak için ikinci bir paket (geliştirme işleri)
- her araç sonucuna kanıt kimliği; belleği git altında düz dosyalar olarak tutmak
- ileride: ses, ajana ayrı ve izole bir bilgisayar, oyun oynamak

## Repo

```
orchestrator/asistan/core/   döngü, sandbox, web, bellek, skill'ler, oturumlar
orchestrator/asistan/packs/  alan paketleri (re/)
config/                      küçük model anahtarları (profiller), özellikler, otonomi sınırları, persona
eval/                        soru setleri ve çalıştırıcı
tests/                       model gerektirmeyen testler
tools/                       sunucu başlatma, GPU bekçisi, kısayol istemcisi
docs/                        mimari (MIMARI), kararlar ve geliştirme günlüğü (KARARLAR, DEVIR), karşılaştırmalar
```

Geliştirme günlüğü ve kod yorumları şimdilik Türkçe.

## Lisans

*(karar verilecek)*

## Referanslar

**Başka harness'lardan alınan fikirler.** Sadece fikir alındı, kod kopyalanmadı.

- [OpenClaw](https://github.com/openclaw/openclaw): bellek kökeni ("unut" türetilmiş özetlere de ulaşsın)
- [OpenCode](https://github.com/anomalyco/opencode): yapılı compaction özeti, ölçülen / tahmini token, komutu düzeltmeyle reddetmek
- [OpenJarvis](https://github.com/open-jarvis/OpenJarvis): öğrenmede kategori başına gerileme kapısı
- [REA](https://github.com/morluto/rea): coverage satırları ("bulunamadı" ≠ "bakılmadı"), kanıt kayıtları, RE araç listesi
- [Odysseus](https://github.com/odysseus-dev/odysseus): tamamlandı iddiaları için kanıt defteri (planlanıyor)
- [Letta](https://github.com/letta-ai/letta-code): git altında bellek, reflection (planlanıyor / değerlendiriliyor)
- [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent): bir ajan döngüsünün ne kadar küçük olabileceği
- [smolagents](https://github.com/huggingface/smolagents): son cevap kontrolleri
- [Agent Zero](https://github.com/agent0ai/agent-zero): kendi makinesi olan ajan, bellek birleştirme
- [Agent Skills](https://agentskills.io): skill dosya biçimi

**Makaleler.**

- Huang vd., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024: kontroller neden öz-eleştiri değil dış sinyal kullanıyor
- Park vd., *Generative Agents*, 2023: alaka, yakınlık ve önemle bellek getirme
- Zelikman vd., *STaR: Bootstrapping Reasoning With Reasoning*, 2022: kendi doğrulanmış denemelerinden öğrenmek
- Lin vd., *Sleep-time Compute*, 2025: boş zamanı bellek işi için kullanmak

**Üzerine kurulduğu araçlar.**

[llama.cpp](https://github.com/ggml-org/llama.cpp) · [Qwen](https://github.com/QwenLM) / [Unsloth](https://github.com/unslothai/unsloth) GGUF'ları · [Unicorn](https://github.com/unicorn-engine/unicorn) · [Capstone](https://github.com/capstone-engine/capstone) · [Keystone](https://github.com/keystone-engine/keystone) · [speakeasy](https://github.com/mandiant/speakeasy) · [capa](https://github.com/mandiant/capa) · [FLOSS](https://github.com/mandiant/flare-floss) · [Ghidra](https://github.com/NationalSecurityAgency/ghidra) · [radare2](https://github.com/radareorg/radare2) · [pefile](https://github.com/erocarrera/pefile) · [dnfile](https://github.com/malwarefrank/dnfile) · [phnt](https://github.com/winsiderss/phnt) · [mingw-w64](https://www.mingw-w64.org) · [x86doc](https://github.com/HJLebbink/x86doc) (Intel SDM) · [MITRE ATT&CK](https://github.com/mitre-attack/attack-stix-data) · [SearXNG](https://github.com/searxng/searxng) · [bubblewrap](https://github.com/containers/bubblewrap)

Referans verileri (header'lar, kılavuzlar, kurallar) bu repoya dahil değil; her birinin kendi lisansı var.
