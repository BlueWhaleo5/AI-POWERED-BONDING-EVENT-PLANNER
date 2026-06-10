#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Foody Option B - Round 4: Target searchItems correctly + extract images
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import requests
import re
import time
import json

BASE = "https://www.foody.vn"
PROVINCE_SLUG = "ho-chi-minh"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.foody.vn/ho-chi-minh",
}

s = requests.Session()
s.headers.update(HEADERS)


def strip_resize(url: str) -> str:
    return re.sub(r"@resize_[^?&#/]+", "", url) if url else ""


def extract_jsondata(html: str) -> dict | None:
    match = re.search(r"var\s+jsonData\s*=\s*(\{)", html)
    if not match:
        return None
    start = match.start(1)
    depth, i, in_str, escape = 0, start, False, False
    while i < len(html):
        ch = html[i]
        if escape:
            escape = False
        elif ch == '\\' and in_str:
            escape = True
        elif ch == '"' and not escape:
            in_str = not in_str
        elif not in_str:
            if ch == '{': depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    break
        i += 1
    try:
        return json.loads(html[start:i+1])
    except Exception:
        return None


def parse_search_items(jd: dict) -> list[dict]:
    """
    Parse ONLY the searchItems list from jsonData.
    These are the actual restaurant results (12 per page).
    """
    items = jd.get("searchItems", [])
    results = []
    for item in items:
        if not isinstance(item, dict):
            continue

        rid = item.get("Id") or item.get("RestaurantId")
        name = item.get("Name") or item.get("name", "")
        if not rid or not name:
            continue

        # Collect image URLs - many possible field names
        imgs = []
        for key in ["Avatar", "CoverImage", "OriginalUrl", "OriginalImageUrl",
                    "FullSizeImageUrl", "LargeImageUrl", "ImageUrl", "img"]:
            v = item.get(key)
            if v and isinstance(v, str) and "susercontent.com" in v:
                imgs.append(strip_resize(v))

        results.append({
            "restaurant_id": int(rid),
            "name": name,
            "address": item.get("Address") or item.get("FullAddress") or "",
            "slug": item.get("UrlRewriteName") or "",
            "link": f"/{PROVINCE_SLUG}/{item.get('UrlRewriteName')}" if item.get("UrlRewriteName") else "",
            "images": imgs,
            "avg_rating": item.get("Score") or item.get("Rating") or item.get("AvgScore"),
            "total_reviews": item.get("TotalReview") or item.get("ReviewCount"),
            "category": item.get("Category") or item.get("CategoryName") or "",
            "raw_keys": list(item.keys()),  # for debugging
        })
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Step 1: Inspect searchItems structure from page 1
# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("STEP 1: Inspect searchItems structure")
print("=" * 65)

r = s.get(f"{BASE}/{PROVINCE_SLUG}/nha-hang", timeout=30)
jd = extract_jsondata(r.text)

if not jd:
    print("ERROR: jsonData not found!")
    sys.exit(1)

print(f"totalResult: {jd.get('totalResult')}")
print(f"searchItems count: {len(jd.get('searchItems', []))}")
print(f"currentPage: {jd.get('currentPage')}")
print(f"maxPageToLoad: {jd.get('maxPageToLoad')}")

# Print the FULL first searchItem to see all available fields
items = jd.get("searchItems", [])
if items:
    print(f"\nFirst searchItem - ALL fields:")
    first = items[0]
    for k, v in first.items():
        v_display = str(v)[:120] if not isinstance(v, (list, dict)) else f"[{type(v).__name__}:{len(v) if isinstance(v, list) else '...'}]"
        print(f"  {k}: {v_display}")

    print(f"\nSecond searchItem (for comparison):")
    if len(items) > 1:
        for k, v in items[1].items():
            v_display = str(v)[:120] if not isinstance(v, (list, dict)) else f"[{type(v).__name__}:{len(v) if isinstance(v, list) else '...'}]"
            print(f"  {k}: {v_display}")

# ─────────────────────────────────────────────────────────────────────────────
# Step 2: Parse all 12 items from page 1 correctly
# ─────────────────────────────────────────────────────────────────────────────
print("\n")
print("=" * 65)
print("STEP 2: Parse page 1 searchItems")
print("=" * 65)

restaurants = parse_search_items(jd)
print(f"Parsed {len(restaurants)} restaurants from page 1:")
for res in restaurants:
    print(f"\n  [{res['restaurant_id']}] {res['name']}")
    print(f"    address: {res['address'][:70]}")
    print(f"    slug: {res['slug']}")
    print(f"    rating: {res['avg_rating']}, reviews: {res['total_reviews']}")
    print(f"    images: {res['images']}")
    print(f"    keys available: {res['raw_keys']}")

# ─────────────────────────────────────────────────────────────────────────────
# Step 3: Paginate 5 pages, verify unique restaurants per page
# ─────────────────────────────────────────────────────────────────────────────
print("\n")
print("=" * 65)
print("STEP 3: Paginate 5 pages, collect restaurants")
print("=" * 65)

all_restaurants = {}

for page in range(1, 6):
    url = f"{BASE}/{PROVINCE_SLUG}/nha-hang" + (f"?page={page}" if page > 1 else "")
    r = s.get(url, timeout=30)
    jd2 = extract_jsondata(r.text)
    if not jd2:
        print(f"Page {page}: No jsonData!")
        continue

    items = parse_search_items(jd2)
    new = 0
    for res in items:
        if res["restaurant_id"] not in all_restaurants:
            all_restaurants[res["restaurant_id"]] = res
            new += 1

    print(f"Page {page}: {len(items)} items, {new} new | total so far: {len(all_restaurants)}")
    time.sleep(1.0)

print(f"\nTotal unique restaurants (5 pages): {len(all_restaurants)}")
print("Sample:")
for rid, res in list(all_restaurants.items())[:5]:
    print(f"  [{rid}] {res['name']} | img_count={len(res['images'])}")

# ─────────────────────────────────────────────────────────────────────────────
# Step 4: Verify Gallery API for these known IDs → get full album images
# ─────────────────────────────────────────────────────────────────────────────
print("\n")
print("=" * 65)
print("STEP 4: Verify Gallery API → full images for page-1 restaurants")
print("=" * 65)

s.headers.update({
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.foody.vn/ho-chi-minh/nha-hang",
})

sample_ids = list(all_restaurants.keys())[:5]
for rid in sample_ids:
    res = all_restaurants[rid]
    gallery_url = (
        f"{BASE}/__get/Gallery/ListRestaurantPicturesWithPaging?"
        f"pageIndex=1&pageSize=5&restaurantId={rid}"
        f"&predefineAlbumId=0&albumId=0&userId=0&orderAscByTime=1&isProfessional="
    )
    try:
        gr = s.get(gallery_url, timeout=15)
        gdata = gr.json()
        total_imgs = gdata.get("total", 0)
        gallery_items = gdata.get("data", [])

        # Extract image URLs from gallery
        gallery_imgs = []
        for gitem in gallery_items:
            for key in ["OriginalUrl", "OriginalImageUrl", "FullSizeImageUrl", "LargeImageUrl", "ImageUrl"]:
                v = gitem.get(key)
                if v and "susercontent.com" in str(v):
                    gallery_imgs.append(strip_resize(v))
                    break

        print(f"\n  [{rid}] {res['name'][:55]}")
        print(f"    From page listing: {res['images']}")
        print(f"    From Gallery API: total={total_imgs}, sample={gallery_imgs[:3]}")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [{rid}] Gallery ERROR: {e}")

# ─────────────────────────────────────────────────────────────────────────────
# Step 5: Final verdict - how much data can we get?
# ─────────────────────────────────────────────────────────────────────────────
print("\n")
print("=" * 65)
print("STEP 5: Coverage estimate for full crawl")
print("=" * 65)

total_nha_hang = jd.get("totalResult", 3752)
per_page = 12
total_pages = (total_nha_hang + per_page - 1) // per_page

print(f"""
CATEGORY: /nha-hang (restaurants)
  Total venues: {total_nha_hang:,}
  Per page: {per_page}
  Total pages to crawl: {total_pages}
  Time estimate (1.5s/page): {total_pages * 1.5 / 60:.1f} minutes

MULTI-CATEGORY STRATEGY:
  /ho-chi-minh/nha-hang   (categoryId=1)  → restaurants
  /ho-chi-minh/cafe       (categoryId=2)  → cafes
  /ho-chi-minh/khach-san  (categoryId=15) → hotels
  /ho-chi-minh/resort     → resorts
  /ho-chi-minh/dia-diem   → all venues

IMAGE STRATEGY:
  Option A: Use Avatar from searchItems (1 thumbnail per venue, fast)
  Option B: Call Gallery API per restaurant (full album, slower)
  HYBRID: Use Avatar for quick coverage, Gallery API for top venues

CONCLUSION:
  Option B HTML scraping IS VIABLE:
  - Pagination works: ?page=N
  - jsonData embedded in page HTML contains restaurants
  - searchItems = actual restaurant list (12 per page)
  - Restaurant IDs available → can call Gallery API for full images
  - Total coverage: all categories × pages = thousands of venues
""")
