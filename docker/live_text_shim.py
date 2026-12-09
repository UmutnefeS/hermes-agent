#!/usr/bin/env python3
"""gemini-4-live -> OpenAI chat/completions koprusu (Hermes2).

gemini-4-live yalnizca Live API (WebSocket, bidiGenerateContent) ile calisir ve
sadece AUDIO cikis kabul eder; metin cevabi outputAudioTranscription'dan alinir.
Bu kucuk sunucu, Hermes'in OpenAI uyumlu istemcisine 127.0.0.1 uzerinden cevap
verir: her istekte kisa omurlu bir Live oturumu acar, tum konusmayi tek tur
olarak gonderir, metin transkriptini toplar ve oturumu kapatir.

Sinirlar: arac (function calling) destegi yok; cevap suresi ses uretimiyle
orantili oldugu icin uzun cevaplar yavastir.
"""
import asyncio
import json
import os
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websockets

PORT = int(os.environ.get("LIVE_SHIM_PORT", "8765"))
MODEL = os.environ.get("LIVE_SHIM_MODEL", "gemini-4-live")
TIMEOUT = float(os.environ.get("LIVE_SHIM_TIMEOUT", "240"))
WS_BASE = ("wss://generativelanguage.googleapis.com/ws/"
           "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")


def _api_key():
    for name in ("GOOGLE_API_KEY", "GOOGLE_API_KEY_UMUTTNEFES", "GEMINI_API_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _split_messages(messages):
    """(system_text, turns) — system ayri, digerleri sirayla user/model turleri."""
    system_parts, turns = [], []
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "").strip()
        content = msg.get("content")
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        content = (content or "").strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        elif role in ("assistant", "model"):
            turns.append({"role": "model", "parts": [{"text": content}]})
        else:
            turns.append({"role": "user", "parts": [{"text": content}]})
    return "\n\n".join(system_parts), turns


async def _live_turn(messages):
    key = _api_key()
    if not key:
        raise RuntimeError("GOOGLE_API_KEY yok")
    system, turns = _split_messages(messages)
    if not turns:
        turns = [{"role": "user", "parts": [{"text": "Merhaba"}]}]
    setup = {
        "model": "models/" + MODEL,
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "outputAudioTranscription": {},
    }
    if system:
        setup["systemInstruction"] = {"parts": [{"text": system}]}
    parts = []
    url = WS_BASE + "?key=" + key
    async with websockets.connect(url, open_timeout=20, max_size=None, ping_interval=20) as ws:
        await ws.send(json.dumps({"setup": setup}))
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=TIMEOUT)
            msg = json.loads(raw)
            if "setupComplete" in msg:
                break
            if "error" in msg:
                raise RuntimeError(json.dumps(msg["error"])[:400])
        if len(turns) > 1:
            await ws.send(json.dumps({"clientContent": {"turns": turns[:-1], "turnComplete": False}}))
        await ws.send(json.dumps({"clientContent": {"turns": [turns[-1]], "turnComplete": True}}))
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=TIMEOUT)
            msg = json.loads(raw)
            if "error" in msg:
                raise RuntimeError(json.dumps(msg["error"])[:400])
            content = msg.get("serverContent") or {}
            text = (content.get("outputTranscription") or {}).get("text")
            if text:
                parts.append(text)
            if content.get("turnComplete"):
                break
    return "".join(parts).strip()


def _usage(messages, text):
    tin = sum(len(str(m.get("content") or "")) for m in messages or []) // 4
    return {"prompt_tokens": tin, "completion_tokens": len(text) // 4,
            "total_tokens": tin + len(text) // 4}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # sessiz: kendi logumuzu yaziyoruz
        return

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(200, {"object": "list", "data": [
                {"id": MODEL, "object": "model", "owned_by": "google",
                 "context_length": 131072}]})
        else:
            self._send_json(200, {"ok": True, "model": MODEL})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
        except Exception as exc:
            self._send_json(400, {"error": {"message": "bad json: %s" % exc, "type": "invalid_request_error"}})
            return
        messages = req.get("messages") or []
        stream = bool(req.get("stream"))
        started = time.time()
        try:
            text = asyncio.run(_live_turn(messages))
            err = None
        except Exception as exc:
            text, err = "", "%s: %s" % (type(exc).__name__, exc)
        elapsed = time.time() - started
        sys.stderr.write("live_shim model=%s msgs=%d stream=%s chars=%d dur=%.1fs err=%s\n"
                         % (MODEL, len(messages), stream, len(text), elapsed,
                            (err or "-")[:160]))
        sys.stderr.flush()
        if err:
            self._send_json(502, {"error": {"message": err, "type": "upstream_error"}})
            return
        cid = "chatcmpl-" + uuid.uuid4().hex[:20]
        created = int(time.time())
        if not stream:
            self._send_json(200, {
                "id": cid, "object": "chat.completion", "created": created, "model": MODEL,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                             "finish_reason": "stop"}],
                "usage": _usage(messages, text)})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        def chunk(delta, finish=None, usage=None):
            payload = {"id": cid, "object": "chat.completion.chunk", "created": created,
                       "model": MODEL,
                       "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            if usage is not None:
                payload["usage"] = usage
            self.wfile.write(b"data: " + json.dumps(payload).encode() + b"\n\n")
            self.wfile.flush()
        try:
            chunk({"role": "assistant", "content": text})
            chunk({}, "stop", _usage(messages, text))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except Exception:
            pass
        self.close_connection = True


def main():
    if not _api_key():
        sys.stderr.write("live_shim: GOOGLE_API_KEY yok, cikiliyor\n")
        sys.stderr.flush()
        return 1
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    sys.stderr.write("live_shim listening on 127.0.0.1:%d model=%s\n" % (PORT, MODEL))
    sys.stderr.flush()
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
