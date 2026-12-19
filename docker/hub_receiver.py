#!/usr/bin/env python3
"""Hermes2 (Render): hafif hub alicisi — bot-to-bot Telegram mesaji ulasmadiginda
zincir devirlerini ortak hub uzerinden alir.

Tasarim (512 MB plan):
  * Sadece stdlib (urllib) — ek paket yok, model yok.
  * Hub'i 20 sn'de bir yoklar; "devret: render, <is>" gorurse gateway API'sine
    tek istek atar (model turu orada olur) ve sonucu hub'a yazar.
  * BELLEK KORUMASI: is almadan once gateway surecinin RSS'ini /proc'tan okur;
    400 MB uzerindeyse isi almaz, hub'a "bellek dolu, atlandi" yazar.
  * Durum dosyasi $HERMES_HOME/state-hub.json; yoksa en son mesajdan baslar
    (gecmis devirler tekrar calismaz). /claim benzeri koruma yok; bu yuzden
    isi almadan once hub'a "aldim <id>" yazip 1 sn bekler ve ayni id icin
    baska makinenin "aldim" yazip yazmadigina bakar.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

URL = os.environ.get("GC_URL", "https://gchat.go.altare.global").rstrip("/")
MACHINE = os.environ.get("GC_MACHINE", "render")
ALLOW = {m.strip() for m in os.environ.get("GC_ALLOW", "altare2,telefon,railway,instabox-umutnefes,instabox-eross75,basic").split(",") if m.strip()}
POLL = int(os.environ.get("GC_POLL", "20"))
HOME = os.environ.get("HERMES_HOME", "/opt/data")
STATE = os.environ.get("GC_STATE") or (HOME + "/state-hub.json")
KEYFILE = os.environ.get("GC_KEYFILE") or (HOME + "/.gc_key")
API_URL = os.environ.get("GC_API_URL", "http://127.0.0.1:10000").rstrip("/")
MEM_LIMIT_MB = int(os.environ.get("GC_MEM_LIMIT_MB", "400"))
UA = "gc/1.0 (hermes2)"
DEV = re.compile(r"^\s*devret:\s*([A-Za-z0-9_.-]+)\s*,?\s*(.+)$", re.S)


def key() -> str:
    if os.environ.get("GC_KEY"):
        return os.environ["GC_KEY"].strip()
    try:
        with open(KEYFILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def api_key() -> str:
    if os.environ.get("API_SERVER_KEY"):
        return os.environ["API_SERVER_KEY"].strip()
    try:
        for line in open(os.environ.get("GC_API_KEYFILE", "/opt/data/.env"), encoding="utf-8"):
            if line.startswith("API_SERVER_KEY="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def call(path: str, body: dict | None = None, timeout: int = 25):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        URL + path, data,
        {"Authorization": "Bearer " + key(), "Content-Type": "application/json", "User-Agent": UA},
        method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return 0, {}


def say(text: str) -> None:
    call("/g", {"sender": MACHINE, "machine": MACHINE, "text": text[:900]})


def gateway_rss_mb() -> int:
    """Gateway surecinin RSS'i (MB). Bulunamazsa 0 (korumayi atla)."""
    best = 0
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as fh:
                    cmd = fh.read().decode("utf-8", "replace")
                if "hermes_cli.main" not in cmd:
                    continue
                with open("/proc/%s/status" % pid, encoding="utf-8") as fh:
                    for line in fh:
                        if line.startswith("VmRSS:"):
                            best = max(best, int(line.split()[1]) // 1024)
                            break
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        return 0
    return best


def container_mb() -> int:
    """Konteynerin cgroup bellek kullanimi (MB) — asil 512 MB siniri bu."""
    for path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            with open(path, encoding="utf-8") as fh:
                return int(fh.read().strip()) // (1024 * 1024)
        except (OSError, ValueError):
            continue
    return 0


def gateway_pids() -> int:
    n = 0
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as fh:
                    if b"hermes_cli.main" in fh.read():
                        n += 1
            except OSError:
                continue
    except OSError:
        return 0
    return n


def self_rss_mb() -> int:
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def log_mem(tag: str) -> None:
    print("[hub-recv] %s rss=%dMB konteyner=%dMB gateway=%dMB (eslesen surec=%d)"
          % (tag, self_rss_mb(), container_mb(), gateway_rss_mb(), gateway_pids()), flush=True)


def load_state() -> dict:
    """Ilk acilis: son 30 mesajin EN KUCUGU - 1'den basla (ne gecmisi atla ne kacir)."""
    try:
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        pass
    st = {"last_id": 0}
    try:
        code, data = call("/g?limit=30")
        if code == 200:
            ids = [m.get("id", 0) for m in data.get("messages", [])]
            st["last_id"] = max(min(ids) - 1, 0) if ids else 0
    except Exception:
        pass
    save_state(st)
    return st


def save_state(st: dict) -> None:
    try:
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        os.replace(tmp, STATE)
    except OSError:
        pass


def wait_for_api(limit_s: int = 180) -> bool:
    """Gateway API'si hazir olana kadar bekle (acilista cont-init, gateway'den once calisir)."""
    deadline = time.time() + limit_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(API_URL + "/health", timeout=5) as resp:
                if resp.status < 500:
                    print("[hub-recv] gateway API hazir", flush=True)
                    return True
        except Exception:
            pass
        time.sleep(5)
    print("[hub-recv] gateway API hazir olmadi (%ss)" % limit_s, flush=True)
    return False


def already_claimed(msg_id) -> bool:
    """Ayni id icin baska bir makine (veya onceki tur) 'aldim/bitti <id>' yazmis mi?"""
    try:
        code, data = call("/g?limit=60")
        if code != 200:
            return False
        for m in data.get("messages", []):
            t = (m.get("text") or "").strip()
            if t in ("aldim %s" % msg_id, "bitti %s" % msg_id) or t.startswith("aldim %s " % msg_id):
                return True
    except Exception:
        pass
    return False


def run_job(job: str) -> str:
    prompt = ("Bu is ortak gruptan devredildi. Baska makineye devretme; isi yap ve en fazla "
              "2 cumlelik kisa sonuc ver. Is: " + job)
    body = {"model": "hermes-agent", "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        API_URL + "/v1/chat/completions",
        json.dumps(body, ensure_ascii=False).encode("utf-8"),
        {"Authorization": "Bearer " + api_key(), "Content-Type": "application/json", "User-Agent": UA},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=420) as resp:
            data = json.load(resp)
        out = data["choices"][0]["message"]["content"]
    except Exception as e:
        out = "hata: %s" % type(e).__name__
    return " ".join((out or "").split())[:400] or "sonuc bos"


def handle(msg: dict) -> None:
    if (msg.get("machine") or "") == MACHINE:
        return  # kendi urettigimiz mesaj: dongu korumasi
    if (msg.get("machine") or "") not in ALLOW:
        return
    m = DEV.match(msg.get("text") or "")
    if not m or m.group(1).lower() != MACHINE:
        return
    used = container_mb() or gateway_rss_mb()
    if used and used > MEM_LIMIT_MB:
        say("atlandi %s: bellek %d MB > %d MB" % (msg.get("id"), used, MEM_LIMIT_MB))
        return
    if already_claimed(msg.get("id")):
        print("[hub-recv] %s zaten sahiplenilmis, atlandi" % msg.get("id"), flush=True)
        return
    log_mem("is-alindi")
    say("aldim %s" % msg.get("id"))
    result = run_job(m.group(2).strip())
    say(result)
    say("bitti %s" % msg.get("id"))
    tg_say(result)


def tg_say(text: str) -> bool:
    """Ciktiyi Telegram grubuna da gonder."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or ""
    chat = os.environ.get("GC_TG_CHAT") or ""
    if not token or not chat:
        return False
    try:
        body = json.dumps({"chat_id": chat, "text": (text or "")[:4000]}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request("https://api.telegram.org/bot" + token + "/sendMessage", body,
                                     {"Content-Type": "application/json", "User-Agent": UA}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            return bool(json.load(resp).get("ok"))
    except Exception:
        return False


def main() -> None:
    if not key():
        print("[hub-recv] GC_KEY yok, cikiyor", flush=True)
        return
    wait_for_api()
    st = load_state()
    print("[hub-recv] basladi last_id=%s poll=%ss mem_limit=%sMB" % (st["last_id"], POLL, MEM_LIMIT_MB), flush=True)
    log_mem("baslangic")
    try:
        say("[render-alici] hazir last_id=%s rss=%dMB konteyner=%dMB"
            % (st["last_id"], self_rss_mb(), container_mb()))
    except Exception:
        pass
    last_mem_log = time.time()
    while True:
        try:
            code, data = call("/g?after=%s&limit=20" % st["last_id"])
            if code == 200:
                msgs = data.get("messages", [])
                if msgs:
                    ids = [m.get("id") for m in msgs]
                    print("[hub-recv] poll after=%s -> %s" % (st["last_id"], ids), flush=True)
                for msg in msgs:
                    try:
                        handle(msg)
                    except Exception as exc:
                        say("[render-alici] hata %s: %s" % (type(exc).__name__, str(exc)[:120]))
                    st["last_id"] = max(st["last_id"], msg.get("id", 0))
                    save_state(st)
        except Exception as exc:
            print("[hub-recv] dongu hatasi %s: %s" % (type(exc).__name__, str(exc)[:120]), flush=True)
        if time.time() - last_mem_log > 300:
            log_mem("periyodik")
            last_mem_log = time.time()
        time.sleep(POLL)


if __name__ == "__main__":
    main()
