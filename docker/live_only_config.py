#!/usr/bin/env python3
"""Hermes2: etkin config'te tek model gemini-4-live birak (idempotent, yaml'siz).

$HERMES_HOME/config.yaml imajdan ilk acilista kopyalanir; Render'da kalici disk
yoksa her acilista yeniden seed edilir. Yine de disk eklenirse veya seed
atlanirsa etkin config eski kalabilir; bu betik her acilista istenen hali
garantiler:

  * model.default  -> gemini-4-live
  * model.provider -> live-shim
  * fallback_providers -> []        (baska model yok)
  * providers.live-shim tanimini ekler (127.0.0.1:8765)

Metin uzerinde hedefli duzenleme yapar (yorumlar korunur) ve sonucu yine metin
uzerinden dogrular; PyYAML'a ihtiyac duymaz (venv'de yok).
Degisiklik varsa yedek birakir (config.yaml.bak-live-only) ve "CHANGED" yazar.
"""
import os
import re
import sys
from pathlib import Path

PROVIDER = "live-shim"
MODEL = "gemini-4-live"
PROVIDER_BLOCK = (
    "  live-shim:\n"
    '    base_url: "http://127.0.0.1:8765/v1"\n'
    '    key_env: "OPENAI_API_KEY"\n'
    '    model: "gemini-4-live"\n'
)


def home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or "/opt/data")


def _model_block(text: str):
    """(baslangic, bitis) satir indeksleri: model: blogunun govdesi."""
    lines = text.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^model:\s*$", line):
            start = i + 1
            continue
        if start is not None and re.match(r"^\S", line):
            return lines, start, i
    return lines, start, len(lines) if start is not None else None


def set_model_key(text: str, key: str, value: str) -> str:
    lines, start, end = _model_block(text)
    if start is None:
        return text
    for i in range(start, end):
        if re.match(r"^\s+%s\s*:" % re.escape(key), lines[i]):
            indent = re.match(r"^(\s+)", lines[i]).group(1)
            lines[i] = '%s%s: "%s"\n' % (indent, key, value)
            return "".join(lines)
    lines.insert(start, '  %s: "%s"\n' % (key, value))
    return "".join(lines)


def set_fallbacks_empty(text: str) -> str:
    lines = text.splitlines(keepends=True)
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^fallback_providers\s*:", line):
            out.append("fallback_providers: []\n")
            i += 1
            while i < len(lines) and re.match(r"^(\s+\S|\s*-)", lines[i]):
                i += 1
            continue
        out.append(line)
        i += 1
    text = "".join(out)
    if not re.search(r"^fallback_providers\s*:", text, re.M):
        text = text.rstrip("\n") + "\n\nfallback_providers: []\n"
    return text


def ensure_provider(text: str) -> str:
    if re.search(r"^  live-shim\s*:", text, re.M):
        return text
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if re.match(r"^providers\s*:\s*$", line):
            lines.insert(i + 1, PROVIDER_BLOCK)
            return "".join(lines)
    return text.rstrip("\n") + "\n\nproviders:\n" + PROVIDER_BLOCK


def verify(text: str) -> bool:
    lines, start, end = _model_block(text)
    if start is None:
        print("dogrulama basarisiz: model: blogu yok")
        return False
    body = "".join(lines[start:end])
    has_default = re.search(r'^\s+default:\s*"%s"\s*$' % re.escape(MODEL), body, re.M)
    has_provider = re.search(r'^\s+provider:\s*"%s"\s*$' % re.escape(PROVIDER), body, re.M)
    no_fallbacks = re.search(r"^fallback_providers:\s*\[\]\s*$", text, re.M)
    has_named = re.search(r"^  live-shim\s*:", text, re.M)
    ok = bool(has_default and has_provider and no_fallbacks and has_named)
    if not ok:
        print("dogrulama basarisiz: default=%s provider=%s fallbacks_bos=%s saglayici=%s"
              % (bool(has_default), bool(has_provider), bool(no_fallbacks), bool(has_named)))
    return ok


def main() -> int:
    path = home() / "config.yaml"
    if not path.is_file():
        print("config.yaml yok, atlandi (%s)" % path)
        return 0
    original = path.read_text(encoding="utf-8")
    text = set_fallbacks_empty(original)
    text = set_model_key(text, "default", MODEL)
    text = set_model_key(text, "provider", PROVIDER)
    text = ensure_provider(text)
    if not verify(text):
        print("SONUC: config istenen hale getirilemedi, dosya degistirilmedi")
        return 1
    if text == original:
        print("config zaten istenen halde: model=%s provider=%s fallback=0" % (MODEL, PROVIDER))
        return 0
    backup = path.with_name("config.yaml.bak-live-only")
    if not backup.exists():
        backup.write_text(original, encoding="utf-8")
    tmp = path.with_name("config.yaml.tmp-live-only")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    print("CHANGED config guncellendi: model=%s provider=%s fallback=0 (yedek: %s)"
          % (MODEL, PROVIDER, backup.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
