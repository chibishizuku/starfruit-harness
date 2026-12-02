# PoC mimarisi (Faz 1, Nyx)

Notlardaki genel mimarinin şu an çalışan dilimi. Kararlar: `KARARLAR.md`.

```mermaid
flowchart TD
  U[CLI: asistan ask / tools/ask-clip.sh] --> A[REAgent: araç döngüsü]
  A --> D[detect.py: yapıştırılanın türü]
  D -->|asm| PRE[ön analiz: emulate_x86 T0'da]
  PRE --> A
  A <--> S[llama-server: Qwen3.5-9B Q4_K_M, prefix cache, KV q8]
  A --> T0[T0 sandbox: bwrap + cgroup\nrun_python, emulate_x86]
  A --> T1[T1 refpack: SQLite FTS5\nphnt, mingw-w64, capa, ATT&CK]
  A --> H{cevap ön analizle çelişiyor mu?}
  H -->|evet| R[harness_check mesajı + 1 düzeltme turu]
  R --> A
  H -->|hayır| C[claims.py: iddia çıkar]
  C -->|hesaplanabilir| T0
  C -->|referans| T1
  C --> L[etiketler: DOĞRULANDI / YANLIŞ / KAYNAKLI / TAHMİN]
  L --> TR[state/trajectories: scope=re, sanitized=false]
```

## Bir sorunun yolu

1. **Mesaj kurulur** (`agent.build_user_message`). Sabit kısımlar başta: system prompt + araç şemaları,
   her istekte aynı olduğu için prefix cache'ten gelir. Değişenler sonda: saat, `<paste>`, ön analiz, soru.
2. **Ön analiz** (`detect.py`). Yapıştırılan şey düz asm ise harness emülatörü kendisi çalıştırır.
   Modelin "doğru aracı seçmesine" güvenilmez; ilk eval'de asm'yi Python'a elle çevirip yanlış yaptı.
3. **Araç döngüsü.** Model `run_python`, `emulate_x86` ve `ref_search` çağırabilir. RE modunda T2 (ağ)
   ve T3 (host shell) hiç yok.
4. **Sert kural kodda** (`detect.conflicts`). Cevaptaki register değeri emülatörle çelişirse model
   `<harness_check>` ile bir kez geri beslenir. Öz-düzeltme dış sinyalle çalışıyor (Huang vd.).
5. **İddia doğrulama** (`claims.py`).
   - Cevap tek tek iddialara bölünür.
   - Hesaplanabilir iddialar için her birine **ayrı** kontrol kodu yazdırılır; tek çağrıda yazdırınca
     model aynı kodu kopyalıyordu.
   - Referans iddiaları refpack'te aranır, kaynak destekliyor mu diye ayrıca sorulur.
   - Kavramsal iddialar TAHMİN etiketi alır.
6. **Kayıt.** Trajectory'ler `state/trajectories/`'e gider (Seviye 2/3 hammaddesi). Henüz
   temizlenmedi (IOC vb.), eğitime girmeden önce temizlenmesi şart. `asistan fb <id> good|bad "not"`
   açık geri bildirim kaydeder.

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

Bunlar `systemd-run` ile geçici unit olarak başlatıldı; reboot'ta gider. Kalıcı yapmak istersen
`~/.config/systemd/user/` altına unit dosyası yazarım.
