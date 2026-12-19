---
name: trendyol-cok-satanlar
description: Trendyol "En Cok Satanlar" (/cok-satanlar) listesini E2B kum havuzunda Playwright ile kazir; CSV (UTF-8 BOM) + tam sayfa PNG uretir. Trendyol'da en cok satan urun, sirali urun listesi, fiyat listesi istendiginde kullan.
---

# Trendyol En Cok Satanlar

19 Ara 2026'da Hermes1 uzerinde dogrulandi: 60 urun satiri + tam sayfa PNG, tek kosuda ~50 sn.

## Calistirma

```
python3 "$HERMES_HOME/skills/trendyol-cok-satanlar/scripts/trendyol_cok_satanlar.py"
python3 "$HERMES_HOME/skills/trendyol-cok-satanlar/scripts/trendyol_cok_satanlar.py" --limit 20
```

Cikti dosyalari cihazda:
- `~/trendyol-cok-satanlar.csv` (UTF-8 BOM; Sira, Urun, Marka, Fiyat, Eski/Liste Fiyat, Fiyat Notu, Link)
- `~/trendyol-cok-satanlar.png` (tam sayfa ekran goruntusu)
- `~/trendyol-cok-satanlar.log` (adim logu)

Betik e2b anahtarini once `E2B_API_KEY` ortam degiskeninden, yoksa `~/.config/e2b/api_key` dosyasindan okur; is bitince sandbox'i kapatir. Telefonda tarayici calistirmaz.

## Kritik: sandbox template'i

`desktop` template'i kullanilir (8 GB RAM, 8 vCPU, Chromium kurulu). Varsayilan `base` template 473 MB RAM ile Trendyol sayfasini acamiyor (goto 60 sn timeout, sayfa cokuyor). Template adi `TRENDYOL_TEMPLATE` ortam degiskeniyle degistirilebilir; varsayilan `desktop`.

Playwright kum havuzunda venv'e kurulur (`/tmp/pwv`), sistem python'una yazilmaz (izin hatasi verir). Chromium hazirsa apt kurulumu atlanir.

## Sayfa akisi

1. `https://www.trendyol.com/cok-satanlar` ilk istekte `/en/select-country?cb=...` sayfasina atar.
2. Ulke secimi uc kademeli: (a) `select[data-testid="country-select"]` uzerinden Turkiye + `change` olayi, `[data-countrycode="TR"]` tik, `[data-testid="country-select-btn-desktop"]` tik; (b) olmazsa "Türkiye" metnine tik + Devam/Continue butonu; (c) olmazsa `countryCode=TR; language=tr; platform=web; storefrontId=1` cerezleri yazilip URL yeniden acilir.
3. Cerez banner'i kabul edilir (`#onetrust-accept-btn-handler` vb.).
4. `page.wait_for_selector("div.product-card-wrapper", timeout=45000)` ile grid beklenir; sonra sayfa 16 kez asagi kaydirilir (rozet sayisi sabitlenince durur).

## Seciciler

- Sira: `.ranks-badge-number` (1..60; sayfada 80 rozet cikabiliyor, tekiller alinir)
- Kart: `div.product-card-wrapper`, link `a.product-card-link`
- Baslik: `.product-title` (`.product-brand-name` + `.product-name`)
- Fiyat: `.current-price__current`, eski fiyat `.current-price__old`
- Plus: `.ty-plus-price-value` / `.ty-plus-discounted-price`. Plus kartlarinda `.current-price__current` bos gelir; bu durumda Fiyat sutununa Plus fiyati yazilir, Not sutununda "Plus: X" bilgisi kalir (60/60 satir dolu fiyat, 19 Ara 2026 dogrulandi)
- Link: kartin en yakin `a[href]`

Hepsi `CONFIG` blogundan veya `TRENDYOL_*` ortam degiskenlerinden degistirilebilir; URL icin `TRENDYOL_URL`.

## Bilinen tuzaklar

- `base` template ile sayfa acilmaz; `desktop` kullan.
- Ulke secimi yapilmazsa sayfa `/en/select-country` uzerinde kalir, kart 0 cikar.
- Duz HTTP (tarayicisiz) ile urun gelmez: sayfa JS kabugu, icinde `__NEXT_DATA__`/`__SEARCH_APP_INITIAL_STATE__` yok. Trendyol API uclari (apigw.trendyol.com discovery) Cloudflare ile 403 donuyor.
- Tam sayfa PNG buyuk olabilir (8-15 MB).
