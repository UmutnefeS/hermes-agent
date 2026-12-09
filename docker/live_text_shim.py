#!/usr/bin/env python3
"""gemini-4-live -> OpenAI chat/completions koprusu (Hermes2), arac destekli.

gemini-4-live yalnizca Live API (WebSocket, bidiGenerateContent) ile calisir ve
sadece AUDIO cikis kabul eder; metin cevabi outputAudioTranscription'dan alinir.
Bu sunucu Hermes'in OpenAI uyumlu istemcisine 127.0.0.1 uzerinden cevap verir:

  * Her istekte kisa omurlu bir Live oturumu acar.
  * Istekteki `tools` tanimlarini Live API functionDeclarations'a cevirir.
  * Model arac cagirirsa (toolCall) bunu OpenAI `tool_calls` olarak dondurur;
    araci Hermes calistirir ve sonucu bir sonraki istekte `role: tool` olarak
    geri gonderir. O istekte gecmis, functionCall + toolResponse olarak
    yeniden kurulur ve model cevabina devam eder.
  * Metin cevaplar ses uretilip transkript edilerek alinir.

Sinirlar: arac CALISTIRMAZ (Hermes calistirir); oturum basina tek tur.
"""
import asyncio
import json
import os
import re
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

# Gemini Schema'nin kabul ettigi alanlar. OpenAI/JSON Schema'nin geri kalani
# ($schema, additionalProperties, $ref, const, oneOf ...) 400 verdigi icin atilir.
SCHEMA_KEYS = {
    "type", "format", "title", "description", "nullable", "enum", "maxItems",
    "minItems", "properties", "required", "items", "minProperties",
    "maxProperties", "minimum", "maximum", "minLength", "maxLength", "pattern",
    "example", "anyOf", "propertyOrdering", "default",
}
TYPE_MAP = {"integer": "integer", "number": "number", "string": "string",
            "boolean": "boolean", "array": "array", "object": "object"}


def _api_key():
    for name in ("GOOGLE_API_KEY", "GOOGLE_API_KEY_UMUTTNEFES", "GEMINI_API_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _text_of(content):
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def sanitize_schema(schema):
    """JSON Schema -> Gemini Schema (desteklenmeyen alanlar atilir)."""
    if not isinstance(schema, dict):
        return None
    if "$ref" in schema or "oneOf" in schema or "allOf" in schema or "const" in schema:
        return {"type": "string", "description": "serbest metin"}
    out = {}
    for key, val in schema.items():
        if key not in SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(val, dict):
            props = {}
            for name, sub in val.items():
                cleaned = sanitize_schema(sub) if isinstance(sub, dict) else None
                props[str(name)] = cleaned or {"type": "string"}
            out["properties"] = props
        elif key == "items":
            out["items"] = sanitize_schema(val) if isinstance(val, dict) else {"type": "string"}
        elif key == "anyOf" and isinstance(val, list):
            cleaned = [sanitize_schema(v) for v in val if isinstance(v, dict)]
            if cleaned:
                out["anyOf"] = cleaned
        elif key == "type":
            if isinstance(val, list):
                types = [t for t in val if isinstance(t, str) and t in TYPE_MAP]
                if types:
                    out["type"] = types[0]
                    if "null" in val:
                        out["nullable"] = True
            elif isinstance(val, str) and val in TYPE_MAP:
                out["type"] = val
        else:
            out[key] = val
    if "type" not in out and "properties" in out:
        out["type"] = "object"
    if "type" not in out and "anyOf" not in out:
        return None
    return out


def openai_tools_to_gemini(tools):
    decls = []
    for tool in tools or []:
        if not isinstance(tool, dict):
            continue
        fn = tool.get("function") if tool.get("type") == "function" else tool
        if not isinstance(fn, dict):
            continue
        name = (fn.get("name") or "").strip()
        if not name:
            continue
        decl = {"name": name}
        desc = (fn.get("description") or "").strip()
        if desc:
            decl["description"] = desc[:1000]
        params = sanitize_schema(fn.get("parameters") or {})
        if params:
            decl["parameters"] = params
        decls.append(decl)
    return decls


def _call_id(name):
    safe = re.sub(r"[^A-Za-z0-9_]", "_", name or "tool")[:40]
    return "call_%s_%s" % (safe, uuid.uuid4().hex[:12])


def _name_from_id(call_id):
    match = re.match(r"^call_([A-Za-z0-9_]+?)_[0-9a-f]{12}$", call_id or "")
    return match.group(1) if match else ""


def build_turns(messages):
    """OpenAI mesaj listesi -> (system_text, turns, son_mesaj_turu, son_icerik)."""
    system_parts, turns = [], []
    call_names = {}
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "").strip()
        if role == "system":
            txt = _text_of(msg.get("content")).strip()
            if txt:
                system_parts.append(txt)
            continue
        if role in ("assistant", "model"):
            parts = []
            txt = _text_of(msg.get("content")).strip()
            if txt:
                parts.append({"text": txt})
            for tc in msg.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                name = (fn.get("name") or "").strip()
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args) if args.strip() else {}
                    except Exception:
                        args = {"input": args}
                if not isinstance(args, dict):
                    args = {"input": args}
                if tc.get("id"):
                    call_names[tc["id"]] = name
                parts.append({"functionCall": {"name": name, "args": args}})
            if parts:
                turns.append({"role": "model", "parts": parts})
            continue
        if role in ("tool", "function"):
            name = (msg.get("name") or "").strip() or \
                call_names.get(msg.get("tool_call_id") or "", "") or \
                _name_from_id(msg.get("tool_call_id") or "")
            content = _text_of(msg.get("content"))
            fn_response = {"name": name or "tool",
                           "response": {"result": content[:60000]}}
            if msg.get("tool_call_id"):
                fn_response["id"] = str(msg["tool_call_id"])
            turns.append({"role": "user", "parts": [{"functionResponse": fn_response}]})
            continue
        txt = _text_of(msg.get("content")).strip()
        if txt:
            turns.append({"role": "user", "parts": [{"text": txt}]})
    return "\n\n".join(system_parts), turns


async def _live_turn(messages, tools=None, tool_choice=None):
    """Tek Live oturumu: (metin, [tool_call], sure)."""
    key = _api_key()
    if not key:
        raise RuntimeError("GOOGLE_API_KEY yok")
    system, turns = build_turns(messages)
    if not turns:
        turns = [{"role": "user", "parts": [{"text": "Merhaba"}]}]
    decls = openai_tools_to_gemini(tools)
    setup = {
        "model": "models/" + MODEL,
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "outputAudioTranscription": {},
    }
    if system:
        setup["systemInstruction"] = {"parts": [{"text": system}]}
    if decls:
        setup["tools"] = [{"functionDeclarations": decls}]
        mode = {"none": "NONE", "required": "ANY"}.get(str(tool_choice or "").lower(), "AUTO")
        if mode != "AUTO":
            setup["toolConfig"] = {"functionCallingConfig": {"mode": mode}}

    # Son tur bir arac sonucuysa duz metin transkript gonderilir: bu model
    # (AUDIO cikis) native toolResponse'tan sonra sohbete kayiyor, metin
    # transkriptte ise arac sonucunu kullaniyor.
    last = turns[-1]
    is_tool_response = bool(last["parts"] and "functionResponse" in last["parts"][0])
    if is_tool_response:
        transcript = []
        for turn in turns:
            for part in turn["parts"]:
                if "text" in part:
                    label = "KULLANICI" if turn["role"] == "user" else "ASISTAN"
                    transcript.append("%s: %s" % (label, part["text"]))
                elif "functionCall" in part:
                    call = part["functionCall"]
                    transcript.append("ASISTAN arac cagrisi: %s(%s)" % (
                        call.get("name"),
                        json.dumps(call.get("args") or {}, ensure_ascii=False)))
                elif "functionResponse" in part:
                    resp = part["functionResponse"]
                    result = (resp.get("response") or {}).get("result", "")
                    transcript.append("ARAC SONUCU (%s): %s" % (resp.get("name"), result))
        body = "\n".join(transcript)
        last = {"role": "user", "parts": [{"text": body + (
            "\n\nYukaridaki arac sonucunu kullanarak kullanicinin son istegine kisa ve net "
            "yanit ver. Istek henuz tamamlanmadiysa siradaki araci cagir.")}]}
        turns = turns + [last]
        is_tool_response = False
    history = turns[:-1] if len(turns) > 1 else []

    text_parts, calls = [], []
    url = WS_BASE + "?key=" + key
    async with websockets.connect(url, open_timeout=20, max_size=None, ping_interval=20) as ws:
        await ws.send(json.dumps({"setup": setup}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=TIMEOUT))
            if "setupComplete" in msg:
                break
            if "error" in msg:
                raise RuntimeError(json.dumps(msg["error"])[:400])
        if history:
            await ws.send(json.dumps({"clientContent": {"turns": history, "turnComplete": False}}))
        if is_tool_response:
            responses = [p["functionResponse"] for p in last["parts"] if "functionResponse" in p]
            await ws.send(json.dumps({"toolResponse": {"functionResponses": responses}}))
        else:
            await ws.send(json.dumps({"clientContent": {"turns": [last], "turnComplete": True}}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=TIMEOUT))
            if "error" in msg:
                raise RuntimeError(json.dumps(msg["error"])[:400])
            if msg.get("toolCall"):
                for call in (msg["toolCall"].get("functionCalls") or []):
                    calls.append({"name": call.get("name") or "",
                                  "args": call.get("args") or {}})
            content = msg.get("serverContent") or {}
            piece = (content.get("outputTranscription") or {}).get("text")
            if piece:
                text_parts.append(piece)
            if content.get("turnComplete"):
                break
            if calls and not content:
                break
    return "".join(text_parts).strip(), calls


def _usage(messages, text):
    tin = sum(len(str(m.get("content") or "")) for m in messages or []) // 4
    return {"prompt_tokens": tin, "completion_tokens": len(text) // 4,
            "total_tokens": tin + len(text) // 4}


def _describe_calls(calls):
    if not calls:
        return ""
    parts = []
    for call in calls[:4]:
        try:
            args = json.dumps(call.get("args") or {}, ensure_ascii=False)
        except Exception:
            args = "?"
        parts.append("%s(%s)" % (call.get("name") or "?", args[:160]))
    return " toolcalls=" + "; ".join(parts)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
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
            self._send_json(400, {"error": {"message": "bad json: %s" % exc,
                                            "type": "invalid_request_error"}})
            return
        messages = req.get("messages") or []
        stream = bool(req.get("stream"))
        tools = req.get("tools") or []
        tool_choice = req.get("tool_choice")
        started = time.time()
        try:
            text, calls = asyncio.run(_live_turn(messages, tools, tool_choice))
            err = None
        except Exception as exc:
            err = "%s: %s" % (type(exc).__name__, exc)
            text, calls = "", []
            # Arac tanimlari reddedilirse sohbet tamamen dusmesin: araclarsiz tekrar dene.
            if tools:
                sys.stderr.write("live_shim: arac tanimlariyla hata (%s), araclarsiz tekrar\n"
                                 % err[:200])
                sys.stderr.flush()
                try:
                    text, calls = asyncio.run(_live_turn(messages, [], tool_choice))
                    err = None
                except Exception as exc2:
                    err = "%s: %s" % (type(exc2).__name__, exc2)
                    text, calls = "", []
        elapsed = time.time() - started
        sys.stderr.write(
            "live_shim model=%s msgs=%d tools=%d stream=%s chars=%d calls=%d dur=%.1fs err=%s%s\n"
            % (MODEL, len(messages), len(tools or []), stream, len(text), len(calls),
               elapsed, (err or "-")[:200], _describe_calls(calls)))
        sys.stderr.flush()
        if err:
            self._send_json(502, {"error": {"message": err, "type": "upstream_error"}})
            return

        cid = "chatcmpl-" + uuid.uuid4().hex[:20]
        created = int(time.time())
        if calls:
            tool_calls = []
            for call in calls:
                tool_calls.append({
                    "id": _call_id(call["name"]),
                    "type": "function",
                    "function": {"name": call["name"],
                                 "arguments": json.dumps(call["args"], ensure_ascii=False)},
                })
            finish = "tool_calls"
            message = {"role": "assistant",
                       "content": text or None,
                       "tool_calls": tool_calls}
        else:
            tool_calls, finish = [], "stop"
            message = {"role": "assistant", "content": text}

        if not stream:
            self._send_json(200, {
                "id": cid, "object": "chat.completion", "created": created, "model": MODEL,
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": _usage(messages, text)})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def chunk(delta, finish_reason=None, usage=None):
            payload = {"id": cid, "object": "chat.completion.chunk", "created": created,
                       "model": MODEL,
                       "choices": [{"index": 0, "delta": delta,
                                    "finish_reason": finish_reason}]}
            if usage is not None:
                payload["usage"] = usage
            self.wfile.write(b"data: " + json.dumps(payload, ensure_ascii=False).encode() + b"\n\n")
            self.wfile.flush()

        try:
            if tool_calls:
                if text:
                    chunk({"role": "assistant", "content": text})
                else:
                    chunk({"role": "assistant", "content": None})
                for index, call in enumerate(tool_calls):
                    chunk({"tool_calls": [{"index": index, "id": call["id"],
                                           "type": "function",
                                           "function": {"name": call["function"]["name"],
                                                        "arguments": ""}}]})
                    chunk({"tool_calls": [{"index": index,
                                           "function": {"arguments":
                                                        call["function"]["arguments"]}}]})
                chunk({}, finish, _usage(messages, text))
            else:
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
    sys.stderr.write("live_shim listening on 127.0.0.1:%d model=%s (tools acik)\n"
                     % (PORT, MODEL))
    sys.stderr.flush()
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
