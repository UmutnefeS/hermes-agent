#!/bin/sh
# Ortak skill deposunu (hermes-skills) acilista cekip install-remote.sh calistirir,
# sonra imajin asil komutunu exec eder. Render'da kalici disk yok; her acilista tazelenir.
# Kullanim: sh /opt/hermes/docker/start-with-skills.sh <asil komut...>
# Env: HERMES_SKILLS_KEY (base64 private key), SKILLS_HOST (hermes2|basic)
set -u
LOG=/tmp/skills-boot.log
log() { printf "%s\n" "$*" | tee -a "$LOG"; }
log "[skills] basladi $(date -u +%H:%M:%S) host=${SKILLS_HOST:-hermes2}"
HOST_NAME="${SKILLS_HOST:-hermes2}"
KEY_B64="${HERMES_SKILLS_KEY:-}"
if [ -n "$KEY_B64" ]; then
  mkdir -p /tmp/hk
  if printf '%s' "$KEY_B64" | base64 -d > /tmp/hk/k 2>/dev/null; then
    chmod 600 /tmp/hk/k
    chown -R hermes:hermes /tmp/hk 2>/dev/null || true
    GIT_SSH_COMMAND="ssh -i /tmp/hk/k -o StrictHostKeyChecking=accept-new"
    export GIT_SSH_COMMAND
  else
    echo "[skills] anahtar cozulemedi, relay atlandi"
  fi
else
  log "[skills] HERMES_SKILLS_KEY bos"
fi
rm -rf /tmp/hs
if git clone -q --depth 1 git@github.com:UmutnefeS/hermes-skills.git /tmp/hs 2>/tmp/hs-clone.err; then
  log "[skills] depo alindi"
else
  log "[skills] depo alinamadi: $(tail -2 /tmp/hs-clone.err 2>/dev/null | tr '\n' ' ')"
fi
# skills dizini acilista henuz olmayabilir (gateway sonradan kuruyor): once olustur.
if [ "$(id -u)" = "0" ]; then
  mkdir -p /opt/data/skills && chown hermes:hermes /opt/data/skills 2>/dev/null || true
  RUNAS=""
  for cand in /command/s6-setuidgid /usr/bin/s6-setuidgid /bin/s6-setuidgid; do
    if [ -x "$cand" ]; then RUNAS="$cand hermes"; break; fi
  done
  [ -n "$RUNAS" ] || log "[skills] s6-setuidgid yok, root olarak calisiyor"
else
  mkdir -p /opt/data/skills 2>/dev/null || true
  RUNAS=""
fi
if [ -f /tmp/hs/tools/install-remote.sh ]; then
  HOST="$HOST_NAME" REPO_URL=git@github.com:UmutnefeS/hermes-skills.git $RUNAS sh /tmp/hs/tools/install-remote.sh 2>&1 | tee -a "$LOG"
  log "[skills] install-remote bitti"
  chown -R hermes:hermes /opt/data/skills /opt/data/hermes-skills 2>/dev/null || true
else
  log "[skills] install-remote.sh yok, kurulum atlandi"
fi
exec "$@"
