# Açık kaynak harness'lar: karşılaştırma ve alınanlar (2026-12-05)

> 2026-12-21 update: see [PRIOR-ART.md](PRIOR-ART.md) for the final arXiv/public-repo scan and comparison.


> Comparison notes; written in Turkish. English entry points:
> [../README.md](../README.md) and [DSH-COMPARISON.md](DSH-COMPARISON.md).

Notlardaki karar: "kendi harness'ım, dotfiles mantığı; hazır olanlar klonlanıp kaynak koduna bakılır, mantıklı
fikirleri alınır". Klonlar `/data/llm/research/` altında (sığ, sadece okundu, hiçbiri çalıştırılmadı).

| proje | okunan kısım | kod hacmi (kabaca) |
|---|---|---|
| mini-swe-agent (SWE-agent) | ajan döngüsü, bwrap ortamı, config | ~5K satır Python |
| smolagents (HF) | döngü, `final_answer_checks`, yerel/uzak çalıştırıcılar | ~13K |
| OpenCode (sst) | compaction, izin sistemi | 5K dosya TS |
| Letta (`letta-code`; eski `letta` deposu arşiv) | MemFS, reflection, recall alt-ajanı | 1.4K dosya TS |
| Agent Zero | bellek eklentisi, birleştirme, araç politikası | 700 dosya |
| OpenClaw | heartbeat → automation, dreaming, bellek kökeni/unut | 26K dosya |
| OpenJarvis (Stanford) | öğrenme döngüsü, BenchmarkGate | 730 dosya |
| Odysseus (odysseus-dev) | `agent_evidence.py` (EvidenceLedger), router | `agent_loop.py` tek başına 38K satır |
| REA (morluto/rea, resmi) | limits-and-recovery, supported-targets (önceki okumaya ek) | RE araç sunucusu (MCP) |

## Bizim modeli tam karşılayan var mı? Hayır.

Bizim harness'ın ayırt edici parçaları ve en yakın olan:

| bizdeki | en yakını | fark |
|---|---|---|
| cevabın İÇERİĞİNİN deterministik kontrolü (emülatör, aynen derleme, `#define`), tutmazsa düzeltme turu | Odysseus EvidenceLedger, smolagents `final_answer_checks` | Odysseus "iş bitti / test geçti" iddialarını araç olaylarına karşı kontrol ediyor (dev işi); smolagents sadece kullanıcının yazacağı bir kanca. RE iddiası (register, decode, sabit) kontrol eden yok |
| telafi profilleri + ablation eval (küçük model yamaları anahtarlı) | OpenJarvis spec_search (config'i benchmark kapısıyla evrimleştirme) | onlarınki otomatik arama; "bu yama hangi hatadan doğdu, büyük modelde gerekli mi" ayrımı yok |
| paket = araç + skill + SERT kontrol + eval | herkesin skill'i var (agentskills.io) | skill = yumuşak; pakete bağlı sert kontrol ve eval seti kimsede yok |
| bellek kapsamları, re'de ham kayıt yok + IOC filtresi | Agent Zero proje izolasyonu, OpenClaw köken + trust | IOC/örnek sızıntısı kavramı yok (malware analizi hedeflenmemiş) |
| otonomi: sert sınırlar kodda (sessiz saat, mesaj limiti, GPU sıcaksa yok) | OpenClaw automation/heartbeat, OpenJarvis scheduled agents | OpenClaw'da model `HEARTBEAT_OK` diyerek "yapacak bir şey yok" der; limitler zamanlama düzeyinde, "yapışkan olmama" hedefi yok |
| T0-T3, bwrap + cgroup, ağsız | OpenCode izin kuralları, Agent Zero Docker | mini-swe'nin bwrap'i ağı ve /etc'yi açık bırakıyor; smolagents'ın yereli AST yorumlayıcısı, sandbox değil |
| RE araçları | REA (çok daha zengin: Ghidra value-flow, apktool, Frida, ASAR...) | sadece frontier ajanlar için MCP sunucusu; model, bellek, doğrulama döngüsü yok |
| öğrenme: STaR/DPO + held-out kapısı + rollback | OpenJarvis trace→learn→gate (LoRA kısmı stub) | yakın; kapı kategori başına (alındı) |
| küçük, okunabilir kod | mini-swe-agent | diğerleri büyük ürün (OpenClaw, Odysseus "bloat"un örneği) |

Sonuç: parçaların hepsinin bir yerde benzeri var, birleşimi (lokal model + RE içerik doğrulaması + telafi ablation'ı
+ IOC'li bellek + sınırlı otonomi) yok. Tek tek parçalar için tekerleği yeniden icat etmemek mümkün: aşağıda.

## Alınanlar (commit 058ae97)

- **Bellek kökeni (OpenClaw "entry origins")**: günlük özet, türediği ham kayıtların trajectory kimliklerini taşır;
  birleşen notlar kökenleri birleştirir. `mem forget` özeti silerken kaynak trajectory'leri de siler. Önce
  özetlenmiş bir konuşmayı unutmak ham trajectory'leri bırakıyordu (notlardaki "türetilmişler de silinir" açığı).
- **Yapılı compaction özeti (OpenCode)**: sabit başlıklar (Objective, Requirements, Decisions, Verified,
  Unverified, Work state, Next steps, Exact values). Bizim ekimiz Verified/Unverified ayrımı.
- **Ölçülen token (OpenCode measured/estimated)**: sıkıştırma eşiği sunucunun son cevapta saydığı token + sonra
  eklenenlerin kaba tahmini (önce hepsi karakter/3).
- **Kategori başına gerileme kapısı (OpenJarvis BenchmarkGate)**: `max_category_regression`; toplam aynıyken asm
  düşüp trap yükselirse adapter reddedilir.
- **T3 reddinde düzeltme (OpenCode CorrectedError)**: onay sorusuna `e` dışında bir metin yazılırsa ret + o metin
  modele kullanıcı talimatı olarak gider. Sadece `True` onay (truthy metin onay sayılmaz; testli). Zaman aşımı
  artık döngüyü düşürmüyor.
- **agentskills.io düzeni**: `skills/AD/SKILL.md` de okunur. Başka projelerin skill'leri (Hermes, OpenClaw
  ClawHub) onaylı dizine konunca kullanılabilir; dışarıdan gelen skill talimattır, okumadan onaylanmaz
  (OpenClaw'ın kendi uyarısı da bu).

## Önerilen, yapılmadı (karar senin)

1. **Kanıt kimlikleri (REA Evidence + Odysseus EvidenceLedger)**: her araç sonucu `ev_<hash>` alır; iddia
   doğrulayıcı kanıtı metinde aramak yerine kimliğe bağlar. `ground_in_tools` bunun kaba hâli. Orta boy iş;
   RE paketi + çekirdek `ToolContext.log`.
2. **Bellek git'te (Letta MemFS)**: notlar dosya + git: her değişiklik diff'lenir, geri alınır, sen okursun.
   SQLite FTS getirme için kalır. "Belleği listele ve düzenle" kullanıcı kontrolünü güçlendirir.
3. **REA'yı araç kaynağı olarak kullanmak**: REA MCP sunucusu; bizim harness MCP konuşmuyor. Küçük bir MCP
   istemcisi + REA'nın seçilmiş araçları (sandbox içinde) RE paketine Ghidra value-flow, Android, Frida gibi
   yetenekleri yeniden yazmadan ekler. Güvenlik: REA trend olunca sahte kopyaları çıktı, sadece resmi depo.
4. **Her adımda trajectory kaydı (mini-swe-agent)**: şu an `ask` kaydı soru bitince yazılıyor; çökmede iz kalmıyor.
5. **"Yapacak bir şey yok" token'ı (OpenClaw HEARTBEAT_OK)**: bizde `sleep` eylemi aynı işi görüyor; gerek yok.

## Alınmayanlar ve neden

- Letta: model kendi persona'sını / system prompt'unu yeniden yazıyor. Notlar: "karakteri ben seçiyorum";
  örnekten gelen injection kalıcı talimat olabilir.
- Agent Zero: her görevden sonra "çözüm" belleğe onaysız yazılıyor (bizde skill taslağı + onay).
- smolagents CodeAct (model Python yazarak araç çağırır): bizde araç şeması + sandbox; deterministik kontrolleri
  araç çıktısına bağlamak daha kolay.
- OpenClaw / Odysseus mimarisi: ürün ölçeği, dotfiles mantığına ters.
