"""
PostGIS geo helpers shared between scraper deduplication and any future
search-by-radius / sort-by-distance queries.
"""
from geoalchemy2 import Geography
from geoalchemy2.functions import ST_DWithin
from sqlalchemy import cast
from sqlalchemy.sql.elements import ColumnElement


def geog_point(lat: float, lon: float) -> ColumnElement:
    """Build a PostGIS geography point literal from lat/lon (WGS84, SRID 4326)."""
    return cast(f"SRID=4326;POINT({lon} {lat})", Geography(geometry_type="POINT", srid=4326))


def within_radius(location_column: ColumnElement, lat: float, lon: float, radius_meters: float) -> ColumnElement:
    """SQL predicate: is `location_column` within `radius_meters` of (lat, lon)?

    Uses PostGIS ST_DWithin on a geography column — accurate (great-circle
    distance, no latitude-dependent skew) and able to use a GiST index,
    unlike a naive lat/lon bounding-box comparison.
    """
    return ST_DWithin(location_column, geog_point(lat, lon), radius_meters)
