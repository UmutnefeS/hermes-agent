#!/bin/sh
# Render (Hermes2): hafif hub alicisi — "devret: render" islerini hub'dan alir.
# Kapatmak icin: Render env GC_RECV=0 + restart (tek satir: PUT /env-vars/GC_RECV {"value":"0"}).
set -u
PY=/opt/hermes/.venv/bin/python
HOME_DIR="${HERMES_HOME:-/opt/data}"
[ "${GC_RECV:-1}" = "0" ] && { echo "[hub-recv] GC_RECV=0, baslatilmiyor"; exit 0; }
[ -x "$PY" ] || { echo "[hub-recv] venv yok, atlandi"; exit 0; }
[ -n "${GC_KEY:-}" ] || { echo "[hub-recv] GC_KEY yok, atlandi"; exit 0; }
if pgrep -f hub_receiver.py >/dev/null 2>&1; then echo "[hub-recv] zaten calisiyor"; exit 0; fi
export GC_MACHINE=render
export GC_URL="${GC_URL:-https://gchat.go.altare.global}"
export GC_KEYFILE="$HOME_DIR/.gc_key"
export GC_STATE="$HOME_DIR/state-hub.json"
export GC_POLL=20
export GC_ALLOW="altare2,telefon,railway,instabox-umutnefes,instabox-eross75,basic,kuraltesti"
export GC_API_URL="http://127.0.0.1:10000"
export GC_MEM_LIMIT_MB=400
# Cikti Render log akisina gitsin (teshis icin); dosyaya da yazilir.
nohup "$PY" -u /opt/hermes/docker/hub_receiver.py 2>&1 | tee -a "$HOME_DIR/hub-recv.log" &
echo "[hub-recv] baslatildi pid=$!"
