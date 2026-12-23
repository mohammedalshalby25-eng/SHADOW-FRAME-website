import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_URL = "https://api.themoviedb.org/3"
POSTER_BASE = "https://image.tmdb.org/t/p/w500"
BACKDROP_BASE = "https://image.tmdb.org/t/p/w1280"
OUTPUT_PATH = os.path.join("data", "tmdb.json")
ITEMS_LIMIT = 20


def clean_str(value):
    return str(value).strip() if value is not None else ""


def build_image_url(path, base_url):
    cleaned = clean_str(path)
    if not cleaned or not cleaned.startswith("/"):
        return ""
    return f"{base_url}{cleaned}"


def fetch_tmdb(api_key, endpoint, lang="en-US", page=1, retries=3):
    params = urllib.parse.urlencode({
        "api_key": api_key,
        "language": lang,
        "page": page,
    })
    url = f"{BASE_URL}{endpoint}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "ShadowFrameSync/1.0"})

    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            exc.close()
            if status in (429, 500, 502, 503, 504) and attempt < retries:
                wait = int(retry_after) if isinstance(retry_after, str) and retry_after.isdigit() else (2 ** attempt)
                print(
                    f"TMDB HTTP {status} on {endpoint} ({lang}, p{page}), retrying in {wait}s...",
                    file=sys.stderr,
                )
                time.sleep(min(wait, 30))
                continue
            raise RuntimeError(f"TMDB HTTP {status} on {endpoint} ({lang}, page={page})") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt < retries:
                wait = 2 ** attempt
                print(
                    f"TMDB error on {endpoint} ({lang}, p{page}): {type(exc).__name__}, retrying in {wait}s...",
                    file=sys.stderr,
                )
                time.sleep(wait)
                continue
            raise RuntimeError(
                f"TMDB request failed on {endpoint} ({lang}, page={page}): {type(exc).__name__}"
            ) from None


def merge_bilingual(en_items, ar_items, media_type, limit=ITEMS_LIMIT):
    ar_map = {
        item["id"]: item
        for item in ar_items
        if isinstance(item, dict) and item.get("id") is not None
    }
    results = []
    seen_ids = set()

    for item in en_items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if item_id is None or item_id in seen_ids or item.get("adult"):
            continue
        seen_ids.add(item_id)

        ar_item = ar_map.get(item_id, {})
        title_en = clean_str(item.get("title") or item.get("name"))
        title_ar = clean_str(ar_item.get("title") or ar_item.get("name")) or title_en
        overview_en = clean_str(item.get("overview"))
        overview_ar = clean_str(ar_item.get("overview")) or overview_en

        poster = item.get("poster_path") or ar_item.get("poster_path")
        backdrop = item.get("backdrop_path") or ar_item.get("backdrop_path")

        try:
            rating = round(float(item.get("vote_average") or 0), 1)
        except (TypeError, ValueError):
            rating = 0.0

        try:
            votes = int(item.get("vote_count") or 0)
        except (TypeError, ValueError):
            votes = 0

        raw_genres = item.get("genre_ids")
        genre_ids = (
            [g for g in raw_genres if isinstance(g, int) and not isinstance(g, bool)]
            if isinstance(raw_genres, list)
            else []
        )

        results.append({
            "id": item_id,
            "type": media_type,
            "title_en": title_en or title_ar or "Untitled",
            "title_ar": title_ar or title_en or "بدون عنوان",
            "overview_en": overview_en,
            "overview_ar": overview_ar,
            "rating": rating,
            "votes": votes,
            "release_date": clean_str(item.get("release_date") or item.get("first_air_date")),
            "original_language": clean_str(item.get("original_language")),
            "genre_ids": genre_ids,
            "poster": build_image_url(poster, POSTER_BASE),
            "backdrop": build_image_url(backdrop, BACKDROP_BASE),
        })

        if len(results) >= limit:
            break

    return results


def load_existing_catalog(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Warning: could not read existing {path}: {exc}", file=sys.stderr)
    return None


def main():
    api_key = os.environ.get("TMDB_API_KEY", "").strip()
    if not api_key:
        raise ValueError("TMDB_API_KEY environment variable is missing!")

    movies_en = fetch_tmdb(api_key, "/trending/movie/week", "en-US").get("results", [])
    movies_ar = fetch_tmdb(api_key, "/trending/movie/week", "ar-SA").get("results", [])

    series_en = fetch_tmdb(api_key, "/trending/tv/week", "en-US").get("results", [])
    series_ar = fetch_tmdb(api_key, "/trending/tv/week", "ar-SA").get("results", [])

    movies = merge_bilingual(movies_en, movies_ar, "movie")
    series = merge_bilingual(series_en, series_ar, "series")

    if not movies or not series:
        raise RuntimeError(
            f"Received incomplete TMDB data (movies={len(movies)}, series={len(series)}); aborting overwrite."
        )

    existing = load_existing_catalog(OUTPUT_PATH)
    if existing and existing.get("movies") == movies and existing.get("series") == series:
        print("No changes in TMDB catalog data, keeping existing data/tmdb.json.")
        return

    catalog = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "movies": movies,
        "series": series,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    tmp_path = f"{OUTPUT_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp_path, OUTPUT_PATH)

    print(f"Synced {len(movies)} movies and {len(series)} series.")


if __name__ == "__main__":
    main()
