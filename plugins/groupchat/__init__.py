"""groupchat — makineler arası ortak sohbet (``!g``).

Aynı sohbet akışını Hermes1 (telefon), Hermes2 (Render), InstaBox, Railway ve
Altare2 görür. Servis Altare2'de: ``https://localhost-0.tailb24614.ts.net/gc``
(POST /g yazar, GET /g?limit=N okur). Kimlik: ``Authorization: Bearer <GC_KEY>``.

Bu plugin iki şey yapar:

* ``group_chat_send`` / ``group_chat_read`` araçları (model doğrudan çağırabilir)
* ``pre_gateway_dispatch``: Telegram'da ``!g <metin>`` yazınca mesajı bu araçları
  kullanacak talimata çevirir; ``!g`` (boş) son mesajları okutur.

Anahtar Render env'inde (GC_KEY); kodda sır yok. Servis erişilemezse araç açık
şekilde hata döndürür, uydurmaz.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

import httpx

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://gchat.go.altare.global"
MACHINE = "render"
SENDER = "hermes2"
TIMEOUT = 40
TR = timezone(timedelta(hours=3))
# Cloudflare, varsayilan python UA'sini 403 ile engelliyor: acik UA gonder.
UA = "gc/1.0 (hermes2)"


def _base() -> str:
    return (os.environ.get("GC_URL") or DEFAULT_URL).rstrip("/")


def _key() -> str:
    return os.environ.get("GC_KEY") or ""


def _headers() -> dict:
    return {"Authorization": "Bearer " + _key(), "Content-Type": "application/json",
            "User-Agent": UA}


def _request(method: str, path: str, **kw):
    """Tek tekrar: funnel ucu (telefon uzerinden) ara sira TLS el sikismasinda zaman
    asimina dusuyor; ilk deneme basarisizsa bir kez daha denenir."""
    last = None
    for attempt in (1, 2):
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                return client.request(method, _base() + path, headers=_headers(), **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout) as e:
            last = e
            logger.warning("groupchat %s deneme %d basarisiz %s", path, attempt, type(e).__name__)
    raise last


def _post(text: str) -> str:
    if not _key():
        return "grup sohbeti yapılandırılmadı (GC_KEY yok)"
    try:
        r = _request("POST", "/g", json={"sender": SENDER, "machine": MACHINE, "text": text})
        if r.status_code >= 300:
            logger.warning("groupchat send status=%s", r.status_code)
            return "grup sohbetine yazılamadı (HTTP %s)" % r.status_code
        return "gruba yazıldı: " + text[:200]
    except Exception as e:
        logger.warning("groupchat send failed %s", type(e).__name__)
        return "grup sohbetine ulaşılamıyor (bağlantı zaman aşımı); tekrar dene"


def _fmt(ts: str) -> str:
    """ISO zamanı İstanbul saatine çevir (okunamazsa olduğu gibi bırak)."""
    raw = (ts or "").strip()
    if not raw:
        return "--:--"
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        if len(raw) > 5 and raw[-5] in "+-" and raw[-3] != ":":
            raw = raw[:-2] + ":" + raw[-2:]  # +0000 -> +00:00
        return datetime.fromisoformat(raw).astimezone(TR).strftime("%H:%M")
    except Exception:
        return raw[:16].replace("T", " ")


def _read(limit: int = 10) -> str:
    if not _key():
        return "grup sohbeti yapılandırılmadı (GC_KEY yok)"
    limit = max(1, min(int(limit or 10), 50))
    try:
        r = _request("GET", "/g", params={"limit": limit})
        if r.status_code >= 300:
            return "grup sohbeti okunamadı (HTTP %s)" % r.status_code
        data = r.json()
        msgs = data.get("messages") if isinstance(data, dict) else data
        msgs = msgs or []
        if not msgs:
            return "grupta henüz mesaj yok."
        lines = []
        for m in msgs[-limit:]:
            lines.append("[%s] %s/%s: %s" % (
                _fmt(m.get("ts") or m.get("time") or ""),
                m.get("machine") or "?", m.get("sender") or "?",
                (m.get("text") or "").replace("\n", " ")))
        return "\n".join(lines)
    except Exception as e:
        logger.warning("groupchat read failed %s", type(e).__name__)
        return "grup sohbetine ulaşılamıyor (bağlantı zaman aşımı); tekrar dene"


# ---- araçlar -------------------------------------------------------------

def _schema(name: str, description: str, properties: dict, required=None) -> dict:
    params: dict = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    params["additionalProperties"] = False
    return {"name": name, "description": description, "parameters": params}


SEND_SCHEMA = _schema(
    "group_chat_send",
    "Ortak grup sohbetine mesaj yaz (Hermes1 telefon, Hermes2 Render, InstaBox, Railway, "
    "Altare2 aynı akışı görür). Kullanıcı '!g ...' yazdığında ya da açıkça gruba bir şey "
    "yazılmasını istediğinde kullan.",
    {"text": {"type": "string", "description": "Gruba yazılacak metin."}},
    ["text"])

READ_SCHEMA = _schema(
    "group_chat_read",
    "Ortak grup sohbetindeki son mesajları oku. Kullanıcı '!g' yazdığında ya da grupta ne "
    "konuşulduğunu sorduğunda kullan. Biçim: [saat] makine/kim: metin.",
    {"limit": {"type": "integer", "description": "Kaç mesaj (varsayılan 10, en çok 50).",
               "minimum": 1, "maximum": 50}})


def handle_send(args: dict, **_kw) -> str:
    text = str((args or {}).get("text") or "").strip()
    if not text:
        return "yazılacak metin boş"
    return _post(text)


def handle_read(args: dict, **_kw) -> str:
    try:
        limit = int((args or {}).get("limit") or 10)
    except (TypeError, ValueError):
        limit = 10
    return _read(limit)


# ---- !g kısayolu ---------------------------------------------------------

def _on_pre_gateway_dispatch(event=None, gateway=None, session_store=None, **kwargs):
    """``!g`` mesajlarını doğrudan işler: HTTP çağrısı burada yapılır, modele yalnızca
    sonucu aktarmak kalır (araç seçimine bağlı kalmasın, deterministik olsun)."""
    text = getattr(event, "text", None)
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped.lower().startswith("!g"):
        return None
    # Ortak grup sohbetinde !g'ye SADECE Hermes1 (telefon) cevap verir; bu bot
    # grupta susar (ayni mesaji her bot gonderirse cift kayit olur). DM'de normal.
    ctype = str(getattr(getattr(event, "source", None), "chat_type", "") or "").strip().lower()
    if ctype in ("group", "forum", "channel", "supergroup"):
        return {"action": "skip", "reason": "grup sohbetinde !g yalniz Hermes1 tarafindan cevaplanir"}
    rest = stripped[2:].strip()
    # "!g oku" da okuma sayilir (ciplak "!g" gateway'de komut gibi ele alinabiliyor).
    if rest.lower() in ("oku", "read", "liste", "list"):
        rest = ""
    if rest:
        result = _post(rest)
        return {"action": "rewrite", "text": (
            "Kullanıcı ortak gruba şunu yazdı: " + rest + "\n"
            "Sonuç: " + result + "\n"
            "Bu sonucu tek satırda, aynen aktar; başka bir şey ekleme.")}
    # Okuma modelden gecmesin: listeyi Telegram'a dogrudan bas, mesaji dusur.
    text_out = _read(10)
    if _tg_say(event, text_out):
        return {"action": "skip", "reason": "!g oku dogrudan gonderildi"}
    # Telegram degilse eski yol: "/g" hizli komutu (quick_commands.g -> gc read 10).
    return {"action": "rewrite", "text": "/g"}


def _tg_say(event, text: str) -> bool:
    """Telegram sohbetine dogrudan mesaj bas (model turu yok). Basarida True."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or ""
    src = getattr(event, "source", None)
    chat_id = getattr(src, "chat_id", None)
    platform = str(getattr(src, "platform", "") or "")
    if not token or not chat_id or "telegram" not in platform.lower():
        return False
    try:
        with httpx.Client(timeout=20) as client:
            r = client.post("https://api.telegram.org/bot" + token + "/sendMessage",
                            json={"chat_id": chat_id, "text": (text or "")[:4000]})
        ok = r.status_code < 300 and bool((r.json() or {}).get("ok"))
        logger.info("groupchat !g oku sendMessage ok=%s", ok)
        return ok
    except Exception as e:
        logger.warning("groupchat sendMessage failed %s", type(e).__name__)
        return False


def _cmd_g(raw_args: str = "", **kwargs) -> str:
    """``/g`` (Telegram'da ``!g``) komutu: args varsa gruba yazar, yoksa son 20 mesajı okur.
    Model çağrısı yok; cevap deterministik."""
    text = (raw_args or "").strip()
    if text and text.lower() not in ("oku", "read", "liste", "list"):
        return _post(text)
    return _read(20)


def register(ctx) -> None:
    ctx.register_tool(name="group_chat_send", toolset="groupchat", schema=SEND_SCHEMA,
                      handler=handle_send, requires_env=["GC_KEY"], emoji="💬",
                      description="Ortak grup sohbetine mesaj yaz.")
    ctx.register_tool(name="group_chat_read", toolset="groupchat", schema=READ_SCHEMA,
                      handler=handle_read, requires_env=["GC_KEY"], emoji="📥",
                      description="Ortak grup sohbetinin son mesajlarını oku.")
    ctx.register_command("g", handler=_cmd_g, args_hint="<metin>",
                         description="Ortak grup sohbeti: !g <metin> yazar, !g tek başına son 20 mesajı okur.")
    ctx.register_hook("pre_gateway_dispatch", _on_pre_gateway_dispatch)
