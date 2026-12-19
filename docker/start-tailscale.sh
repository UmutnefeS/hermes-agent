#!/bin/sh
set -u
STATE="${HERMES_HOME:-/opt/data}/.tailscale"
mkdir -p "$STATE"
SOCK="$STATE/tailscaled.sock"
/usr/local/bin/tailscaled --tun=userspace-networking --socks5-server=127.0.0.1:1055 --statedir="$STATE" --socket="$SOCK" >"$STATE/tailscaled.log" 2>&1 &
i=0
while [ "$i" -lt 20 ]; do [ -S "$SOCK" ] && break; i=$((i+1)); sleep 1; done
EXIT_ARGS=""
[ -n "${TS_EXIT_NODE:-}" ] && EXIT_ARGS="--exit-node=${TS_EXIT_NODE} --exit-node-allow-lan-access=false"
/usr/local/bin/tailscale --socket="$SOCK" up --authkey="$TS_AUTHKEY" --hostname="${TS_HOSTNAME:-hermes2-render}" --accept-dns=false $EXIT_ARGS || echo "tailscale up basarisiz"
/usr/local/bin/tailscale --socket="$SOCK" status 2>&1 | head -6
if [ -n "${TS_EXIT_NODE:-}" ]; then
  for i in 1 2 3 4 5 6; do
    EGR=$(curl -sS --max-time 15 --socks5 127.0.0.1:1055 https://api.ipify.org 2>&1)
    case "$EGR" in
      *cannot*|*error*|"") sleep 5 ;;
      *) echo "[tailscale] egress-ip: $EGR"; break ;;
    esac
    sleep 5
  done
fi
