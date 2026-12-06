#!/usr/bin/env bash
# Kısayol istemcisi (Faz 1): clipboard'daki kodu yapıştırılan içerik olarak alır, soruyu wofi ile sorar,
# cevabı kitty penceresinde gösterir. Hyprland bind önerisi (hyprland.conf'a elle eklenir):
#   bind = SUPER SHIFT, A, exec, /data/llm/repo/tools/ask-clip.sh
set -euo pipefail
q=$(wofi --dmenu --prompt "starfruit (clipboard ile) — !q hızlı" --lines 1 </dev/null || true)
[ -z "$q" ] && exit 0
exec kitty --class starfruit --title "starfruit: $q" sh -c \
  '/data/llm/repo/.venv/bin/starfruit ask --clip "$1"; echo; read -r -p "[enter: kapat] " _' _ "$q"
