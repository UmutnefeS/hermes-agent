#!/usr/bin/env python3
"""Hermes2: Hindsight MCP sunucusunu ve !k/!h kısayol pluginini etkin config'e yaz.

Render'da kalıcı disk yok: $HERMES_HOME/config.yaml her konteyner açılışında
yeniden seed edilir. Bu betik her açılışta çalışır ve config'i istenen hale
getirir (idempotent, yorumları koruyan yazıcı ile):

  * mcp_servers.hindsight  -> url + Authorization: Bearer ${HINDSIGHT_API_KEY}
                              + tools.include: [retain, recall]
  * plugins.enabled        -> "hindsight-shortcuts" eklenir (plugin imajda
                              /opt/hermes/plugins altında durur)

Anahtar Render env'inde (HINDSIGHT_API_KEY) tutulur; config'e asla yazılmaz,
yalnızca ${HINDSIGHT_API_KEY} yer tutucusu girer (Hermes açılışta çözer).
Anahtar yoksa hiçbir şey yazılmaz. Asla açılışı bozmaz: hata yutar, çıkış 0.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

URL = "https://gchat.go.altare.global/hindsight/mcp/hermes/"
PLUGINS = ("hindsight-shortcuts", "groupchat")


def _want() -> dict:
    return {
        "url": URL,
        "headers": {"Authorization": "Bearer ${HINDSIGHT_API_KEY}",
                    "User-Agent": "gc/1.0 (hermes2)"},
        "tools": {"include": ["retain", "recall", "get_document", "list_documents"],
                    "resources": False, "prompts": False},
        "timeout": 120,
        "connect_timeout": 30,
    }


def main() -> int:
    if not (os.environ.get("HINDSIGHT_API_KEY") or "").strip():
        print("SKIP HINDSIGHT_API_KEY yok (MCP yazilmadi)")
        return 0
    home = Path(os.environ.get("HERMES_HOME") or "/opt/data")
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        print("SKIP %s yok" % cfg_path)
        return 0

    sys.path.insert(0, "/opt/hermes")
    from hermes_cli.config import load_config
    from hermes_cli.config_backend import write_config_keys

    cfg = load_config() or {}
    servers = cfg.get("mcp_servers")
    current = servers.get("hindsight") if isinstance(servers, dict) else None
    plugins = cfg.get("plugins")
    enabled = plugins.get("enabled") if isinstance(plugins, dict) else None
    enabled_list = list(enabled) if isinstance(enabled, list) else []

    updates: dict = {}
    if current != _want():
        updates["mcp_servers.hindsight"] = _want()
    # /g hizli komutu: kabukta calisir, ciktisi aynen gonderilir (model araya girmez).
    quick = cfg.get("quick_commands")
    quick = dict(quick) if isinstance(quick, dict) else {}
    want_quick = {"type": "exec", "command": "/usr/local/bin/gc read 10"}
    if quick.get("g") != want_quick:
        updates["quick_commands.g"] = want_quick

    missing = [p for p in PLUGINS if p not in enabled_list]
    if missing:
        updates["plugins.enabled"] = enabled_list + missing
    if not updates:
        print("OK degisiklik yok")
        return 0

    backup = cfg_path.with_name("config.yaml.bak-hindsight")
    backup.write_bytes(cfg_path.read_bytes())

    write_config_keys(cfg_path, updates)

    # Dogrulama: dosya imzasi degistigi icin load_config yeniden ayristirir.
    # Bozuksa yedegi geri koy (acilis asla bozulmasin).
    try:
        again = load_config() or {}
        mcp_ok = (again.get("mcp_servers") or {}).get("hindsight", {}).get("url") == URL
        enabled_after = (again.get("plugins") or {}).get("enabled") or []
        plug_ok = all(p in enabled_after for p in PLUGINS)
    except Exception as exc:
        cfg_path.write_bytes(backup.read_bytes())
        print("ROLLBACK ayristirma hatasi: %s: %s" % (type(exc).__name__, exc))
        return 0
    if not (mcp_ok and plug_ok):
        print("CHANGED-DOGRULANMADI mcp=%s plugin=%s" % (mcp_ok, plug_ok))
        return 1
    print("CHANGED " + ",".join(sorted(updates)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # asla acilisi bozma
        print("HATA %s: %s" % (type(exc).__name__, exc))
        sys.exit(0)
