import json
import os
import urllib.request
from datetime import datetime, timezone

API_KEY = os.environ.get("TMDB_API_KEY")
if not API_KEY:
    raise ValueError("TMDB_API_KEY environment variable is missing!")

BASE_URL = "https://api.themoviedb.org/3"
IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

def fetch_tmdb(endpoint, lang="en-US"):
    url = f"{BASE_URL}{endpoint}?api_key={API_KEY}&language={lang}"
    req = urllib.request.Request(url, headers={"User-Agent": "ShadowFrameSync/1.0"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

def merge_bilingual(en_items, ar_items, media_type):
    ar_map = {item["id"]: item for item in ar_items}
    results = []
    for item in en_items[:20]:
        item_id = item["id"]
        ar_item = ar_map.get(item_id, {})
        title_en = item.get("title") or item.get("name") or ""
        title_ar = ar_item.get("title") or ar_item.get("name") or title_en
        overview_en = item.get("overview") or ""
        overview_ar = ar_item.get("overview") or overview_en
        poster = item.get("poster_path")
        backdrop = item.get("backdrop_path")

        results.append({
            "id": item_id,
            "type": media_type,
            "title_en": title_en,
            "title_ar": title_ar,
            "overview_en": overview_en,
            "overview_ar": overview_ar,
            "rating": round(float(item.get("vote_average", 0)), 1),
            "votes": item.get("vote_count", 0),
            "release_date": item.get("release_date") or item.get("first_air_date") or "",
            "poster": f"{IMAGE_BASE}{poster}" if poster else "",
            "backdrop": f"{IMAGE_BASE}{backdrop}" if backdrop else ""
        })
    return results

def main():
    movies_en = fetch_tmdb("/trending/movie/week", "en-US").get("results", [])
    movies_ar = fetch_tmdb("/trending/movie/week", "ar-SA").get("results", [])

    series_en = fetch_tmdb("/trending/tv/week", "en-US").get("results", [])
    series_ar = fetch_tmdb("/trending/tv/week", "ar-SA").get("results", [])

    catalog = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "movies": merge_bilingual(movies_en, movies_ar, "movie"),
        "series": merge_bilingual(series_en, series_ar, "series")
    }

    os.makedirs("data", exist_ok=True)
    with open("data/tmdb.json", "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)

    print(f"Synced {len(catalog['movies'])} movies and {len(catalog['series'])} series.")

if __name__ == "__main__":
    main()
