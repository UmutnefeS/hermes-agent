"""hindsight-shortcuts — ``!k`` / ``!h`` kısayolları.

Telegram'da Hermes'in slash öneki ``!`` olduğu için kullanıcı tanımlı kısayol
diye bir ayar yok; bu plugin gelen mesajı ``pre_gateway_dispatch`` ile
yönlendirir:

* ``!k <sorgu>`` -> "Hindsight hafızasında ara" (``mcp__hindsight__recall``)
* ``!h <metin>`` -> "Hindsight hafızasına kaydet" (``mcp__hindsight__retain``)

Başka ``!`` komutlarına (``!new``, ``!stop`` ...) dokunmaz; onlar normal
şekilde çalışır. Mesaj metni değiştirilir, gönderen/sohbet bilgisi korunur.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

RECALL_EMPTY = (
    "Hindsight hafızasında kayıtlı son şeyleri listele (mcp__hindsight__recall "
    "aracını kullan) ve kısaca özetle."
)


def _on_pre_gateway_dispatch(event=None, gateway=None, session_store=None, **kwargs):
    """``!k`` / ``!h`` mesajlarını MCP çağrısı talimatına çevirir."""
    text = getattr(event, "text", None)
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if len(stripped) < 2 or not stripped.startswith("!"):
        return None
    cmd = stripped[:2].lower()
    rest = stripped[2:].strip()
    if cmd == "!k":
        if not rest:
            return {"action": "rewrite", "text": RECALL_EMPTY}
        return {
            "action": "rewrite",
            "text": (
                "Hindsight hafızasında şunu ara ve kısaca özetle "
                "(mcp__hindsight__recall aracını kullan): " + rest
            ),
        }
    if cmd == "!h":
        if not rest:
            return None
        return {
            "action": "rewrite",
            "text": (
                "Şunu Hindsight hafızasına kalıcı olarak kaydet "
                "(mcp__hindsight__retain aracını kullan; sonucu tek satırda söyle): " + rest
            ),
        }
    return None


def register(ctx) -> None:
    ctx.register_hook("pre_gateway_dispatch", _on_pre_gateway_dispatch)
