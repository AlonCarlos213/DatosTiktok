# scripts/enrich_full.py  — likes, vistas y comentarios (robusto)
import os, glob, json, re, asyncio
import pandas as pd
import requests
from playwright.async_api import async_playwright

DATA_JSONS = sorted(glob.glob("data/tiktok_urls_*.json"))
OUT_CSV    = "results/tiktok_enriched_full.csv"
os.makedirs("results", exist_ok=True)

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
OEMBED = "https://www.tiktok.com/oembed?url={url}"

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

BATCH_SAVE_EVERY = 15  # guarda cada 15 filas

def load_urls():
    rows = []
    for path in DATA_JSONS:
        with open(path, "r", encoding="utf-8") as f:
            for it in json.load(f):
                if isinstance(it, dict) and "url" in it:
                    rows.append({
                        "query": it.get("query"),
                        "url": it["url"].split("?")[0].split("#")[0]
                    })
    # únicos
    seen, out = set(), []
    for r in rows:
        if r["url"] not in seen:
            seen.add(r["url"]); out.append(r)
    print(f"URLs únicas a enriquecer: {len(out)}")
    return out

def try_oembed(url):
    try:
        r = requests.get(OEMBED.format(url=requests.utils.quote(url, safe=':/?=&')),
                         headers=UA, timeout=25)
        if r.status_code == 200:
            d = r.json()
            return {
                "author_name": d.get("author_name"),
                "author_url": d.get("author_url"),
                "title": d.get("title"),
                "thumbnail_url": d.get("thumbnail_url"),
            }
    except Exception:
        pass
    return None

def parse_state_text(txt):
    if not txt: return None
    try:
        state = json.loads(txt)
    except Exception:
        return None

    # 1) Estructura clásica
    item_mod = state.get("ItemModule") or {}
    if isinstance(item_mod, dict) and item_mod:
        _, v = next(iter(item_mod.items()))
        st = v.get("stats", {})
        return {
            "author_name": v.get("author"),
            "title": v.get("desc"),
            "createTime": v.get("createTime"),
            "diggCount": st.get("diggCount"),
            "commentCount": st.get("commentCount"),
            "shareCount": st.get("shareCount"),
            "playCount": st.get("playCount"),
            "thumbnail_url": (v.get("video") or {}).get("cover"),
        }

    # 2) Universal (fallback amplio)
    out = {}
    def walk(x):
        nonlocal out
        if isinstance(x, dict):
            if "desc" in x and "stats" in x:
                st = x.get("stats", {})
                out = {
                    "author_name": x.get("author") or x.get("nickname"),
                    "title": x.get("desc"),
                    "createTime": x.get("createTime") or x.get("create_time"),
                    "diggCount": st.get("diggCount") or st.get("likes"),
                    "commentCount": st.get("commentCount") or st.get("comments"),
                    "shareCount": st.get("shareCount") or st.get("shares"),
                    "playCount": st.get("playCount") or st.get("views"),
                    "thumbnail_url": (x.get("video") or {}).get("cover") if isinstance(x.get("video"), dict) else None,
                }
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(state)
    return out or None

async def meta_with_playwright(page, url):
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        # cookies
        for sel in [
            "button:has-text('Aceptar todo')","button:has-text('Aceptar')",
            "button:has-text('Allow all')","button:has-text('Accept all')",
            "button[data-e2e='cookie-banner-accept-button']"
        ]:
            try:
                b = await page.query_selector(sel)
                if b: await b.click()
            except: pass
        await page.wait_for_timeout(800)

        el = await page.query_selector("script#SIGI_STATE")
        if el:
            m = parse_state_text(await el.inner_text())
            if m: return m

        el2 = await page.query_selector("script#__UNIVERSAL_DATA_FOR_REHYDRATION__")
        if el2:
            m = parse_state_text(await el2.inner_text())
            if m: return m

        # fallback metatags
        author = await page.get_attribute("meta[property='og:author']", "content")
        title  = await page.get_attribute("meta[property='og:title']", "content")
        thumb  = await page.get_attribute("meta[property='og:image']", "content")
        if author or title:
            return {"author_name": author, "title": title, "thumbnail_url": thumb}
    except Exception:
        pass
    return None

async def main():
    rows = load_urls()
    if not rows:
        print("⚠️ No hay URLs en data/. Corre fetch_urls.py primero.")
        return

    # Reanudar si existe
    done, enriched = set(), []
    if os.path.exists(OUT_CSV):
        old = pd.read_csv(OUT_CSV)
        enriched = old.to_dict("records")
        done = set(old["url"].tolist())
        print(f"Reanudando: ya había {len(done)} URLs procesadas.")

    async with async_playwright() as p:
        # En macOS suele ir mejor Firefox. Puedes probar chromium/webkit si lo prefieres.
        browser = await p.firefox.launch(headless=False, slow_mo=90)
        ctx = await browser.new_context(
            user_agent=MOBILE_UA,
            viewport={"width": 430, "height": 860},
            locale="es-PE",
        )
        page = await ctx.new_page()

        total = len(rows)
        for i, r in enumerate(rows, 1):
            url = r["url"]
            if url in done:
                continue

            meta = try_oembed(url); src = "oembed"
            if not meta:
                meta = await meta_with_playwright(page, url)
                src = "playwright" if meta else "none"

            if meta:
                row = {
                    "query": r["query"], "url": url, "source": src,
                    **{k: meta.get(k) for k in [
                        "author_name","author_url","title","thumbnail_url",
                        "createTime","diggCount","commentCount","shareCount","playCount"
                    ]}
                }
                # username desde author_url o desde la URL del video
                if row.get("author_url"):
                    m = re.search(r"/@([^/]+)/?$", row["author_url"])
                    if m: row["username"] = "@"+m.group(1)
                if not row.get("username"):
                    m = re.search(r"tiktok\.com/@([^/]+)/video", url)
                    if m: row["username"] = "@"+m.group(1)

                enriched.append(row)
                print(f"[{i}/{total}] ✅ {src:10} {url}")
            else:
                print(f"[{i}/{total}] ⚠️ sin datos {url}")

            if i % BATCH_SAVE_EVERY == 0 or i == total:
                df = pd.DataFrame(enriched)
                for c in ["diggCount","commentCount","shareCount","playCount"]:
                    if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
                df.to_csv(OUT_CSV, index=False)
                print(f"   💾 guardado parcial -> {OUT_CSV}")

        await ctx.close(); await browser.close()

    df = pd.read_csv(OUT_CSV)
    print(f"\n✅ Guardado {OUT_CSV} ({len(df)} filas)")
    print(df[['author_name','title','diggCount','commentCount','shareCount','playCount']].head(8))

if __name__ == "__main__":
    asyncio.run(main())
