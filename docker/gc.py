#!/usr/bin/env python3
"""gc — ortak grup sohbeti komut satırı aracı (makineler arası tek akış).

Kullanım:
  gc send "mesaj"      gruba yaz (POST /g)
  gc read [N]          son N mesajı oku (varsayılan 10, en çok 50)
  gc health            servis durumu

Ayarlar ortamdan: GC_KEY (zorunlu, Bearer anahtar), GC_URL (varsayılan
https://localhost-0.tailb24614.ts.net/gc), GC_MACHINE / GC_SENDER (kimlik,
varsayılan render / hermes2). Anahtar hiçbir çıktıya yazılmaz.

Türkçe karakterler için tüm gövde UTF-8 olarak gönderilir; metin kabuktan
argüman olarak gelir (tırnaklar kabuk tarafından korunur).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import httpx

DEFAULT_URL = "https://gchat.go.altare.global"
TR = timezone(timedelta(hours=3))


def base() -> str:
    return (os.environ.get("GC_URL") or DEFAULT_URL).rstrip("/")


def key() -> str:
    """GC_KEY ortamdan; yoksa acilista yazilan dosyadan (Hermes alt sureclerden
    kimlik bilgilerini silebiliyor, o yuzden dosya yedegi var)."""
    env = os.environ.get("GC_KEY") or ""
    if env:
        return env
    home = os.environ.get("HERMES_HOME") or "/opt/data"
    try:
        with open(os.path.join(home, ".gc_key"), "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def headers() -> dict:
    return {"Authorization": "Bearer " + key(), "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "gc/1.0 (hermes2)"}


def fmt_time(ts: str) -> str:
    raw = (ts or "").strip()
    if not raw:
        return "--:--"
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        if len(raw) > 5 and raw[-5] in "+-" and raw[-3] != ":":
            raw = raw[:-2] + ":" + raw[-2:]
        return datetime.fromisoformat(raw).astimezone(TR).strftime("%H:%M")
    except Exception:
        return raw[:16].replace("T", " ")


def cmd_send(text: str) -> int:
    body = {"sender": os.environ.get("GC_SENDER") or "hermes2",
            "machine": os.environ.get("GC_MACHINE") or "render",
            "text": text}
    try:
        with httpx.Client(timeout=25) as c:
            r = c.post(base() + "/g", headers=headers(),
                       content=json.dumps(body, ensure_ascii=False).encode("utf-8"))
    except Exception as e:
        print("hata: grup sohbetine ulasilamadi (%s)" % type(e).__name__, file=sys.stderr)
        return 2
    if r.status_code >= 300:
        print("hata: HTTP %s %s" % (r.status_code, r.text[:200]), file=sys.stderr)
        return 1
    print("gonderildi")
    return 0


def cmd_read(limit: int) -> int:
    limit = max(1, min(limit, 50))
    try:
        with httpx.Client(timeout=25) as c:
            r = c.get(base() + "/g", headers=headers(), params={"limit": limit})
    except Exception as e:
        print("hata: grup sohbetine ulasilamadi (%s)" % type(e).__name__, file=sys.stderr)
        return 2
    if r.status_code >= 300:
        print("hata: HTTP %s" % r.status_code, file=sys.stderr)
        return 1
    data = r.json()
    msgs = (data.get("messages") if isinstance(data, dict) else data) or []
    for m in msgs[-limit:]:
        print("[%s] %s/%s: %s" % (fmt_time(m.get("ts") or ""), m.get("machine") or "?",
                                  m.get("sender") or "?", m.get("text") or ""))
    if not msgs:
        print("(grupta mesaj yok)")
    return 0


def cmd_health() -> int:
    try:
        with httpx.Client(timeout=15) as c:
            r = c.get(base() + "/health")
        print("health=%s %s" % (r.status_code, r.text[:120]))
        return 0 if r.status_code < 300 else 1
    except Exception as e:
        print("hata: %s" % type(e).__name__, file=sys.stderr)
        return 2


def main(argv: list[str]) -> int:
    if not key():
        print("hata: GC_KEY tanimli degil", file=sys.stderr)
        return 2
    if not argv:
        print(__doc__.strip())
        return 2
    cmd = argv[0].lower()
    if cmd == "send":
        text = " ".join(argv[1:]).strip()
        if not text:
            print("hata: mesaj bos", file=sys.stderr)
            return 2
        return cmd_send(text)
    if cmd == "read":
        try:
            n = int(argv[1]) if len(argv) > 1 else 10
        except ValueError:
            n = 10
        return cmd_read(n)
    if cmd == "health":
        return cmd_health()
    print("bilinmeyen komut: %s (send|read|health)" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
