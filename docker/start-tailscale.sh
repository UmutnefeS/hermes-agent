#!/bin/sh
set -u
STATE="${HERMES_HOME:-/opt/data}/.tailscale"
mkdir -p "$STATE"
SOCK="$STATE/tailscaled.sock"
/usr/local/bin/tailscaled --tun=userspace-networking --socks5-server=127.0.0.1:1055 --statedir="$STATE" --socket="$SOCK" >"$STATE/tailscaled.log" 2>&1 &
i=0
while [ "$i" -lt 20 ]; do [ -S "$SOCK" ] && break; i=$((i+1)); sleep 1; done
/usr/local/bin/tailscale --socket="$SOCK" up --authkey="$TS_AUTHKEY" --hostname="${TS_HOSTNAME:-hermes2-render}" --accept-dns=false || echo "tailscale up basarisiz"
/usr/local/bin/tailscale --socket="$SOCK" status 2>&1 | head -6
