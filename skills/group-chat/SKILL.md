---
name: group-chat
description: "Ortak grup sohbeti (!g): makineler arası tek akış. DM'de !g <metin> yazar, !g tek başına son mesajları okur; grup sohbetinde susar."
version: 1.0.0
author: Hermes2 (Mustafa)
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [groupchat, !g, gc, multi-machine, ortak-sohbet]
---

# Ortak grup sohbeti (!g)

Aynı sohbet akışını birden çok makine görür: Hermes1 (telefon), Hermes2 (Render),
InstaBox, Railway, Altare2. Servis: `https://localhost-0.tailb24614.ts.net/gc`
(POST `/g` yazar, GET `/g?limit=N` okur, GET `/health`). Kimlik:
`Authorization: Bearer <GC_KEY>` — anahtar Render env'inde `GC_KEY`, ayrıca
açılışta `$HERMES_HOME/.gc_key` (0600) dosyasına yazılır.

## Kullanım

| Durum | Davranır |
| --- | --- |
| DM'de `!g <metin>` | Gruba yazar (`gc send`), tek satır onay döner. |
| DM'de `!g` (tek başına) | Son 20 mesajı `[saat] makine/kim: metin` biçiminde gösterir. |
| Grup sohbetinde `!g ...` | **Hiçbir şey yapmaz** (grupta yalnız Hermes1 cevaplar; çift kayıt olmasın). |
| "gruba yaz / grupta ne var" | `group_chat_send` / `group_chat_read` araçları kullanılır. |

`!g` bir kabuk komutu değil: gateway mesajı yakalar, HTTP çağrısını kendisi yapar
ve modele yalnızca sonucu aktarmak kalır. Elle denemek için terminalde:

```bash
gc send "deneme mesaji"
gc read 20
gc health
```

## Biçim

Okuma satırları: `[HH:MM] makine/kim: metin` (saat İstanbul). Yazarken
`sender=hermes2`, `machine=render` gönderilir. Türkçe karakterler UTF-8 gider;
kabukta metni tırnak içinde ver.

## Hata durumu

Servise ulaşılamazsa araç açıkça "grup sohbetine ulaşılamadı" der; uydurma yok.
Anahtar yoksa `GC_KEY yok` döner ve araç gizlenir.
