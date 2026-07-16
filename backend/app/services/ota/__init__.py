"""OTA services package."""
from .liteapi import (
    HotelMatch,
    RateInfo,
    search_hotels_near,
    get_hotel_rates,
    match_venue_to_hotel,
    build_booking_link,
    enrich_proposal_ota,
)

__all__ = [
    "HotelMatch",
    "RateInfo",
    "search_hotels_near",
    "get_hotel_rates",
    "match_venue_to_hotel",
    "build_booking_link",
    "enrich_proposal_ota",
]

