#!/usr/bin/env bash
# Haftalık yedek: internetten geri gelmeyecek olanlar (Yuzuru, 2026-12-06).
#
# Yedeklenen: karakterin gelişimi ve bizden öğrendikleri = $STARFRUIT_STATE (bellek, kimlik belleği, trajectory'ler,
# geri bildirim, otonomi günlüğü, kendi home'u, skill'ler, STaR verisi, adapter'ler, oturumlar) + eval raporları
# (kimlik kayması geçmişi) + repo'nun git dışı dosyaları (persona, yerel eval soruları) + STARFRUIT_BACKUP_EXTRA.
# Yedeklenmeyen: kod (GitHub), modeller ve araçlar (yeniden indirilir), state/cache ve state/slots (yeniden üretilir;
# ayrı subvolume oldukları için snapshot'lara da girmez), web-token (gizli; yeniden üretilir), .snapshots (snapper'ın
# diskteki snapshot'ları; yedeğin içine girerse aynı veri 4-5 kez yedeklenir).
#
#   tools/backup.sh            # bir yedek al, eskileri buda
# Hedef: STARFRUIT_BACKUP_DIR (varsayılan ~/backups/starfruit: ayrı diskte olsun). Tutulan: STARFRUIT_BACKUP_KEEP (8).
# Ek yollar (makineye özel, ör. notlar): env.local.sh içinde STARFRUIT_BACKUP_EXTRA="yol1 yol2".
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
[ -f "$REPO/env.local.sh" ] && . "$REPO/env.local.sh"
STATE=${STARFRUIT_STATE:-/data/llm/state}
RUNS=${STARFRUIT_RUNS:-/data/llm/runs}
DEST=${STARFRUIT_BACKUP_DIR:-$HOME/backups/starfruit}
KEEP=${STARFRUIT_BACKUP_KEEP:-8}

mkdir -p "$DEST"
chmod 700 "$DEST"
tmp=$(mktemp -d "$DEST/.tmp-XXXXXX")
trap 'rm -rf "$tmp"' EXIT

# SQLite açıkken düz kopya tutarsız olabilir: .backup ile tutarlı kopya, arşive bu girer.
if [ -f "$STATE/memory.sqlite" ]; then
    sqlite3 "$STATE/memory.sqlite" ".backup '$tmp/memory.sqlite'"
fi

# Repo'nun git dışı dosyaları: .gitignore'daki kişisel olanlar (var olanlar)
local_files=()
for f in config/persona.md config/features.local.toml eval/local.jsonl env.local.sh; do
    [ -e "$REPO/$f" ] && local_files+=("$REPO/$f")
done
extra=()
for p in ${STARFRUIT_BACKUP_EXTRA:-}; do
    [ -e "$p" ] && extra+=("$p")
done

out="$DEST/starfruit-$(date +%Y-%m-%d-%H%M).tar.zst"
tar --zstd -cf "$tmp/out.tar.zst" \
    --exclude="$STATE/cache" --exclude="$STATE/slots" --exclude="$STATE/web-token" --exclude="$STATE/.snapshots" \
    --exclude="$STATE/memory.sqlite" --exclude="$STATE/memory.sqlite-*" \
    --transform "s|^${tmp#/}/memory.sqlite|${STATE#/}/memory.sqlite|" \
    "$STATE" "$tmp/memory.sqlite" \
    $( [ -d "$RUNS" ] && echo "$RUNS" ) \
    "${local_files[@]}" "${extra[@]}" || [ $? -eq 1 ]  # 1 = okunurken değişen dosya: uyarı, yedek yine geçerli
zstd -tq "$tmp/out.tar.zst"
mv "$tmp/out.tar.zst" "$out"
chmod 600 "$out"

# Buda: en yeni KEEP tanesi kalır
ls -1t "$DEST"/starfruit-*.tar.zst | tail -n +$((KEEP + 1)) | xargs -r rm --
echo "yedek: $out ($(du -h "$out" | cut -f1)); tutulan: $(ls -1 "$DEST"/starfruit-*.tar.zst | wc -l)"
