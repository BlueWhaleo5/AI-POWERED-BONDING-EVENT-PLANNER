#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Foody API Probe - Round 2
Dùng provinceId=217 (HCM thật) và mine Angular controller JS files.
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import requests
import json
import re
import time

BASE = "https://www.foody.vn"
PROVINCE_ID = 217   # Ho Chi Minh City (discovered from AutoComplete endpoint)

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Referer": "https://www.foody.vn/ho-chi-minh",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
})


def probe(url, label=None):
    label = label or url.replace(BASE, "")
    try:
        r = SESSION.get(url, timeout=12)
        ct = r.headers.get("Content-Type", "")
        is_json = "json" in ct or (r.text.strip()[:1] in ("{", "["))
        ok = "[JSON-OK]" if is_json and r.status_code == 200 else f"[{r.status_code}]"
        print(f"{ok} {label}")
        if is_json and r.status_code == 200:
            try:
                data = r.json()
                keys = list(data.keys()) if isinstance(data, dict) else f"list[{len(data)}]"
                print(f"       keys: {keys}")
                return data
            except Exception:
                pass
        else:
            # Show body in utf-8 decoded form
            decoded = r.content.decode("utf-8", errors="replace")[:300].replace("\n", " ")
            print(f"       body: {decoded[:200]}")
        time.sleep(0.4)
    except Exception as e:
        print(f"[ERR]  {label}: {e}")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# ROUND 2A: Try provinceId=217 with various endpoint guesses
# ─────────────────────────────────────────────────────────────────────────────
print("=" * 65)
print("ROUND 2A: Using provinceId=217 (real HCM ID)")
print("=" * 65)

candidates_province = [
    f"{BASE}/__get/Search/SearchResultsV2?q=&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/GetRestaurantList?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/ListRestaurant?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/HomeSearch?q=&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Home/GetNewVenuesByCity?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/SearchVenues?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q=",
    f"{BASE}/__get/Search/SearchResultsV2?q=nha+hang&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=5",
    f"{BASE}/__get/Search/SearchResultsV2?q=quan+an&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=5",
    f"{BASE}/__get/Gallery/ListRestaurantPicturesWithPaging?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
]

found = []
for url in candidates_province:
    data = probe(url)
    if data is not None:
        found.append((url, data))


# ─────────────────────────────────────────────────────────────────────────────
# ROUND 2B: Fetch and mine Angular controller JS files
# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 65)
print("ROUND 2B: Mining Angular controller JS files")
print("=" * 65)

# First get the listing/search page to find more JS files
SESSION.headers.update({
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "X-Requested-With": "",
})

pages_to_mine = [
    f"{BASE}/ho-chi-minh/nha-hang",   # restaurant category
    f"{BASE}/ho-chi-minh/cafe",        # cafe category
    f"{BASE}/ho-chi-minh/tim-kiem?q=", # search page
    f"{BASE}/ho-chi-minh",
]

all_js = set()
all_get_patterns = set()

for page_url in pages_to_mine:
    print(f"\nMining page: {page_url}")
    try:
        r = SESSION.get(page_url, timeout=15)
        html = r.text
        
        # Find all JS files
        js_refs = re.findall(r'src=["\']([^"\']+\.js[^"\']*)["\']', html)
        for js in js_refs:
            full = js if js.startswith("http") else f"{BASE}{js}"
            all_js.add(full)
        
        # Find __get patterns
        patterns = re.findall(r"/__get/[^\s\"'<>\\\)&]{5,}", html)
        for p in patterns:
            all_get_patterns.add(p.split("&")[0])  # keep base path only
        
        # Look for provinceId in HTML
        prov_uses = re.findall(r"provinceId[^,;\n]{0,100}", html)
        if prov_uses:
            print(f"  provinceId usages in HTML: {prov_uses[:5]}")
        
        # Look for Angular ng-controller hints
        controllers = re.findall(r'ng-controller=["\']([^"\']+)["\']', html)
        print(f"  Angular controllers: {controllers[:10]}")
        
        # Look for data-* attributes with IDs
        data_attrs = re.findall(r'data-(?:province|city|area|region)(?:id)?=["\']?(\d+)["\']?', html, re.I)
        if data_attrs:
            print(f"  data-*id attributes: {set(data_attrs)}")
            
    except Exception as e:
        print(f"  Error: {e}")

print(f"\nAll __get patterns found across pages:")
for p in sorted(all_get_patterns):
    print(f"  {p}")

print(f"\nAll JS files found: {len(all_js)}")
for js in sorted(all_js):
    print(f"  {js.replace(BASE, '')}")


# ─────────────────────────────────────────────────────────────────────────────
# ROUND 2C: Fetch and mine Angular controller JS files for API patterns
# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 65)
print("ROUND 2C: Mining JS files for /__get/ API patterns")
print("=" * 65)

SESSION.headers.update({
    "Accept": "application/javascript, */*",
    "X-Requested-With": "",
})

# Prioritize controller files (most likely to have API calls)
controller_files = [js for js in all_js if "controller" in js.lower() or "service" in js.lower()]
other_files = [js for js in all_js if js not in controller_files]
priority_files = controller_files + other_files

api_hits = {}

for js_url in priority_files[:15]:
    label = js_url.replace(BASE, "")
    try:
        r = SESSION.get(js_url, timeout=15)
        js = r.text
        
        # Find ALL /__get/ endpoint paths
        endpoints = re.findall(r"/__get/[A-Za-z0-9/._-]{5,}(?:[^\"';\s]{0,80})?", js)
        
        # Find provinceId / cityId usage context
        province_ctx = re.findall(r".{0,50}provinceId.{0,100}", js)
        city_ctx = re.findall(r".{0,30}cityId.{0,80}", js)
        
        if endpoints or province_ctx:
            print(f"\n[{label}]")
            for ep in set(endpoints):
                print(f"  API: {ep[:120]}")
                api_hits.setdefault(label, []).append(ep)
            for ctx in province_ctx[:3]:
                print(f"  province ctx: {ctx.strip()[:120]}")
            for ctx in city_ctx[:3]:
                print(f"  city ctx: {ctx.strip()[:100]}")
        
        time.sleep(0.3)
    except Exception as e:
        print(f"[ERR] {label}: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# ROUND 2D: Test the confirmed album API with provinceId filter
# (We KNOW /__get/Gallery/ListRestaurantPicturesWithPaging works per restaurant)
# Try if there's a city-level gallery endpoint
# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 65)
print("ROUND 2D: Trying gallery/search API variants")
print("=" * 65)

SESSION.headers.update({
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
})

gallery_variants = [
    # Known working: ListRestaurantPicturesWithPaging?restaurantId=X
    # Try without restaurantId — does it list all?
    f"{BASE}/__get/Gallery/ListRestaurantPicturesWithPaging?pageIndex=1&pageSize=10&restaurantId=0&predefineAlbumId=0&albumId=0&userId=0&orderAscByTime=1",
    # Try gallery by province
    f"{BASE}/__get/Gallery/ListPicturesByProvince?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Gallery/GetByProvince?provinceId={PROVINCE_ID}&pageIndex=1",
    # AutoComplete endpoint that we KNOW works — extend it
    f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q=nha+hang",
    f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q=quan+an",
    f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q=cafe",
    f"{BASE}/__get/AutoComplete/Keywords?provinceId={PROVINCE_ID}&q=",
    # Try search with type filter
    f"{BASE}/__get/Search/SearchResultsWithAds?q=&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10&type=1",
    f"{BASE}/__get/Search/SearchResultsWithAds?q=nha+hang&provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/SearchResultsWithFilter?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    # List endpoint pattern
    f"{BASE}/__get/List/GetList?listId=&provinceId={PROVINCE_ID}",
    f"{BASE}/__get/Restaurant/GetNewest?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Restaurant/GetByProvince?provinceId={PROVINCE_ID}&pageIndex=1&pageSize=10",
]

for url in gallery_variants:
    data = probe(url)
    if data is not None:
        print(f"  >> FOUND! Full response:")
        print(json.dumps(data, ensure_ascii=False, indent=2)[:1000])

print()
print("=" * 65)
print("PROBE ROUND 2 COMPLETE")
print("=" * 65)
