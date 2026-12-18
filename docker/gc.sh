#!/bin/sh
# gc — ortak grup sohbeti komut satiri sarmalayici (govde: /opt/hermes/docker/gc.py).
# Anahtar Render env'inde (GC_KEY); burada sadece venv python'u ile calistirilir.
exec /opt/hermes/.venv/bin/python /opt/hermes/docker/gc.py "$@"
