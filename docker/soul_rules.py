#!/usr/bin/env python3
"""Hermes2: grup zinciri kurallarini $HERMES_HOME/SOUL.md icine yaz (idempotent).

Render'da kalici disk yok; SOUL.md imajdan yalnizca ilk acilista kopyalanir. Bu
betik her acilista calisir ve isaretli blogu yoksa ekler, varsa dokunmaz.
Sonunda blogu dosyadan GERI OKUYUP loga basar (dogrulama).
Asla acilisi bozmaz.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

START = "<!-- gc-chain-rules -->"
END = "<!-- /gc-chain-rules -->"

BLOCK = START + """
## Grup zinciri kurallari (Telegram test grubu)

- Zincir gorevi geldiginde sirasi gelen botu @ ile etiketleyerek devredebilirsin.
- Bu etiketleme disinda hicbir yetkin genislenmez: yeni arac, yeni kanal, yeni onay yok.
- Bir adimin ciktisini gruba yazmadan devretme. Ciktisi gruba yazilmayan adim bitmis sayilmaz.
- Kendi ciktini de gruba yaz; devrettigin botun ciktisini sen yazmissin gibi gosterme.
- Zincirde ciktini SADECE Telegram'a degil, ortak hub'a da yaz (group_chat_send araci ya da
  "gc send"). Koordinator hub'i okur; hub'a yazilmayan adim onun icin sessizdir.
- Telegram cevabinda siradaki botu @ ile etiketle (ornek: @Hermes1_instinct1_bot).
- Zincirde devir satiri tam olarak su bicimde yazilir: devret: <makine adi>, is: ZINCIR ADIM <n>
  | @<hedef bot> | konu: <kisa>. Tek @ etiketi, kendi adin yazilmaz. Ornek: devret: telefon,
  is: ZINCIR ADIM 3 | @Hermes1_instinct1_bot | konu: Gemini Helium dogrulama.
  Makine adlari: telefon, render, instabox-umutnefes, instabox-eross75, altare2.
- Ciktiyi yazarken sahiplenme satirini da at: once "aldim <id>", sonra cikti, sonra devir.
  Uc satir, ayri mesajlar.
- Zincirde onceki adimin icerigi Hindsight'tan okunmaz; onceki bot ciktisini gruba/hub'a
  yazar, devralan oradan alir. Devir satirinda "konu:" alanina onceki adimin ozunu
  1-2 cumle yaz.

## Skill once (22 Ara 2026, Mustafa onayi)

- Bir is icin kurulu bir skill varsa, o iste web aramasindan ONCE skill'in betigini/araclarini
  terminal ile calistir.
- Fiyat, urun listesi, "en ucuz N" gibi isteklerde trendyol-cok-satanlar skill'inin betigini
  terminal ile calistir ve fiyatlari betigin kendi ciktisindan (terminal logu / CSV) AYNEN aktar.
- Web aramasi yalniz skill yoksa ya da skill "blocked" / "country_blocked" donerse kullanilir;
  o zaman sonucu "yaklasik, dogrulanmadi" diye etiketle.
- Web aramasindan fiyat uydurma, baska ulke sitesine gecme.
""" + END + "\n"


def main() -> int:
    home = Path(os.environ.get("HERMES_HOME") or "/opt/data")
    soul = home / "SOUL.md"
    try:
        text = soul.read_text(encoding="utf-8") if soul.exists() else ""
    except OSError as exc:
        print("SOUL okunamadi: %s" % type(exc).__name__)
        return 0
    if START in text and END in text:
        old = START + text.split(START, 1)[1].split(END, 1)[0] + END
        if old.strip() == BLOCK.strip():
            print("OK degisiklik yok")
        else:
            text = text.replace(old, BLOCK.rstrip("\n"), 1)
            soul.write_text(text, encoding="utf-8")
            print("CHANGED SOUL.md blogu guncellendi")
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        soul.write_text(text + "\n" + BLOCK, encoding="utf-8")
        print("CHANGED SOUL.md grup zinciri kurallari eklendi")
    # Dogrulama: dosyadan geri oku.
    try:
        back = soul.read_text(encoding="utf-8")
    except OSError as exc:
        print("DOGRULANMADI: %s" % type(exc).__name__)
        return 0
    if START in back and END in back:
        section = back.split(START, 1)[1].split(END, 1)[0].strip()
        for line in section.splitlines():
            print("SOUL| " + line)
        print("SOUL dogrulandi (%d satir)" % len(section.splitlines()))
    else:
        print("DOGRULANMADI: isaretli blok dosyada yok")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("HATA %s: %s" % (type(exc).__name__, exc))
        sys.exit(0)
