# fetch_urls.py  (Google + Playwright)
import json, os, datetime, time
from urllib.parse import quote, urlparse, parse_qs, unquote
from playwright.async_api import async_playwright

# ---- Config ----
with open("config.json","r",encoding="utf-8") as f:
    CFG = json.load(f)
QUERIES = CFG.get("queries", [])
MAX_PER_QUERY = int(CFG.get("max_per_query", 40))
OUT_DIR = "data"; os.makedirs(OUT_DIR, exist_ok=True)

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

def is_tiktok_video(url: str) -> bool:
    return ("tiktok.com" in url) and ("/video/" in url)

def decode_google_href(href: str) -> str | None:
    # Google suele dar /url?q=<destino> o /url?url=<destino>
    if href.startswith("/url?"):
        qs = parse_qs(urlparse(href).query)
        real = qs.get("q", [None])[0] or qs.get("url", [None])[0]
        return unquote(real) if real else None
    # A veces viene directo
    if href.startswith("https://") or href.startswith("http://"):
        return href
    return None

async def accept_cookies_google(page):
    for sel in [
        "button:has-text('Aceptar todo')",
        "button:has-text('Estoy de acuerdo')",
        "button:has-text('Accept all')",
        "button:has-text('I agree')",
    ]:
        try:
            b = await page.query_selector(sel)
            if b:
                await b.click(); 
                await page.wait_for_timeout(400)
                break
        except: 
            pass

async def search_one(page, query: str, limit: int):
    q = quote(f'site:tiktok.com "/video/" {query}')
    url = f"https://www.google.com/search?hl=es&gl=pe&q={q}"
    print(f"🔎 Buscando: {query} -> {url}")
    await page.goto(url, wait_until="domcontentloaded", timeout=90000)
    await accept_cookies_google(page)
    results, seen = [], set()

    # Recolecta mientras hace scroll
    for _ in range(25):  # ~25 scrolls
        anchors = await page.query_selector_all("a[href]")
        added = 0
        for a in anchors:
            href = await a.get_attribute("href") or ""
            real = decode_google_href(href)
            if not real:
                continue
            if is_tiktok_video(real):
                # normaliza: sin query ni anchors
                real = real.split("?")[0].split("#")[0]
                if real not in seen:
                    seen.add(real)
                    results.append(real)
                    print(f"✅ {real}")
                    added += 1
                    if len(results) >= limit:
                        return results
        # scroll y espera para cargar más resultados
        await page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
        await page.wait_for_timeout(1200)
        # si no se agregó nada por varias vueltas, igual seguimos 1–2 veces
    return results[:limit]

async def main():
    async with async_playwright() as p:
        # WebKit va bien en macOS; si ves poco, cambia a firefox o chromium
        browser = await p.webkit.launch(headless=False, slow_mo=120)
        ctx = await browser.new_context(
            user_agent=MOBILE_UA,
            viewport={"width": 430, "height": 860},
            locale="es-PE",
        )
        page = await ctx.new_page()

        all_rows = []
        for q in QUERIES:
            links = await search_one(page, q, MAX_PER_QUERY)
            all_rows.extend({"query": q, "url": u} for u in links)
            time.sleep(0.5)

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = os.path.join(OUT_DIR, f"tiktok_urls_{ts}.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(all_rows, f, ensure_ascii=False, indent=2)
        print(f"\n📁 Guardado: {out} ({len(all_rows)} enlaces totales)")

        await ctx.close(); await browser.close()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
