Scripts para recolectar URLs de TikTok y enriquecerlas con metadatos y métricas.
python3 scripts/fetch_urls.py
python3 scripts/enrich_oembed.py 
python3 scripts/enrich_full.py  
El CSV principal se guarda en `results/tiktok_enriched_full.csv`.
> Edita `config.json` con tus queries. No se versiona; usa `config.example.json` como referencia.
