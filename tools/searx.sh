#!/bin/sh
# Yerel SearXNG (genel modun web araması). Sadece 127.0.0.1:8888. Ayarlar (gizli anahtar) repo dışında.
cd /data/llm/searxng || exit 1
export SEARXNG_SETTINGS_PATH=/data/llm/state/searxng/settings.yml
export PYTHONPATH=/data/llm/searxng
exec /data/llm/searxng/.venv/bin/python -m searx.webapp
