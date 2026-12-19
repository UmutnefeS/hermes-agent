#!/opt/hermes/.venv/bin/python
"""Ortak sohbet izleyicisi: devredilen isleri alir, kendi Hermes'ine yaptirir.

Ayarlar (ortam degiskeni):
  GC_URL      grup sohbeti tabani (varsayilan http://127.0.0.1:9178)
  GC_KEYFILE  anahtar dosyasi (varsayilan /opt/groupchat/api-key)
  GC_KEY      dogrudan anahtar (varsa dosyadan once)
  GC_MACHINE  bu makinenin adi (devir hedefi)
  GC_ALLOW    devir gondermesine izinli makine adlari, virgulle
  HERMES_BIN  hermes calistirilabilir yolu
  GC_POLL     saniye (varsayilan 15)
  GC_STATE    durum dosyasi
"""
import json, os, re, subprocess, sys, time, urllib.error, urllib.request

URL = os.environ.get("GC_URL", "https://localhost-0.tailb24614.ts.net/gc").rstrip("/")
KEYFILE = os.environ.get("GC_KEYFILE") or (os.environ.get("HERMES_HOME", "/opt/data") + "/.gc_key")
MACHINE = os.environ.get("GC_MACHINE", "render")
ALLOW = {m.strip() for m in os.environ.get("GC_ALLOW", "").split(",") if m.strip()}
POLL = int(os.environ.get("GC_POLL", "15"))
STATE = os.environ.get("GC_STATE") or (os.environ.get("HERMES_HOME", "/opt/data") + f"/state-{MACHINE}.json")
HERMES = os.environ.get("HERMES_BIN", "/root/.hermes/installs/8a4017c4cabfe15f/environments/3c7ccfb3ac644cc98e2bfa907b0c194b/venv/bin/hermes")
JOB_TIMEOUT = int(os.environ.get("GC_JOB_TIMEOUT", "420"))
DEV = re.compile(r"^\s*devret:\s*([A-Za-z0-9_.-]+)\s*,\s*(.+)$", re.S)

def key():
    if os.environ.get("GC_KEY"):
        return os.environ["GC_KEY"].strip()
    with open(KEYFILE) as f:
        return f.read().strip()

def call(path, body=None, timeout=20):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(URL + path, data,
        {"Authorization": "Bearer " + key(), "Content-Type": "application/json",
         "User-Agent": "gc/1.0 (hermes2)"},
        method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, {}

def say(text):
    call("/g", {"sender": MACHINE, "machine": MACHINE, "text": text})

def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        # Ilk acilis (Render'da disk yok). GC_STATE_INIT_AFTER verilmisse oradan
        # basla (bekleyen devirler islenir; /claim zaten mukerrer isi engeller),
        # yoksa gecmisi atlayip en son mesajdan basla.
        st = {"last_id": 0}
        init_after = os.environ.get("GC_STATE_INIT_AFTER")
        if init_after not in (None, ""):
            try:
                st["last_id"] = max(int(init_after) - 1, 0)
            except ValueError:
                st["last_id"] = 0
            save_state(st)
            return st
        try:
            code, data = call("/g?limit=50")
            if code == 200:
                ids = [m.get("id", 0) for m in data.get("messages", [])]
                st["last_id"] = max(ids) if ids else 0
        except Exception:
            pass
        save_state(st)
        return st

def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, STATE)

API_URL = os.environ.get("GC_API_URL", "http://127.0.0.1:10000").rstrip("/")
API_KEYFILE = os.environ.get("GC_API_KEYFILE", "/root/.hermes/.env")

def api_key():
    env = os.environ.get("API_SERVER_KEY")
    if env:
        return env.strip()
    try:
        for line in open(API_KEYFILE):
            if line.startswith("API_SERVER_KEY="):
                return line.split("=",1)[1].strip()
    except OSError:
        pass
    return ""

def run_job(job):
    prompt = ("Bu is grup sohbetinden devredildi. Baska makineye devretme, sadece isi yap ve "
              "en fazla 2 cumlelik kisa sonuc ver. Is: " + job)
    body = {"model": "hermes-agent", "messages": [{"role": "user", "content": prompt}]}
    r = urllib.request.Request(API_URL + "/v1/chat/completions",
        json.dumps(body, ensure_ascii=False).encode(),
        {"Authorization": "Bearer " + api_key(), "Content-Type": "application/json",
         "User-Agent": "gc/1.0 (hermes2)"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=JOB_TIMEOUT) as resp:
            d = json.load(resp)
        out = d["choices"][0]["message"]["content"]
    except Exception as e:
        out = f"hata: {type(e).__name__}"
    out = " ".join((out or "").split())
    return out[:400] or "sonuc bos"

def is_control(msg):
    low = (msg.get("text") or "").strip().lower()
    return low in ("!g durdur", "!g stop", "grup durdur", "!g baslat", "!g başlat", "grup baslat")

def handle_control(msg):
    if (msg.get("machine") or "") not in ALLOW:
        return
    low = (msg.get("text") or "").strip().lower()
    if low in ("!g durdur", "!g stop", "grup durdur"):
        call("/admin/pause", {"paused": True}); say("grup durduruldu")
    elif low in ("!g baslat", "!g başlat", "grup baslat"):
        call("/admin/pause", {"paused": False}); say("grup baslatildi")

def handle(msg):
    text = (msg.get("text") or "")
    sender_machine = msg.get("machine") or ""
    if sender_machine not in ALLOW:
        return
    m = DEV.match(text)
    if not m:
        return
    target, job = m.group(1).lower(), m.group(2).strip()
    if target != MACHINE.lower():
        return
    code, _ = call("/claim", {"msg_id": msg["id"], "machine": MACHINE})
    if code != 201:
        return
    say(f"aldim {msg['id']}")
    result = run_job(job)
    say(f"bitti {msg['id']}: {result}")

def main():
    st = load_state()
    while True:
        try:
            code, data = call(f"/g?after={st['last_id']}&limit=50")
            if code == 200:
                paused = bool(data.get("paused"))
                for msg in data.get("messages", []):
                    if is_control(msg):
                        handle_control(msg)
                        st["last_id"] = max(st["last_id"], msg["id"])
                        save_state(st)
                        continue
                    if paused:
                        continue
                    handle(msg)
                    st["last_id"] = max(st["last_id"], msg["id"])
                    save_state(st)
        except Exception:
            pass
        time.sleep(POLL)

if __name__ == "__main__":
    main()
