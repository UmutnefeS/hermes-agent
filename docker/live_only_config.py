#!/usr/bin/env python3
"""Hermes2: etkin config'te tek model gemini-4-live birak (idempotent).

$HERMES_HOME/config.yaml imajdan yalnizca ilk acilista kopyalanir
(stage2-hook seed_one), bu yuzden imajdaki ornegin guncellenmesi mevcut
kurulumu degistirmez. Bu betik her acilista calisir:

  * model.default  -> gemini-4-live
  * model.provider -> live-shim
  * fallback_providers -> []        (baska model yok)
  * providers.live-shim tanimini ekler (127.0.0.1:8765)

Metin uzerinde hedefli duzenleme yapar (yorumlar korunur); sonuc YAML olarak
dogrulanamazsa tam YAML yazimina duser. Degisiklik varsa yedek birakir
(config.yaml.bak-live-only) ve "CHANGED" yazar.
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


def set_model_key(text: str, key: str, value: str) -> str:
    """model: blogunun icindeki ilk `key:` satirini degistir."""
    lines = text.splitlines(keepends=True)
    in_model = False
    for i, line in enumerate(lines):
        if re.match(r"^model:\s*$", line):
            in_model = True
            continue
        if in_model:
            if re.match(r"^\S", line):  # yeni top-level blok
                break
            if re.match(r"^\s+%s\s*:" % re.escape(key), line):
                indent = re.match(r"^(\s+)", line).group(1)
                lines[i] = '%s%s: "%s"\n' % (indent, key, value)
                return "".join(lines)
    # anahtar yoksa model: blogunun basina ekle
    for i, line in enumerate(lines):
        if re.match(r"^model:\s*$", line):
            lines.insert(i + 1, '  %s: "%s"\n' % (key, value))
            return "".join(lines)
    return text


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
    if "fallback_providers" not in text:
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
    try:
        import yaml
        data = yaml.safe_load(text) or {}
    except Exception as exc:  # noqa: BLE001
        print("dogrulama: YAML hatasi: %s" % exc)
        return False
    model = data.get("model") or {}
    ok = (model.get("default") == MODEL and model.get("provider") == PROVIDER
          and not data.get("fallback_providers")
          and isinstance((data.get("providers") or {}).get(PROVIDER), dict))
    if not ok:
        print("dogrulama basarisiz: default=%r provider=%r fallbacks=%r"
              % (model.get("default"), model.get("provider"), data.get("fallback_providers")))
    return ok


def dump_yaml(text: str) -> str:
    """Son care: tam YAML yazimi (yorumlar kaybolur, degerler korunur)."""
    import yaml
    data = yaml.safe_load(text) or {}
    model = data.setdefault("model", {})
    model["default"] = MODEL
    model["provider"] = PROVIDER
    data["fallback_providers"] = []
    providers = data.setdefault("providers", {})
    providers[PROVIDER] = {"base_url": "http://127.0.0.1:8765/v1",
                           "key_env": "OPENAI_API_KEY",
                           "model": MODEL}
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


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
        print("hedefli duzenleme dogrulanamadi, tam YAML yazimina geciliyor")
        text = dump_yaml(original)
        if not verify(text):
            print("SONUC: config guncellenemedi")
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
