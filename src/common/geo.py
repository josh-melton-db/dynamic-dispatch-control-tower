"""Geospatial helpers for the dispatch demo."""
from __future__ import annotations

import math
from typing import Iterable

import h3

from src.common import config


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def lat_lon_to_hex(lat: float, lon: float, resolution: int = config.H3_RESOLUTION) -> str:
    if hasattr(h3, "latlng_to_cell"):
        return h3.latlng_to_cell(lat, lon, resolution)
    return h3.geo_to_h3(lat, lon, resolution)


def hex_ring(hex_id: str, k: int = 1) -> list[str]:
    if hasattr(h3, "grid_disk"):
        return list(h3.grid_disk(hex_id, k))
    return list(h3.k_ring(hex_id, k))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def advance_along_vector(
    lat: float, lon: float, target_lat: float, target_lon: float, meters: float
) -> tuple[float, float, float]:
    dist_km = haversine_km(lat, lon, target_lat, target_lon)
    if dist_km * 1000 <= meters:
        return target_lat, target_lon, bearing_deg(lat, lon, target_lat, target_lon)
    frac = (meters / 1000.0) / dist_km
    new_lat = lat + (target_lat - lat) * frac
    new_lon = lon + (target_lon - lon) * frac
    return new_lat, new_lon, bearing_deg(lat, lon, target_lat, target_lon)


def marginal_insertion_cost_km(
  prev: tuple[float, float],
  pickup: tuple[float, float],
  nxt: tuple[float, float],
) -> float:
    return (
        haversine_km(*prev, *pickup)
        + haversine_km(*pickup, *nxt)
        - haversine_km(*prev, *nxt)
    )
