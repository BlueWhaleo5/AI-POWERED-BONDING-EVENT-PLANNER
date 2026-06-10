#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Probe script: Reverse-engineer Foody listing API endpoints.
Run: python __dev__/foody_api_probe.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
import requests
import json
import re
import time

BASE = "https://www.foody.vn"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

JSON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.foody.vn/ho-chi-minh",
}

s = requests.Session()
s.headers.update(HEADERS)

# ─────────────────────────────────────────────────────────────
# STEP 1: Fetch the main listing page and mine patterns
# ─────────────────────────────────────────────────────────────
print("=" * 60)
print("STEP 1: Fetching https://www.foody.vn/ho-chi-minh")
print("=" * 60)

resp = s.get(f"{BASE}/ho-chi-minh", timeout=20)
print(f"Status: {resp.status_code}")
html = resp.text
print(f"HTML size: {len(html):,} bytes")

# Mine /__get/ patterns
get_endpoints = set(re.findall(r"/__get/[^\s\"'<>\\\)]+", html))
print(f"\n[__get endpoints found]: {len(get_endpoints)}")
for ep in sorted(get_endpoints):
    print(f"  {ep}")

# Mine cityId values
city_ids = re.findall(r"cityId[\"':\s=]+(\d+)", html)
print(f"\n[cityId values]: {set(city_ids)}")

# Mine citySlug / city name
city_names = re.findall(r"citySlug[\"':\s=]+[\"']([^\"']+)[\"']", html)
print(f"[citySlug values]: {city_names[:5]}")

# Mine pageIndex usage
page_patterns = re.findall(r"pageIndex[^;\n]{0,120}", html)
print(f"\n[pageIndex patterns]:")
for p in page_patterns[:8]:
    print(f"  {p.strip()}")

# Look for any restaurant list JSON embedded
json_arrays = re.findall(r"restaurantList\s*[:=]\s*(\[.*?\])", html, re.DOTALL)
print(f"\n[restaurantList JSON arrays]: {len(json_arrays)}")

# Look for script-embedded config objects
config_patterns = re.findall(r"((?:SearchConfig|ListConfig|PageConfig|AppConfig)\s*=\s*\{[^}]{0,500})", html)
print(f"\n[Config objects found]: {len(config_patterns)}")
for cfg in config_patterns[:3]:
    print(f"  {cfg[:300]}")

# Look for any window.__INITIAL_STATE__ or __NEXT_DATA__
initial_state = re.findall(r"window\.__(?:INITIAL_STATE|NEXT_DATA|APP_CONFIG|SERVER_DATA)__\s*=\s*(\{.{0,2000})", html, re.DOTALL)
print(f"\n[Initial state objects]: {len(initial_state)}")
for st in initial_state[:1]:
    print(f"  {st[:500]}")

# Search script blocks for key patterns
print("\n[Script blocks with API patterns]:")
script_blocks = re.findall(r"<script[^>]*>(.*?)</script>", html, re.DOTALL)
print(f"  Total script blocks: {len(script_blocks)}")
for i, sc in enumerate(script_blocks):
    if any(kw in sc for kw in ["__get", "SearchResult", "ListRestaurant", "GetRestaurant", "cityId", "pageIndex"]):
        print(f"\n  --- Script block #{i} (first 800 chars) ---")
        print(sc[:800])

# ─────────────────────────────────────────────────────────────
# STEP 2: Try candidate API endpoints
# ─────────────────────────────────────────────────────────────
print("\n")
print("=" * 60)
print("STEP 2: Testing candidate listing API endpoints")
print("=" * 60)

# Extract cityId from HTML first
city_id = city_ids[0] if city_ids else "1"
print(f"Using cityId: {city_id}")

candidates = [
    f"{BASE}/__get/Search/SearchResultsV2?q=&cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/GetRestaurantList?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/ListRestaurant?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Home/GetNewVenuesByCity?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/HomeSearch?q=&cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Restaurant/List?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/SearchVenues?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Search/Venues?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Gallery/ListRestaurantsByCity?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/GetPoiList?cityId={city_id}&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Home/ListNewVenues?cityId={city_id}&pageIndex=1",
    f"{BASE}/__get/Search/QuickSearch?q=restaurant&cityId={city_id}&pageIndex=1",
    # Try with the area slug directly
    f"{BASE}/__get/Restaurant/GetByCity?areaSlug=ho-chi-minh&pageIndex=1&pageSize=10",
    f"{BASE}/__get/Poi/GetByArea?areaSlug=ho-chi-minh&pageIndex=1&pageSize=10",
]

s.headers.update(JSON_HEADERS)

results = []
for url in candidates:
    try:
        r = s.get(url, timeout=12)
        content_type = r.headers.get("Content-Type", "")
        body_preview = r.text[:300].replace("\n", " ")
        
        is_json = "json" in content_type or r.text.strip().startswith(("{" , "["))
        ok_mark = "[OK-JSON]" if r.status_code == 200 and is_json else ("[OK-HTML]" if r.status_code == 200 else "[FAIL]")
        
        print(f"\n{ok_mark} [{r.status_code}] {url.replace(BASE, '')}")
        print(f"   Content-Type: {content_type}")
        print(f"   Body preview: {body_preview[:200]}")
        
        if r.status_code == 200 and is_json:
            try:
                data = r.json()
                print(f"   JSON keys: {list(data.keys()) if isinstance(data, dict) else f'list[{len(data)}]'}")
                results.append({"url": url, "data": data})
            except Exception:
                pass
        
        time.sleep(0.5)
    except Exception as e:
        print(f"[ERROR] {url.replace(BASE, '')}: {e}")

# ─────────────────────────────────────────────────────────────
# STEP 3: If we found working endpoints, drill deeper
# ─────────────────────────────────────────────────────────────
if results:
    print("\n")
    print("=" * 60)
    print("STEP 3: Drilling into working endpoints")
    print("=" * 60)
    for r in results:
        print(f"\nWorking endpoint: {r['url']}")
        print(f"Full response (first 2000 chars):")
        print(json.dumps(r["data"], ensure_ascii=False, indent=2)[:2000])
else:
    print("\n⚠️ No JSON endpoints confirmed yet. Need to inspect network tab manually.")

# ─────────────────────────────────────────────────────────────
# STEP 4: Try fetching a known restaurant's album page
#         and look for listing-related JS code
# ─────────────────────────────────────────────────────────────
print("\n")
print("=" * 60)
print("STEP 4: Mining JS source files for listing API patterns")
print("=" * 60)

# Find .js file references in the page
s.headers.update(HEADERS)
js_files = re.findall(r'src=["\']([^"\']+\.js[^"\']*)["\']', html)
print(f"JS files found: {len(js_files)}")

# Look for the main app bundle (likely contains API call patterns)
main_bundles = [f for f in js_files if any(k in f for k in ["app", "main", "bundle", "chunk", "vendor"])]
print(f"Main bundles: {main_bundles[:10]}")

for js_url in main_bundles[:3]:
    full_url = js_url if js_url.startswith("http") else f"{BASE}{js_url}"
    print(f"\nFetching: {full_url}")
    try:
        r = s.get(full_url, timeout=15)
        js_content = r.text
        
        # Search for listing API patterns
        api_patterns = re.findall(r"/__get/[A-Za-z/]+(?:List|Search|Get|Venue|Restaurant)[^\s\"']{0,100}", js_content)
        print(f"  API patterns found: {len(api_patterns)}")
        for p in set(api_patterns[:20]):
            print(f"    {p}")
        
        # Search for cityId usage
        city_usages = re.findall(r"cityId[^,;\"'<>]{0,100}", js_content)
        print(f"  cityId usages: {len(city_usages)}")
        for u in city_usages[:5]:
            print(f"    {u.strip()}")
            
        time.sleep(0.5)
    except Exception as e:
        print(f"  Error: {e}")

print("\n")
print("=" * 60)
print("PROBE COMPLETE")
print("=" * 60)
