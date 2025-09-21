# scripts/enrich_oembed.py
import os, json, glob, time
import pandas as pd
import requests
from urllib.parse import quote
from typing import List, Dict

IN_FILES = sorted(glob.glob("data/tiktok_urls_*.json"))
OUT_CSV  = "results/tiktok_enriched.csv"
os.makedirs("results", exist_ok=True)

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/605.1.15 "
                  "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
}
OEMBED = "https://www.tiktok.com/oembed?url={url}"

def normalize(u: str) -> str:
    return u.split("?")[0].split("#")[0]

def load_urls() -> List[Dict[str, str]]:
    """Lee todos los JSON en data/, normaliza y deduplica URLs."""
    rows = []
    for path in IN_FILES:
        with open(path, "r", encoding="utf-8") as f:
            for it in json.load(f):
                if isinstance(it, dict) and "url" in it:
                    rows.append({
                        "query": it.get("query"),
                        "url": normalize(it["url"]),
                    })
    seen, out = set(), []
    for r in rows:
        if r["url"] not in seen:
            seen.add(r["url"]); out.append(r)
    return out

def fetch_oembed(url: str, tries: int = 2) -> dict:
    """Llama al oEmbed con pequeños reintentos."""
    last_err = None
    for _ in range(tries):
        try:
            r = requests.get(
                OEMBED.format(url=quote(url, safe=":/?=&")),
                headers=UA, timeout=25
            )
            if r.status_code == 200:
                return r.json()
            last_err = f"HTTP {r.status_code}"
        except Exception as e:
            last_err = str(e)
        time.sleep(0.5)
    raise RuntimeError(last_err or "unknown error")

def main():
    rows = load_urls()
    if not rows:
        print("⚠️ No hay URLs. Corre primero fetch_urls.py")
        return

    enriched = []
    for i, r in enumerate(rows, 1):
        url = r["url"]
        try:
            data = fetch_oembed(url)
            rec = {
                "query": r["query"],
                "url": url,
                "author_name": data.get("author_name"),
                "author_url": data.get("author_url"),
                "title": data.get("title"),
                "thumbnail_url": data.get("thumbnail_url"),
            }
            # username desde author_url o desde la URL del video
            au = rec.get("author_url") or ""
            if au:
                rec["username"] = au.rstrip("/").split("/")[-1]
            if not rec.get("username"):
                # fallback: parsear de la URL del video
                try:
                    rec["username"] = "@" + url.split("tiktok.com/@",1)[1].split("/",1)[0]
                except Exception:
                    rec["username"] = None

            enriched.append(rec)
            print(f"[{i}/{len(rows)}] ✅ {url}")
        except Exception as e:
            print(f"[{i}/{len(rows)}] ⚠️ {url} -> {e}")
        time.sleep(0.3)  # cuida el rate

    if enriched:
        df = pd.DataFrame(enriched)
        df.to_csv(OUT_CSV, index=False)
        print(f"\n✅ Guardado {OUT_CSV} ({len(df)} filas)")
        print(df.head(8))
    else:
        print("⚠️ No se pudo enriquecer ningún enlace.")

if __name__ == "__main__":
    main()
