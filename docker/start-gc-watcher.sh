#!/bin/sh
# Render (Hermes2): ortak sohbet izleyicisi — "devret: render, <is>" mesajlarini alir,
# isi gateway API'si uzerinden ajana yaptirir, sonucu gruba yazar.
#
# Kalici disk yok: durum dosyasi $HERMES_HOME/state-render.json altinda tutulur ve
# konteyner yeniden baslayinca silinir; izleyici ilk acilista gecmisi ISLEMEZ, en son
# mesaj id'sinden baslar (eski devirler tekrar calismasin).
#
# Kendi makine adi (render) GC_ALLOW'a eklenmez: kendi kendine devir alinmaz.
set -u
PY=/opt/hermes/.venv/bin/python
HOME_DIR="${HERMES_HOME:-/opt/data}"
[ -x "$PY" ] || { echo "[gc-watcher] venv yok, atlandi"; exit 0; }
[ -n "${GC_KEY:-}" ] || { echo "[gc-watcher] GC_KEY yok, atlandi"; exit 0; }
if pgrep -f groupchat_watcher.py >/dev/null 2>&1; then echo "[gc-watcher] zaten calisiyor"; exit 0; fi

export GC_MACHINE=render
export GC_URL="${GC_URL:-https://gchat.go.altare.global}"
export GC_KEYFILE="$HOME_DIR/.gc_key"
export GC_STATE="$HOME_DIR/state-render.json"
export GC_POLL=15
export GC_ALLOW="altare2,telefon,railway,instabox-umutnefes,instabox-eross75,basic"
export GC_API_URL="http://127.0.0.1:10000"
# Bekleyen devirler kacmasin: acilista 48. mesajdan sonrasini isle (claim mukerreri engeller).
export GC_STATE_INIT_AFTER="${GC_STATE_INIT_AFTER:-48}"

nohup "$PY" /opt/hermes/docker/groupchat_watcher.py >>"$HOME_DIR/watcher.log" 2>&1 &
echo "[gc-watcher] baslatildi pid=$!"
