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


def build_booking_link(
    hotel_id: str,
    hotel_name: str,
    checkin: Optional[str],
    checkout: Optional[str],
    adults: int = 2,
) -> str:
    """
    Build a Booking.com deep-link pre-filled with dates and guest count.
    Uses TravelPayouts marker for affiliate commission tracking.
    """
    settings = get_settings()
    marker = getattr(settings, "TRAVELPAYOUTS_MARKER", "")

    # Booking.com search URL (works even without an exact hotel match)
    name_encoded = hotel_name.replace(" ", "+")
    url = (
        f"https://www.booking.com/searchresults.html"
        f"?ss={name_encoded}"
    )
    if checkin:
        url += f"&checkin={checkin}"
    if checkout:
        url += f"&checkout={checkout}"
    url += f"&group_adults={adults}&no_rooms=1&aid=304142"  # generic affiliate ID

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

    event_date_str = input_matrix.get("event_date")
    duration_days = input_matrix.get("duration_days") or 1
    
    if not event_date_str or "recommended_venues" not in content:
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
        liteapi_id = None
        
        # Case 1: Venue exists in our DB
        if vid and vid != "00000000-0000-0000-0000-000000000000":
            try:
                v_res = await db.execute(select(Venue).where(Venue.id == uuid.UUID(vid)))
                venue = v_res.scalar_one_or_none()
                if venue:
                    v_types = venue.venue_types or []
                    if any(kw in vt.lower() for vt in v_types for kw in ["hotel", "resort", "homestay"]):
                        rec_venue["ota_supported"] = True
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
                if rates and rates[0].available:
                    rate = rates[0]
                    rec_venue["ota_available"] = True
                    price_val = int(rate.price_vnd) if rate.price_vnd else None
                    rec_venue["ota_price"] = price_val
                    
                    if price_val:
                        rec_venue["estimated_cost"] = price_val
                        rec_venue["price_note"] = f"{price_val:,} VNĐ / đêm"
                        
                        # Sync schedule timeline items
                        v_name = rec_venue.get("venue_name")
                        if v_name:
                            for day in content.get("schedule", []):
                                for item in day.get("timeline", []):
                                    if item.get("venue_name") == v_name or v_name.lower() in item.get("activity", "").lower():
                                        item["estimated_cost"] = price_val
                                        item["price_note"] = f"{price_val:,} VNĐ / đêm"
                    
                    rec_venue["booking_link"] = build_booking_link(
                        hotel_id=liteapi_id,
                        hotel_name=rec_venue.get("venue_name", ""),
                        checkin=checkin,
                        checkout=checkout,
                        adults=2
                    )
                else:
                    rec_venue["ota_available"] = False
            except Exception as e:
                logger.warning(f"Error fetching rates for {liteapi_id}: {e}")
                rec_venue["ota_available"] = False
                
        # Fallback fields for all hotel venues
        if rec_venue.get("ota_supported"):
            if not rec_venue.get("booking_link"):
                rec_venue["booking_link"] = build_booking_link(
                    hotel_id=None,
                    hotel_name=rec_venue.get("venue_name", ""),
                    checkin=checkin,
                    checkout=checkout,
                    adults=2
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

    # Recalculate budget_breakdown
    bb = content.get("budget_breakdown")
    if bb and "schedule" in content:
        new_catering = 0
        new_activities = 0
        new_venue_rental = 0
        
        def is_catering(activity_name: str) -> bool:
            name = (activity_name or "").lower()
            keywords = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq",
                        "an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"]
            return any(kw in name for kw in keywords)

        def is_accommodation(activity_name: str) -> bool:
            name = (activity_name or "").lower()
            keywords = ["check-in", "check in", "check out", "check-out", "khách sạn", "khach san", "resort", "hotel", "homestay", "nghỉ", "nghi"]
            return any(kw in name for kw in keywords)

        for day in content.get("schedule", []):
            for item in day.get("timeline", []):
                cost = int(item.get("estimated_cost") or 0)
                activity = item.get("activity", "")
                if is_catering(activity):
                    new_catering += cost
                elif is_accommodation(activity):
                    new_venue_rental += cost
                else:
                    new_activities += cost
                    
        bb["catering"] = new_catering
        bb["activities"] = new_activities
        
        if new_venue_rental > 0:
            duration_days = input_matrix.get("duration_days") or 1
            bb["venue_rental"] = new_venue_rental * duration_days
        
        bb["total"] = (
            int(bb.get("venue_rental") or 0) +
            int(bb.get("catering") or 0) +
            int(bb.get("activities") or 0) +
            int(bb.get("transportation") or 0) +
            int(bb.get("contingency") or 0)
        )

    return content

