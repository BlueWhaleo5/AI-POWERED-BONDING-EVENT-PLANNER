#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Foody API Probe - Round 3
Khai thac cac endpoint tim thay trong JS source:
- /directory/suggestlist?limit=100&provinceId=217
- /directory/defaultkeywords?provinceId=217
- /__get/Directory/GetSearchFilter
- /__get/Directory/GetSearchUrl
- /__get/restaurant/GetMoreNearbyResAPI
- /__get/Gallery/GetRestaurantGalleryInfo?restaurantId=X
- /__get/Restaurant/GetSummary
- /__get/Place/HomeListPlace
- /__get/Gallery/HomePhoto
- search.min.js search pattern: provinceId + categoryId + districtId
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import requests
import json
import re
import time

BASE = "https://www.foody.vn"
PROVINCE_ID = 217

s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Referer": "https://www.foody.vn/ho-chi-minh",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
})

def probe(url, label=None):
    label = label or url.replace(BASE, "")
    try:
        r = s.get(url, timeout=15)
        ct = r.headers.get("Content-Type", "")
        body = r.content.decode("utf-8", errors="replace")
        is_json = "json" in ct or body.strip()[:1] in ("{", "[")
        status = "[JSON-OK]" if is_json and r.status_code == 200 else f"[{r.status_code}]"
        print(f"{status} {label}")
        if is_json and r.status_code == 200:
            try:
                data = r.json()
                keys = list(data.keys()) if isinstance(data, dict) else f"list[{len(data)}]"
                print(f"       keys: {keys}")
                return data
            except Exception:
                pass
        else:
            print(f"       body: {body[:250].replace(chr(10),' ')}")
        time.sleep(0.5)
    except Exception as e:
        print(f"[ERR]  {label}: {e}")
    return None

# ─────────────────────────────────────────────────────────────────────────────
# ROUND 3A: Endpoints discovered in JS source
# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("ROUND 3A: JS-discovered endpoints")
print("=" * 65)

js_discovered = [
    # From public.core.new.min.js
    f"{BASE}/directory/suggestlist?limit=100&provinceId={PROVINCE_ID}",
    f"{BASE}/directory/defaultkeywords?provinceId={PROVINCE_ID}",
    f"{BASE}/__get/Directory/GetSearchFilter",
    f"{BASE}/__get/Directory/GetSearchUrl",
    f"{BASE}/__get/Directory/GetRecentViews",
    f"{BASE}/__get/Directory/GetRecentOrder",
    # From public.angular.core.min.js
    f"{BASE}/__get/Gallery/GetRestaurantGalleryInfo?restaurantId=595",  # use known ID
    f"{BASE}/__get/Restaurant/GetSummary?t=0",
    f"{BASE}/__get/restaurant/GetMoreNearbyResAPI?t=0",
    # From public.home.min.js
    f"{BASE}/__get/Place/HomeListPlace",
    f"{BASE}/__get/Gallery/HomePhoto",
    f"{BASE}/__get/Place/HomeBrowseDelivery",
    # Campaign / Province list
    f"{BASE}/__get/Campaign/GetProvinceList",
]

for url in js_discovered:
    data = probe(url)
    if data is not None:
        print(f"  => Full response:")
        print(json.dumps(data, ensure_ascii=False, indent=2)[:800])
    print()

# ─────────────────────────────────────────────────────────────────────────────
# ROUND 3B: Search filter — the KEY endpoint from search.min.js
# It takes: provinceId, categoryId, districtId
# This looks like the listing/browse endpoint!
# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("ROUND 3B: Search filter endpoint (from search.min.js)")
print("=" * 65)

# The JS pattern was: $.getJSON(b, {provinceId: f.provinceId, districtId: f.districtId.peek()}, ...)
# And: f.keyword(), parentId:e.Id, categoryId:f.categoryId, provinceId:f.provinceId
# Let's find what URL 'b' resolves to by looking at the filter URL builder

# Try the search page endpoint with GET params
search_candidates = [
    f"{BASE}/__get/Directory/GetSearchFilter?provinceId={PROVINCE_ID}",
    f"{BASE}/__get/Search/GetFilter?provinceId={PROVINCE_ID}",
    f"{BASE}/directory/searchfilter?provinceId={PROVINCE_ID}",
    # Category-based browse (the angular DlgSearchFilterCtrl pattern)
    f"{BASE}/__get/Search/BrowseByCategory?provinceId={PROVINCE_ID}&categoryId=1&pageIndex=1&pageSize=20",
    f"{BASE}/__get/Search/BrowseByCategory?provinceId={PROVINCE_ID}&categoryId=2&pageIndex=1&pageSize=20",
    # The "ds" and "vt" params seen in search.min.js URL builder
    f"{BASE}/__get/Search/SearchResultsV2?q=&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=20&ds=0&vt=0",
    f"{BASE}/__get/Search/SearchResultsV2?q=+&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=20",
    # Try with category slug in URL pattern (Angular LocationCtrl)
    f"{BASE}/__get/Poi/SearchPoi?provinceId={PROVINCE_ID}&keyword=&pageIndex=1&pageSize=20",
    f"{BASE}/__get/Poi/SearchPoi?provinceId={PROVINCE_ID}&keyword=nha+hang&pageIndex=1&pageSize=20",
]

for url in search_candidates:
    data = probe(url)
    if data is not None:
        print(f"  => Full response:")
        print(json.dumps(data, ensure_ascii=False, indent=2)[:1000])
    print()

# ─────────────────────────────────────────────────────────────────────────────
# ROUND 3C: Verify the 2-step strategy using known data
# AutoComplete gives restaurantId → Gallery API gives images
# Let's confirm this pipeline works end-to-end
# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("ROUND 3C: Verify 2-step pipeline: AutoComplete -> Gallery")
print("=" * 65)

# Step 1: Use AutoComplete to get restaurant IDs for specific names
KNOWN_QUERIES = ["pizza", "bun bo", "pho", "banh mi", "cafe", "tra sua", "bbq"]

print("[Step 1] AutoComplete for different queries:")
all_restaurants = {}
for q in KNOWN_QUERIES:
    url = f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q={q}"
    try:
        r = s.get(url, timeout=10)
        items = r.json()
        unique_new = 0
        for item in items:
            rid = item.get("restaurantId")
            if rid and rid not in all_restaurants:
                all_restaurants[rid] = {
                    "name": item.get("name"),
                    "address": item.get("address"),
                    "link": item.get("link"),
                    "img": item.get("img"),
                }
                unique_new += 1
        print(f"  q='{q}': {len(items)} results, {unique_new} new unique (total: {len(all_restaurants)})")
        time.sleep(0.3)
    except Exception as e:
        print(f"  q='{q}': ERROR {e}")

print(f"\nTotal unique restaurants discovered: {len(all_restaurants)}")
print("Sample restaurant IDs:", list(all_restaurants.keys())[:10])

# Step 2: Fetch album images for a few of these restaurants
print("\n[Step 2] Fetch images for sampled restaurants:")
sample_ids = list(all_restaurants.keys())[:5]
for rid in sample_ids:
    venue = all_restaurants[rid]
    gallery_url = (
        f"{BASE}/__get/Gallery/ListRestaurantPicturesWithPaging?"
        f"pageIndex=1&pageSize=5&restaurantId={rid}"
        f"&predefineAlbumId=0&albumId=0&userId=0&orderAscByTime=1&isProfessional="
    )
    try:
        r = s.get(gallery_url, timeout=15)
        data = r.json()
        images = data.get("data", [])
        total = data.get("total", 0)
        
        # Extract image URLs
        img_urls = []
        for item in images:
            for key in ["OriginalUrl", "OriginalImageUrl", "FullSizeImageUrl", "ImageUrl", "Url"]:
                v = item.get(key)
                if v and "susercontent.com" in str(v):
                    img_urls.append(v)
                    break
        
        print(f"\n  [{rid}] {venue['name'][:50]}")
        print(f"    Address: {venue['address']}")
        print(f"    Total images declared: {total}")
        print(f"    Sample images ({len(img_urls)}):")
        for u in img_urls[:3]:
            # Remove @resize suffix
            clean = re.sub(r"@resize_[^?&#/]+", "", u)
            print(f"      {clean}")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [{rid}] ERROR: {e}")

print("\n")
print("=" * 65)
print("ROUND 3 COMPLETE - STRATEGY SUMMARY")
print("=" * 65)
print("""
FINDING SUMMARY:
----------------
Working endpoints:
  1. /__get/AutoComplete/Keywords?provinceId=217&q=<QUERY>
     - Returns: list[12] of restaurants with restaurantId + name + address + link + img
     - Limitation: Max 12 results per query, same top results for any query
     
  2. /__get/Gallery/ListRestaurantPicturesWithPaging?restaurantId=<ID>&pageIndex=N&pageSize=20
     - Returns: {success, data: [...], total: N}
     - Works perfectly for fetching full album images

LIMITATION: AutoComplete only returns top-12 regardless of query.
            No bulk listing API confirmed yet.

STRATEGY OPTIONS:
-----------------
A) Use AutoComplete with many diverse queries (alphabetical sweep a-z, vi chars)
   to discover as many restaurant IDs as possible, then fetch their albums.
   
B) Exploit the 'link' field (slug) to crawl category listing pages with
   BeautifulSoup (HTML scraping, not API) to extract restaurant slugs in bulk.
   
C) Probe sequential restaurantId numbers: since Gallery API accepts restaurantId=N,
   try N=1..50000 in batches to find all valid restaurants. The Gallery API
   returns total=0 for invalid IDs but still responds 200 OK with JSON.
""")
