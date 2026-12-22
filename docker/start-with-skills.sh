#!/bin/sh
# Ortak skill deposunu (hermes-skills) acilista cekip install-remote.sh calistirir,
# sonra imajin asil komutunu exec eder. Render'da kalici disk yok; her acilista tazelenir.
# Kullanim: sh /opt/hermes/docker/start-with-skills.sh <asil komut...>
# Env: HERMES_SKILLS_KEY (base64 private key), SKILLS_HOST (hermes2|basic)
set -u
HOST_NAME="${SKILLS_HOST:-hermes2}"
KEY_B64="${HERMES_SKILLS_KEY:-}"
if [ -n "$KEY_B64" ]; then
  mkdir -p /tmp/hk
  if printf '%s' "$KEY_B64" | base64 -d > /tmp/hk/k 2>/dev/null; then
    chmod 600 /tmp/hk/k
    GIT_SSH_COMMAND="ssh -i /tmp/hk/k -o StrictHostKeyChecking=accept-new"
    export GIT_SSH_COMMAND
  else
    echo "[skills] anahtar cozulemedi, relay atlandi"
  fi
else
  echo "[skills] HERMES_SKILLS_KEY bos"
fi
rm -rf /tmp/hs
if git clone -q --depth 1 git@github.com:UmutnefeS/hermes-skills.git /tmp/hs 2>/tmp/hs-clone.err; then
  echo "[skills] depo alindi"
else
  echo "[skills] depo alinamadi: $(tail -2 /tmp/hs-clone.err 2>/dev/null | tr '\n' ' ')"
fi
if [ -f /tmp/hs/tools/install-remote.sh ]; then
  HOST="$HOST_NAME" REPO_URL=git@github.com:UmutnefeS/hermes-skills.git sh /tmp/hs/tools/install-remote.sh || echo "[skills] install-remote rc=$?"
else
  echo "[skills] install-remote.sh yok, kurulum atlandi"
fi
exec "$@"
