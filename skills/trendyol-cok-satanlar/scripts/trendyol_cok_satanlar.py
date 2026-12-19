#!/usr/bin/env python3
"""Trendyol 'En Cok Satanlar' (cok-satanlar) kazima betigi.

E2B kum havuzunda Chromium/Playwright ile calisir; CSV (UTF-8 BOM) + tam sayfa PNG
uretir ve cihaza indirir. Telefonda tarayici calistirmaz.

Kullanim:
    python3 ~/.hermes/skills/trendyol-cok-satanlar/scripts/trendyol_cok_satanlar.py [--limit 60]
Cikti:
    ~/trendyol-cok-satanlar.csv
    ~/trendyol-cok-satanlar.png
    ~/trendyol-cok-satanlar.log

URL ve seciciler tek yerden ayarlanir: asagidaki CONFIG blogu veya ortam degiskenleri
(TRENDYOL_URL, TRENDYOL_CARD_SEL, TRENDYOL_BADGE_SEL, TRENDYOL_TITLE_SEL, ...).
"""
import argparse, csv, io, json, os, sys, time

CONFIG = {
    "url": os.environ.get("TRENDYOL_URL", "https://www.trendyol.com/cok-satanlar"),
    "card_sel": os.environ.get("TRENDYOL_CARD_SEL", "div.product-card-wrapper"),
    "badge_sel": os.environ.get("TRENDYOL_BADGE_SEL", ".ranks-badge-number"),
    "link_sel": os.environ.get("TRENDYOL_LINK_SEL", "a.product-card-link"),
    "title_sel": os.environ.get("TRENDYOL_TITLE_SEL", ".product-title"),
    "brand_sel": os.environ.get("TRENDYOL_BRAND_SEL", ".product-brand-name"),
    "name_sel": os.environ.get("TRENDYOL_NAME_SEL", ".product-name"),
    "price_sel": os.environ.get("TRENDYOL_PRICE_SEL", ".current-price__current"),
    "old_price_sel": os.environ.get("TRENDYOL_OLD_PRICE_SEL", ".current-price__old"),
    "plus_sel": os.environ.get("TRENDYOL_PLUS_SEL", ".ty-plus-price-value, .ty-plus-discounted-price"),
    "block_fonts": os.environ.get("TRENDYOL_BLOCK_FONTS", "0") == "1",
    "grid_wait_ms": int(os.environ.get("TRENDYOL_GRID_WAIT_MS", "45000")),
    "template": os.environ.get("TRENDYOL_TEMPLATE", "desktop"),
}

KEY_FILE = os.path.expanduser("~/.config/e2b/api_key")
HOME = os.path.expanduser("~")
OUT_CSV = os.path.join(HOME, "trendyol-cok-satanlar.csv")
OUT_PNG = os.path.join(HOME, "trendyol-cok-satanlar.png")
OUT_LOG = os.path.join(HOME, "trendyol-cok-satanlar.log")

_log_lines = []
def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    _log_lines.append(line)
    print(line, flush=True)

EXTRACT_JS = r"""
(cfg) => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const badges = [...document.querySelectorAll(cfg.badge_sel)];
  const out = [];
  const seen = new Set();
  for (const b of badges) {
    const rank = parseInt(clean(b.textContent).replace(/[^0-9]/g, ''), 10);
    if (!rank || seen.has(rank)) continue;
    let card = b.closest(cfg.card_sel);
    let hops = 0;
    while (card && !card.querySelector(cfg.link_sel + ', a[href*="-p-"]') && hops < 7) {
      card = card.parentElement; hops++;
    }
    if (!card) card = b.parentElement;
    const linkEl = card.querySelector(cfg.link_sel) || card.querySelector('a[href*="-p-"]');
    const brand = clean((card.querySelector(cfg.brand_sel) || {}).textContent);
    const name = clean((card.querySelector(cfg.name_sel) || {}).textContent);
    const title = clean((card.querySelector(cfg.title_sel) || {}).textContent);
    const price = clean((card.querySelector(cfg.price_sel) || {}).textContent);
    const oldPrice = clean((card.querySelector(cfg.old_price_sel) || {}).textContent);
    const plus = clean((card.querySelector(cfg.plus_sel) || {}).textContent);
    let href = linkEl ? linkEl.href : '';
    if (!href) { const a = card.closest('a[href]'); if (a) href = a.href; }
    out.push({rank: rank, brand: brand, name: name, title: title,
              price: price, oldPrice: oldPrice, plus: plus, href: href});
    seen.add(rank);
  }
  out.sort((a, b) => a.rank - b.rank);
  const diag = {
    url: location.href, title: document.title,
    badges: badges.length,
    cards: document.querySelectorAll(cfg.card_sel).length,
    productLinks: document.querySelectorAll('a[href*="-p-"]').length,
    bodyLen: document.body ? document.body.innerText.length : 0,
    bodyHead: document.body ? document.body.innerText.slice(0, 600) : ''
  };
  return {count: out.length, items: out, diag: diag};
}
"""

SELECT_TR_JS = r"""
() => {
  const out = {};
  const sel = document.querySelector('select[data-testid="country-select"]') || document.querySelector('#country-select');
  out.hasSelect = !!sel;
  if (sel) {
    const opt = [...sel.options].find(o => /t[üu]rkiye/i.test(o.textContent || o.value || ''));
    if (opt) { sel.value = opt.value; sel.dispatchEvent(new Event('change', {bubbles: true})); out.selected = opt.value; }
  }
  const tr = document.querySelector('[data-countrycode="TR"]');
  if (tr) { try { tr.click(); out.clickedTR = true; } catch (e) {} }
  const btn = document.querySelector('[data-testid="country-select-btn-desktop"]')
           || [...document.querySelectorAll('button')].find(b => /devam|continue|kaydet|save/i.test(b.textContent || ''));
  if (btn) { try { btn.click(); out.clickedBtn = true; } catch (e) {} }
  return out;
}
"""

COOKIE_JS = r"""
() => {
  const sels = ['#onetrust-accept-btn-handler', '[data-testid="cookie-accept"]', '[data-testid="accept-all"]'];
  for (const s of sels) { const el = document.querySelector(s); if (el) { el.click(); return s; } }
  const btn = [...document.querySelectorAll('button')].find(b => /^(kabul|accept|tümünü kabul|tumunu kabul|kabul et)/i.test((b.textContent || '').trim()));
  if (btn) { btn.click(); return 'text'; }
  return null;
}
"""

SCROLL_JS = "() => { window.scrollBy(0, 1500); return window.scrollY; }"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    args = ap.parse_args()

    if os.environ.get("E2B_API_KEY"):
        log("e2b anahtari: E2B_API_KEY ortam degiskeni")
        try:
            os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
            fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(os.environ["E2B_API_KEY"].strip())
            log("e2b anahtar dosyasi hazir: %s" % KEY_FILE)
        except Exception as e:
            log("UYARI: anahtar dosyasi yazilamadi: %s" % str(e)[:120])
    elif os.path.exists(KEY_FILE):
        os.environ["E2B_API_KEY"] = open(KEY_FILE, encoding="utf-8").read().strip()
        log("e2b anahtari: %s" % KEY_FILE)
    else:
        log("HATA: e2b anahtari yok (E2B_API_KEY ya da %s)" % KEY_FILE)
        return 2
    from e2b import Sandbox

    log("URL: %s" % CONFIG["url"])
    log("sandbox aciliyor (template=%s)" % CONFIG["template"])
    sbx = Sandbox(template=CONFIG["template"], timeout=900)
    log("sandbox: %s" % sbx.sandbox_id)
    ok = False
    try:
        def run(cmd, timeout=300, tail=1200):
            log("$ " + cmd[:160])
            try:
                r = sbx.commands.run(cmd, timeout=timeout)
            except Exception as e:
                log("KOMUT HATA: %s" % str(e)[:600])
                return None
            if r.stdout:
                print(r.stdout[-tail:], flush=True)
            if r.stderr:
                print("[stderr] " + r.stderr[-tail:], flush=True)
            log("exit=%s" % r.exit_code)
            return r

        has_chrome = run("command -v chromium || command -v chromium-browser || command -v google-chrome || true", 30, tail=300)
        if not (has_chrome and (has_chrome.stdout or "").strip()):
            run("sudo -n apt-get update -qq", 300)
            run("sudo -n apt-get install -y -qq chromium", 420)
        run("sudo -n sysctl -w vm.overcommit_memory=1 || true", 30)
        venv = run("python3 -m venv /tmp/pwv && /tmp/pwv/bin/pip -q install --upgrade pip >/dev/null 2>&1 && /tmp/pwv/bin/pip -q install playwright && /tmp/pwv/bin/python -c 'import playwright; print(\"PW_OK\")'", 600, tail=800)
        use_venv = bool(venv and venv.exit_code == 0)
        if not use_venv:
            run("python3 -m pip install -q --user playwright || sudo -n python3 -m pip install -q --break-system-packages playwright || true", 600)

        sbx.files.write("/tmp/ty.py", open(os.path.abspath(__file__), encoding="utf-8").read())
        sbx.files.write("/tmp/ty.cfg", json.dumps(CONFIG))
        py = "/tmp/pwv/bin/python" if use_venv else "python3"
        run("cd /tmp && timeout -k 5 420 %s /tmp/ty.py --remote --limit %d > /tmp/ty.log 2>&1; echo rc=$?; tail -60 /tmp/ty.log" % (py, args.limit), 470, tail=6000)

        got = {}
        for remote, local in [("/tmp/ty.csv", OUT_CSV), ("/tmp/ty.png", OUT_PNG), ("/tmp/ty.log", OUT_LOG)]:
            try:
                try:
                    data = sbx.files.read(remote, format="bytes")
                except TypeError:
                    data = sbx.files.read(remote)
                if isinstance(data, str):
                    data = data.encode("utf-8")
                with open(local, "wb") as f:
                    f.write(data)
                got[os.path.basename(local)] = len(data)
                log("KAYIT: %s (%d bayt)" % (local, len(data)))
            except Exception as e:
                log("YOK: %s (%s)" % (remote, str(e)[:120]))
        ok = bool(got.get("trendyol-cok-satanlar.csv")) and bool(got.get("trendyol-cok-satanlar.png"))
    finally:
        try:
            sbx.kill()
            log("sandbox kapatildi")
        except Exception as e:
            log("KAPATMA HATA: %s" % e)
        try:
            with open(OUT_LOG, "a", encoding="utf-8") as f:
                f.write("\n".join(_log_lines) + "\n")
        except Exception:
            pass
    return 0 if ok else 1


def remote_main(limit):
    from playwright.sync_api import sync_playwright
    cfg = CONFIG
    try:
        cfg = json.load(open("/tmp/ty.cfg", encoding="utf-8"))
    except Exception:
        pass
    t0 = time.time()
    rows = []
    csv_path, png_path = "/tmp/ty.csv", "/tmp/ty.png"

    def ev(page, js, arg=None, default=None):
        try:
            return page.evaluate(js, arg) if arg is not None else page.evaluate(js)
        except Exception as e:
            print("[remote] evaluate hata: %s" % str(e)[:160], flush=True)
            return default

    def maybe_block_font(route):
        try:
            if cfg.get("block_fonts") and route.request.resource_type == "font":
                return route.abort()
        except Exception:
            pass
        return route.continue_()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=(os.environ.get("TY_CHROME") or next((p for p in ["/usr/bin/chromium","/usr/bin/chromium-browser","/usr/bin/google-chrome","/usr/bin/google-chrome-stable"] if os.path.exists(p)), "/usr/bin/chromium")),
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
                  "--disable-extensions", "--window-size=1366,900",
                  "--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(viewport={"width": 1366, "height": 900},
                                  locale="tr-TR", timezone_id="Europe/Istanbul",
                                  user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                                              "Chrome/156.0.0.0 Safari/537.36"))
        if cfg.get("block_fonts"):
            ctx.route("**/*", maybe_block_font)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.set_default_navigation_timeout(60000)

        print("[remote] aciliyor: %s" % cfg["url"], flush=True)
        try:
            page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print("[remote] goto hata: %s" % str(e)[:200], flush=True)
        page.wait_for_timeout(3000)
        print("[remote] url=%s title=%s" % (page.url, page.title()), flush=True)

        if "select-country" in page.url:
            print("[remote] ulke secimi: %s" % ev(page, SELECT_TR_JS, default={}), flush=True)
            try:
                page.click('[data-testid="country-select-btn-desktop"]', timeout=8000)
            except Exception as e:
                print("[remote] buton tik hata: %s" % str(e)[:120], flush=True)
            page.wait_for_timeout(5000)
            if "select-country" in page.url:
                try:
                    page.get_by_text("Türkiye", exact=True).first.click(timeout=8000)
                    page.wait_for_timeout(2500)
                    for lbl in ("Devam", "Devam Et", "Continue", "Kaydet", "Onayla"):
                        try:
                            page.get_by_role("button", name=lbl, exact=False).first.click(timeout=3000)
                            page.wait_for_timeout(3000)
                            break
                        except Exception:
                            continue
                except Exception as e:
                    print("[remote] TR metin tik hata: %s" % str(e)[:120], flush=True)
            if "select-country" in page.url:
                try:
                    ctx.add_cookies([
                        {"name": "countryCode", "value": "TR", "domain": ".trendyol.com", "path": "/"},
                        {"name": "language", "value": "tr", "domain": ".trendyol.com", "path": "/"},
                        {"name": "platform", "value": "web", "domain": ".trendyol.com", "path": "/"},
                        {"name": "storefrontId", "value": "1", "domain": ".trendyol.com", "path": "/"},
                    ])
                except Exception as e:
                    print("[remote] cerez yazma hata: %s" % str(e)[:120], flush=True)
                try:
                    page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
                except Exception as e:
                    print("[remote] goto2 hata: %s" % str(e)[:150], flush=True)
                page.wait_for_timeout(3000)
        print("[remote] ulke sonrasi url=%s" % page.url, flush=True)

        print("[remote] cerez: %s" % ev(page, COOKIE_JS), flush=True)
        page.wait_for_timeout(2000)

        try:
            page.wait_for_selector(cfg["card_sel"], timeout=cfg.get("grid_wait_ms", 45000))
            print("[remote] grid geldi: %s" % cfg["card_sel"], flush=True)
        except Exception as e:
            print("[remote] grid bekleme hata: %s" % str(e)[:150], flush=True)

        last = -1
        for i in range(16):
            if time.time() - t0 > 330:
                print("[remote] sure butcesi doldu, kaydirma kesildi", flush=True)
                break
            ev(page, SCROLL_JS)
            page.wait_for_timeout(900)
            n = ev(page, "() => document.querySelectorAll('.ranks-badge-number').length", default=-1)
            cards = ev(page, "(sel) => document.querySelectorAll(sel).length", cfg["card_sel"], -1)
            print("[remote] kaydirma %d: rozet=%s kart=%s" % (i + 1, n, cards), flush=True)
            if n and n == last and i > 2:
                break
            last = n

        data = ev(page, EXTRACT_JS, cfg, {}) or {}
        diag = data.get("diag") or {}
        items = data.get("items") or []
        print("[remote] SONUC kart=%s diag=%s" % (len(items), {k: v for k, v in diag.items() if k != 'bodyHead'}), flush=True)
        if diag.get("bodyHead"):
            print("[remote] GOVDE: " + diag["bodyHead"][:400].replace("\n", " / "), flush=True)

        for it in items[:limit]:
            plus = (it.get("plus") or "").strip()
            price = (it.get("price") or "").strip()
            if not price and plus:
                price = plus          # Plus kartlarinda normal fiyat yok, Plus fiyati yazilir
            note = ("Plus: " + plus) if plus else ""
            rows.append([it["rank"], it.get("name") or it.get("title") or "",
                         it.get("brand") or "", price,
                         it.get("oldPrice") or "", note, it.get("href") or ""])
        empty_price = sum(1 for r in rows if not str(r[3]).strip())
        print("[remote] BOS_FIYAT=%d / %d" % (empty_price, len(rows)), flush=True)
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["Sira", "Urun", "Marka", "Fiyat", "Eski/Liste Fiyat", "Fiyat Notu", "Link"])
        w.writerows(rows)
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(buf.getvalue())
        print("[remote] CSV satir=%d" % len(rows), flush=True)
        for r in rows[:20]:
            print("  %s | %s | %s | %s" % (r[0], (r[2] + " " + r[1])[:60], r[3], r[4]), flush=True)

        try:
            page.screenshot(path=png_path, full_page=True, timeout=60000)
            print("[remote] PNG tam sayfa", flush=True)
        except Exception as e:
            print("[remote] PNG tam sayfa hata: %s" % str(e)[:150], flush=True)
            try:
                page.screenshot(path=png_path, timeout=45000)
                print("[remote] PNG gorunum", flush=True)
            except Exception as e2:
                print("[remote] PNG hata: %s" % str(e2)[:150], flush=True)
        browser.close()
    print("[remote] bitti: kart=%d sure=%.0fs" % (len(rows), time.time() - t0), flush=True)
    return 0 if rows else 1


if __name__ == "__main__":
    if "--remote" in sys.argv:
        argv = sys.argv[sys.argv.index("--remote") + 1:]
        lim = 60
        if "--limit" in argv:
            lim = int(argv[argv.index("--limit") + 1])
        sys.exit(remote_main(lim))
    sys.exit(main())
