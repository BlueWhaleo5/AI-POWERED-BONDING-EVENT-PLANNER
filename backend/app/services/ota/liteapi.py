"""
LiteAPI OTA Service — Hotel search, mapping & real-time pricing.

Endpoints used:
  GET  /v3.0/data/hotels   — search hotels by lat/lon or city
  GET  /v3.0/data/hotel    — get hotel detail by ID
  POST /v3.0/hotels/rates  — real-time availability + pricing

Docs: https://docs.liteapi.travel
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BASE_URL = "https://api.liteapi.travel/v3.0"
TIMEOUT = 15.0  # seconds


@dataclass
class HotelMatch:
    """A hotel found in LiteAPI that matches a venue."""
    hotel_id: str          # e.g. "lp4f344"
    name: str
    latitude: float
    longitude: float
    stars: Optional[int]
    rating: Optional[float]
    address: str
    city: str
    main_photo: Optional[str]
    distance_m: Optional[float] = None  # distance from venue coords


@dataclass
class RateInfo:
    """Real-time pricing for a hotel on given dates."""
    hotel_id: str
    available: bool
    checkin: str
    checkout: str
    nights: int
    # Cheapest room details
    room_name: Optional[str] = None
    board_name: Optional[str] = None          # "Breakfast Included", "Room Only", etc.
    price_vnd: Optional[float] = None         # total retail price in VND
    price_per_night_vnd: Optional[float] = None
    booking_com_price_vnd: Optional[float] = None  # Booking.com's suggested selling price
    commission_vnd: Optional[float] = None
    offer_id: Optional[str] = None            # opaque offer ID for pre-booking
    currency: str = "VND"
    error: Optional[str] = None


def _liteapi_headers() -> dict:
    settings = get_settings()
    return {
        "X-API-Key": settings.LITEAPI_KEY,
        "Content-Type": "application/json",
        "accept": "application/json",
    }


async def search_hotels_near(
    latitude: float,
    longitude: float,
    radius_m: int = 3000,
    limit: int = 5,
) -> list[HotelMatch]:
    """
    Search LiteAPI for hotels within `radius_m` meters of the given coordinates.
    Used to map a venue (lat/lon) → LiteAPI hotel_id.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "radius": radius_m,
        "limit": limit,
    }
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(
            f"{BASE_URL}/data/hotels",
            headers=_liteapi_headers(),
            params=params,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])

    results = []
    for h in data:
        results.append(HotelMatch(
            hotel_id=h["id"],
            name=h.get("name", ""),
            latitude=h.get("latitude", 0),
            longitude=h.get("longitude", 0),
            stars=h.get("stars"),
            rating=h.get("rating"),
            address=h.get("address", ""),
            city=h.get("city", ""),
            main_photo=h.get("main_photo"),
        ))
    return results


async def get_hotel_rates(
    hotel_ids: list[str],
    checkin: str,   # ISO "2025-09-15"
    checkout: str,  # ISO "2025-09-17"
    adults: int = 2,
    currency: str = "VND",
    guest_nationality: str = "VN",
) -> list[RateInfo]:
    """
    Fetch real-time availability and pricing for a list of hotel IDs.
    Returns one RateInfo per hotel (cheapest available room).
    """
    nights = (
        datetime.strptime(checkout, "%Y-%m-%d") -
        datetime.strptime(checkin, "%Y-%m-%d")
    ).days
    nights = max(nights, 1)

    payload = {
        "hotelIds": hotel_ids,
        "checkin": checkin,
        "checkout": checkout,
        "currency": currency,
        "guestNationality": guest_nationality,
        "occupancies": [{"adults": adults}],
    }

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(
            f"{BASE_URL}/hotels/rates",
            headers=_liteapi_headers(),
            json=payload,
        )
        resp.raise_for_status()
        body = resp.json()

    # Map hotel_id → not available (default)
    results: dict[str, RateInfo] = {
        hid: RateInfo(hotel_id=hid, available=False, checkin=checkin,
                      checkout=checkout, nights=nights)
        for hid in hotel_ids
    }

    # Error at top level (e.g. code 2001 = no availability)
    if "error" in body and "data" not in body:
        for r in results.values():
            r.error = body["error"].get("message", "no availability")
        return list(results.values())

    for hotel in body.get("data", []):
        hid = hotel.get("hotelId", "")
        room_types = hotel.get("roomTypes", [])
        if not room_types:
            continue

        # Pick cheapest room across all room types
        best_rate = None
        best_room_name = None
        best_board = None
        best_price = float("inf")

        for room in room_types:
            for rate in room.get("rates", []):
                retail = rate.get("retailRate", {})
                totals = retail.get("total", [])
                if not totals:
                    continue
                price = totals[0].get("amount", float("inf"))
                if price < best_price:
                    best_price = price
                    best_rate = rate
                    best_room_name = rate.get("name", room.get("name", ""))
                    best_board = rate.get("boardName", "")

        if best_rate is None:
            continue

        retail = best_rate.get("retailRate", {})
        totals = retail.get("total", [])
        suggested = retail.get("suggestedSellingPrice", [])
        commission_list = best_rate.get("commission", [])

        price_total = totals[0]["amount"] if totals else None
        bcom_price = suggested[0]["amount"] if suggested else None
        commission = commission_list[0]["amount"] if commission_list else None

        results[hid] = RateInfo(
            hotel_id=hid,
            available=True,
            checkin=checkin,
            checkout=checkout,
            nights=nights,
            room_name=best_room_name,
            board_name=best_board,
            price_vnd=price_total,
            price_per_night_vnd=round(price_total / nights, 0) if price_total else None,
            booking_com_price_vnd=bcom_price,
            commission_vnd=commission,
            offer_id=best_rate.get("offerId"),
            currency=currency,
        )

    return list(results.values())


async def match_venue_to_hotel(
    venue_name: str,
    latitude: Optional[float],
    longitude: Optional[float],
    radius_m: int = 2000,
) -> Optional[HotelMatch]:
    """
    Try to find a LiteAPI hotel that matches a given venue.
    Strategy: search by coordinates, then pick the closest result whose
    name overlaps with the venue name (simple word-overlap score).

    Returns None if no plausible match found (e.g. restaurant, park).
    """
    if latitude is None or longitude is None:
        return None

    try:
        hotels = await search_hotels_near(latitude, longitude, radius_m, limit=10)
    except Exception as e:
        logger.warning(f"LiteAPI search failed for venue '{venue_name}': {e}")
        return None

    if not hotels:
        return None

    # Score: word overlap between venue name and hotel name (case-insensitive)
    venue_words = set(venue_name.lower().split())

    def _score(h: HotelMatch) -> float:
        hotel_words = set(h.name.lower().split())
        overlap = len(venue_words & hotel_words)
        # Bonus for exact substring match
        bonus = 2 if venue_name.lower() in h.name.lower() else 0
        return overlap + bonus

    best = max(hotels, key=_score)
    if _score(best) == 0:
        # Zero overlap — likely a different type of place entirely
        return None

    return best


_BOOKING_URL_CACHE_TTL_SECONDS = 24 * 3600
_booking_url_cache: dict[str, tuple[float, Optional[str]]] = {}


async def resolve_booking_url(hotel_name: str) -> Optional[str]:
    import time
    import urllib.parse
    import re

    cache_key = hotel_name.strip().lower()
    cached = _booking_url_cache.get(cache_key)
    if cached and (time.time() - cached[0]) < _BOOKING_URL_CACHE_TTL_SECONDS:
        return cached[1]

    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
    query = f"{hotel_name} site:booking.com/hotel/vn/"
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"

    # Only trust a result whose booking.com URL slug actually references the
    # hotel we searched for — otherwise DuckDuckGo can return an unrelated
    # (or stale) hotel page and we'd send guests to book the wrong place.
    hotel_words = {w for w in re.split(r"\W+", hotel_name.lower()) if len(w) > 2}

    def _resolve_target(href: str) -> str:
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        if 'uddg' in qs:
            return qs['uddg'][0]
        return href

    def _slug_score(target_url: str) -> int:
        path = urllib.parse.urlparse(target_url).path
        slug = path.rsplit("/", 1)[-1]
        slug_words = set(re.split(r"[-_.]+", slug.lower()))
        return len(hotel_words & slug_words)

    result: Optional[str] = None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers=headers)
            matches = re.findall(r'href="([^"]+booking\.com/hotel/vn/[^"]+)"', resp.text)
            if matches:
                targets = [_resolve_target(m) for m in matches]
                best = max(targets, key=_slug_score)
                if _slug_score(best) > 0:
                    # A candidate slug shares a word with the hotel name —
                    # otherwise too unreliable to hand out as a direct link.
                    result = best
    except Exception as e:
        logger.warning(f"Failed to resolve direct Booking link for {hotel_name}: {e}")

    _booking_url_cache[cache_key] = (time.time(), result)
    return result


def build_booking_link(
    hotel_id: str,
    hotel_name: str,
    checkin: Optional[str],
    checkout: Optional[str],
    adults: int = 2,
    base_url: Optional[str] = None,
) -> str:
    """
    Build a Booking.com deep-link pre-filled with dates and guest count.
    Uses TravelPayouts marker for affiliate commission tracking.
    """
    settings = get_settings()
    marker = getattr(settings, "TRAVELPAYOUTS_MARKER", "")

    if not base_url:
        name_encoded = hotel_name.replace(" ", "+")
        base_url = f"https://www.booking.com/searchresults.html?ss={name_encoded}"
        
    url = base_url
    if "?" in url:
        if url.endswith("&") or url.endswith("?"):
            pass
        else:
            url += "&"
    else:
        url += "?"
        
    if checkin:
        url += f"checkin={checkin}&"
    if checkout:
        url += f"checkout={checkout}&"
    url += f"group_adults={adults}&no_rooms=1&aid=304142"  # generic affiliate ID

    if marker:
        url += f"&label=tp-{marker}"

    return url


async def enrich_proposal_ota(content: dict, input_matrix: dict, db: AsyncSession) -> dict:
    """
    Enriches a proposal's recommended_venues with real-time pricing from LiteAPI.
    """
    from datetime import timedelta, timezone
    import uuid
    from sqlalchemy import select
    from app.models.models import Venue

    if "recommended_venues" not in content:
        return content

    city = input_matrix.get("city", "")

    # The deterministic proposal builder (_build_rule_based_proposal in
    # orchestrator.py) falls back to an honest "chưa có dữ liệu cụ thể"
    # placeholder name when no DB venue matches — venue_id is null/absent in
    # that case. Such venues get none of the DB/OTA enrichment below (no
    # address, no booking link), so the UI must be told explicitly that this
    # is an unverified suggestion rather than silently showing nothing / a broken
    # "/venue/<null>" link. Give it a Google search link as the only
    # reasonable way to actually find the place. Runs unconditionally
    # (doesn't need event_date) so it still applies even if the rest of this
    # function bails out early below.
    for rec_venue in content.get("recommended_venues", []):
        vid = rec_venue.get("venue_id")
        v_name = rec_venue.get("venue_name", "")
        if (not vid or vid == "00000000-0000-0000-0000-000000000000") and v_name:
            rec_venue["not_in_database"] = True
            query = f"{v_name} {city}".strip().replace(" ", "+")
            rec_venue["google_search_link"] = f"https://www.google.com/search?q={query}"

    event_date_str = input_matrix.get("event_date")
    duration_days = input_matrix.get("duration_days") or 1

    if not event_date_str:
        return content

    try:
        checkin = event_date_str
        dt = datetime.strptime(event_date_str, "%Y-%m-%d")
        checkout = (dt + timedelta(days=duration_days)).strftime("%Y-%m-%d")
    except ValueError:
        logger.warning(f"Invalid event_date format: {event_date_str}")
        return content

    for rec_venue in content.get("recommended_venues", []):
        vid = rec_venue.get("venue_id")
        v_name = rec_venue.get("venue_name", "")
        liteapi_id = None

        # Pre-resolve direct booking link if it's a hotel
        direct_url = None

        # Case 1: Venue exists in our DB
        if vid and vid != "00000000-0000-0000-0000-000000000000":
            try:
                v_res = await db.execute(select(Venue).where(Venue.id == uuid.UUID(vid)))
                venue = v_res.scalar_one_or_none()
                if venue:
                    rec_venue["address"] = venue.address or ""
                    v_types = venue.venue_types or []
                    if any(kw in vt.lower() for vt in v_types for kw in ["hotel", "resort", "homestay"]):
                        rec_venue["ota_supported"] = True
                        if v_name:
                            direct_url = await resolve_booking_url(v_name)
                        if not venue.liteapi_hotel_id:
                            match = await match_venue_to_hotel(venue.name, venue.latitude, venue.longitude)
                            if match:
                                venue.liteapi_hotel_id = match.hotel_id
                                venue.ota_last_synced_at = datetime.now(timezone.utc)
                                await db.commit()
                        liteapi_id = venue.liteapi_hotel_id
                    elif any(kw in vt.lower() for vt in v_types for kw in ["restaurant", "cafe", "food", "dining", "eatery", "bistro", "bakery"]):
                        p_note = rec_venue.get("price_note", "")
                        if not p_note or "miễn phí" in p_note.lower() or p_note == "0" or p_note == "0 VNĐ":
                            rec_venue["price_note"] = "Báo giá"
                            rec_venue["estimated_cost"] = 0
                            v_name = rec_venue.get("venue_name")
                            if v_name:
                                for day in content.get("schedule", []):
                                    for item in day.get("timeline", []):
                                        if item.get("venue_name") == v_name or v_name.lower() in item.get("activity", "").lower():
                                            i_note = item.get("price_note", "")
                                            if not i_note or "miễn phí" in i_note.lower() or i_note == "0":
                                                item["estimated_cost"] = 0
                                                item["price_note"] = "Báo giá"
            except Exception as e:
                logger.warning(f"Error mapping venue {vid} to LiteAPI: {e}")
                
        if liteapi_id:
            # Check price for 1 standard room (2 adults)
            try:
                rates = await get_hotel_rates([liteapi_id], checkin, checkout, adults=2)
                
                # If fully booked, try to dynamically swap with an available nearby hotel in the DB
                swapped = False
                if (not rates or not rates[0].available) and vid and vid != "00000000-0000-0000-0000-000000000000":
                    logger.info(f"Hotel {liteapi_id} ({rec_venue.get('venue_name')}) is fully booked. Attempting to swap with an available nearby hotel...")
                    
                    v_res = await db.execute(select(Venue).where(Venue.id == uuid.UUID(vid)))
                    orig_venue = v_res.scalar_one_or_none()
                    
                    if orig_venue and orig_venue.latitude and orig_venue.longitude:
                        nearby_hotels = await search_hotels_near(orig_venue.latitude, orig_venue.longitude, radius_m=3000, limit=8)
                        nearby_ids = [h.hotel_id for h in nearby_hotels if h.hotel_id != liteapi_id]
                        
                        if nearby_ids:
                            nearby_rates = await get_hotel_rates(nearby_ids, checkin, checkout, adults=2)
                            available_rates = [r for r in nearby_rates if r.available and r.price_vnd]
                            
                            if available_rates:
                                available_rates.sort(key=lambda x: x.price_vnd)

                                for best_rate in available_rates:
                                    h_info = next((h for h in nearby_hotels if h.hotel_id == best_rate.hotel_id), None)
                                    if not h_info:
                                        continue

                                    db_match_res = await db.execute(
                                        select(Venue).where(
                                            (Venue.liteapi_hotel_id == best_rate.hotel_id) |
                                            (Venue.name.ilike(f"%{h_info.name}%"))
                                        ).limit(1)
                                    )
                                    new_venue = db_match_res.scalar_one_or_none()

                                    old_name = rec_venue.get("venue_name")
                                    price_val = int(best_rate.price_per_night_vnd) if best_rate.price_per_night_vnd else int(best_rate.price_vnd)

                                    if new_venue:
                                        # Alternative already exists in our own catalog — swap in
                                        # its DB record so address/photos/etc. stay populated.
                                        new_name = new_venue.name
                                        logger.info(f"Swapped fully booked hotel '{old_name}' with available hotel '{new_name}' (matched in local DB)")

                                        rec_venue["venue_id"] = str(new_venue.id)
                                        rec_venue["not_in_database"] = False
                                        rec_venue["address"] = new_venue.address or h_info.address

                                        if not new_venue.liteapi_hotel_id:
                                            new_venue.liteapi_hotel_id = best_rate.hotel_id
                                            new_venue.ota_last_synced_at = datetime.now(timezone.utc)
                                            await db.commit()
                                    else:
                                        # Not yet in our own Venue catalog, but the OTA confirms
                                        # it's a real, bookable property with rooms available —
                                        # surface it anyway instead of giving up and leaving the
                                        # sold-out hotel in the proposal (the previous behavior
                                        # here silently skipped any candidate not already in our DB).
                                        new_name = h_info.name
                                        logger.info(f"Swapped fully booked hotel '{old_name}' with available hotel '{new_name}' (from OTA, not yet in local DB)")

                                        rec_venue["venue_id"] = None
                                        rec_venue["not_in_database"] = True
                                        rec_venue["address"] = h_info.address

                                    rec_venue["venue_name"] = new_name
                                    rec_venue["ota_supported"] = True
                                    rec_venue["ota_available"] = True
                                    rec_venue["ota_price"] = price_val
                                    rec_venue["estimated_cost"] = price_val
                                    rec_venue["price_note"] = f"{price_val:,} VNĐ / đêm"

                                    # Update schedule names — and, matching the
                                    # non-swap path below, propagate the new
                                    # hotel's price onto the check-in timeline
                                    # item. Without this the budget recompute
                                    # (which sums item["estimated_cost"], not
                                    # rec_venue) keeps the stale/original
                                    # hotel's price instead of the swapped-in
                                    # one's.
                                    if old_name:
                                        for day in content.get("schedule", []):
                                            for item in day.get("timeline", []):
                                                if item.get("venue_name") == old_name:
                                                    item["venue_name"] = new_name
                                                if old_name.lower() in item.get("activity", "").lower():
                                                    item["activity"] = item["activity"].replace(old_name, new_name)
                                                if item.get("venue_name") == new_name or new_name.lower() in item.get("activity", "").lower():
                                                    activity_lower = item.get("activity", "").lower()
                                                    if any(kw in activity_lower for kw in ["check-in", "check in", "nhận phòng", "nhan phong"]):
                                                        item["estimated_cost"] = price_val
                                                        item["price_note"] = f"{price_val:,} VNĐ / đêm"
                                                    else:
                                                        item["estimated_cost"] = 0
                                                        item["price_note"] = "Bao gồm trong phòng"

                                    # Resolve direct URL for new hotel
                                    new_direct_url = await resolve_booking_url(new_name)
                                    rec_venue["booking_link"] = build_booking_link(
                                        hotel_id=best_rate.hotel_id,
                                        hotel_name=new_name,
                                        checkin=checkin,
                                        checkout=checkout,
                                        adults=2,
                                        base_url=new_direct_url
                                    )
                                    # The "fallback fields" block below is skipped for
                                    # swapped venues (see `continue` after this loop), so
                                    # set google_search_link here to keep parity with
                                    # non-swapped hotel venues.
                                    rec_venue["google_search_link"] = f"https://www.google.com/search?q={new_name.replace(' ', '+')}"

                                    swapped = True
                                    break
                                        
                if swapped:
                    # Proceed to next recommeded venue
                    continue

                if rates and rates[0].available:
                    rate = rates[0]
                    rec_venue["ota_available"] = True
                    # Use nightly rate to prevent double multiplication
                    price_val = int(rate.price_per_night_vnd) if rate.price_per_night_vnd else (int(rate.price_vnd) if rate.price_vnd else None)
                    rec_venue["ota_price"] = price_val
                    
                    if price_val:
                        rec_venue["estimated_cost"] = price_val
                        rec_venue["price_note"] = f"{price_val:,} VNĐ / đêm"
                        
                        # Sync schedule timeline items (Only Check-in gets hotel cost, others are 0)
                        v_name = rec_venue.get("venue_name")
                        if v_name:
                            for day in content.get("schedule", []):
                                for item in day.get("timeline", []):
                                    if item.get("venue_name") == v_name or v_name.lower() in item.get("activity", "").lower():
                                        activity = item.get("activity", "").lower()
                                        if any(kw in activity for kw in ["check-in", "check in", "nhận phòng", "nhan phong"]):
                                            item["estimated_cost"] = price_val
                                            item["price_note"] = f"{price_val:,} VNĐ / đêm"
                                        else:
                                            item["estimated_cost"] = 0
                                            item["price_note"] = "Bao gồm trong phòng"
                    
                    rec_venue["booking_link"] = build_booking_link(
                        hotel_id=liteapi_id,
                        hotel_name=rec_venue.get("venue_name", ""),
                        checkin=checkin,
                        checkout=checkout,
                        adults=2,
                        base_url=direct_url
                    )
                else:
                    rec_venue["ota_available"] = False
            except Exception as e:
                logger.warning(f"Error fetching rates for {liteapi_id}: {e}")
                rec_venue["ota_available"] = False
                
        # Fallback fields for all hotel venues
        if rec_venue.get("ota_supported"):
            if not rec_venue.get("booking_link"):
                if not direct_url and v_name:
                    direct_url = await resolve_booking_url(v_name)
                rec_venue["booking_link"] = build_booking_link(
                    hotel_id=None,
                    hotel_name=rec_venue.get("venue_name", ""),
                    checkin=checkin,
                    checkout=checkout,
                    adults=2,
                    base_url=direct_url
                )
            query_encoded = rec_venue.get("venue_name", "").replace(" ", "+")
            rec_venue["google_search_link"] = f"https://www.google.com/search?q={query_encoded}"
            
            # If no live price is found, set price_note to Báo giá if it's currently Miễn phí or empty
            if not rec_venue.get("ota_available") or not rec_venue.get("ota_price"):
                p_note = rec_venue.get("price_note", "")
                if not p_note or "miễn phí" in p_note.lower() or p_note == "0" or p_note == "0 VNĐ":
                    rec_venue["price_note"] = "Báo giá"
                    rec_venue["estimated_cost"] = 0
                    v_name = rec_venue.get("venue_name")
                    if v_name:
                        for day in content.get("schedule", []):
                            for item in day.get("timeline", []):
                                if item.get("venue_name") == v_name or v_name.lower() in item.get("activity", "").lower():
                                    i_note = item.get("price_note", "")
                                    if not i_note or "miễn phí" in i_note.lower() or i_note == "0":
                                        item["estimated_cost"] = 0
                                        item["price_note"] = "Báo giá"

    # Clean up schedule transportation costs and apply hotel constraints
    team_size = max(int(input_matrix.get("team_size") or 1), 1)
    duration_days = max(int(input_matrix.get("duration_days") or 1), 1)
    
    def estimate_transport_cost(size: int, days: int) -> tuple[str, int]:
        if size <= 4:
            v_type = "Xe 4-7 chỗ"
            base = 1500000
        elif size <= 7:
            v_type = "Xe 7 chỗ"
            base = 2000000
        elif size <= 16:
            v_type = "Xe 16 chỗ"
            base = 3500000
        elif size <= 29:
            v_type = "Xe 29 chỗ"
            base = 6000000
        elif size <= 45:
            v_type = "Xe 45 chỗ"
            base = 9000000
        else:
            coaches = (size // 45) + (1 if size % 45 > 0 else 0)
            v_type = f"{coaches} xe 45 chỗ"
            base = coaches * 9000000
            
        if days > 1:
            total = int(base + (days - 1) * 1500000)
        else:
            total = base
        return v_type, total

    vehicle_type, transport_cost = estimate_transport_cost(team_size, duration_days)
    found_transport = False
    
    for day in content.get("schedule", []):
        for item in day.get("timeline", []):
            if "estimated_cost" not in item or item["estimated_cost"] is None:
                item["estimated_cost"] = 0
            else:
                item["estimated_cost"] = int(item["estimated_cost"])
            
            activity = item.get("activity", "").lower()
            
            # Rule for Transportation
            if any(kw in activity for kw in ["di chuyển", "di chuyen", "đón đoàn", "don doan"]):
                if not found_transport:
                    item["estimated_cost"] = transport_cost
                    item["price_note"] = f"Thuê {vehicle_type}"
                    found_transport = True
                else:
                    item["estimated_cost"] = 0
                    item["price_note"] = "Bao gồm trong xe đưa đón"

    # Recalculate budget_breakdown
    bb = content.get("budget_breakdown")
    if bb and "schedule" in content:
        new_catering = 0
        new_activities = 0
        # (day_index, per_night_cost) for each check-in item, in schedule order.
        # Each check-in item's estimated_cost is a PER-NIGHT rate (see comment
        # above: "Use nightly rate to prevent double multiplication") — for a
        # multi-hotel itinerary there is one entry per hotel stay, each valid
        # only for the nights that specific hotel is actually used, not the
        # whole trip's night count.
        accommodation_stays: list[tuple[int, int]] = []

        def is_catering(activity_name: str) -> bool:
            name = (activity_name or "").lower()
            keywords = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq",
                        "an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"]
            return any(kw in name for kw in keywords)

        def is_accommodation(activity_name: str) -> bool:
            name = (activity_name or "").lower()
            keywords = ["check-in", "check in", "nhận phòng", "nhan phong"]
            return any(kw in name for kw in keywords)

        schedule_days = content.get("schedule", [])
        for day_index, day in enumerate(schedule_days):
            for item in day.get("timeline", []):
                cost = int(item.get("estimated_cost") or 0)
                activity = item.get("activity", "")
                if is_catering(activity):
                    new_catering += cost
                elif is_accommodation(activity):
                    if cost > 0:
                        accommodation_stays.append((day_index, cost))
                else:
                    # Do not count transport items under activities
                    if any(kw in activity.lower() for kw in ["di chuyển", "di chuyen", "đón đoàn", "don doan"]):
                        pass
                    else:
                        new_activities += cost

        bb["catering"] = new_catering
        bb["activities"] = new_activities
        bb["transportation"] = transport_cost if found_transport else 0

        if accommodation_stays:
            total_days = len(schedule_days) or duration_days
            new_venue_rental = 0
            for i, (day_index, per_night_cost) in enumerate(accommodation_stays):
                next_day_index = accommodation_stays[i + 1][0] if i + 1 < len(accommodation_stays) else total_days
                nights_for_stay = max(next_day_index - day_index, 1)
                new_venue_rental += per_night_cost * nights_for_stay
            bb["venue_rental"] = new_venue_rental

        bb["total"] = (
            int(bb.get("venue_rental") or 0) +
            int(bb.get("catering") or 0) +
            int(bb.get("activities") or 0) +
            int(bb.get("transportation") or 0) +
            int(bb.get("contingency") or 0)
        )

    return content
