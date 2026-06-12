"""Additive insertion heuristic for dynamic pickup routing."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from src.common.geo import haversine_km, lat_lon_to_hex, hex_ring, marginal_insertion_cost_km


@dataclass
class Stop:
    stop_id: str
    lat: float
    lon: float
    size_units: int = 0


@dataclass
class TruckCandidate:
    truck_id: int
    lat: float
    lon: float
    remaining_capacity: int
    shift_ends_at: str
    route_version: int
    stops: list[Stop]


@dataclass
class Assignment:
    assigned_truck_id: int
    insertion_index: int
    new_route_array: list[dict[str, Any]]
    expected_route_version: int
    marginal_km: float
    pickup_hex: str


def _parse_route(route_array: Any) -> list[Stop]:
    if route_array is None:
        return []
    if isinstance(route_array, str):
        route_array = json.loads(route_array)
    stops = []
    for item in route_array:
        stops.append(
            Stop(
                stop_id=str(item.get("stop_id", item.get("pickup_id", "stop"))),
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                size_units=int(item.get("size_units", 0)),
            )
        )
    return stops


def feasible(truck: TruckCandidate, size_units: int) -> bool:
    return truck.remaining_capacity >= size_units


def best_insertion(
    trucks: list[TruckCandidate],
    pickup_lat: float,
    pickup_lon: float,
    size_units: int,
    pickup_id: str,
) -> Assignment | None:
    pickup = Stop(stop_id=pickup_id, lat=pickup_lat, lon=pickup_lon, size_units=size_units)
    pickup_hex = lat_lon_to_hex(pickup_lat, pickup_lon)

    best: Assignment | None = None
    for truck in trucks:
        if not feasible(truck, size_units):
            continue
        stops = truck.stops
        positions = list(range(len(stops) + 1))
        for idx in positions:
            prev = (truck.lat, truck.lon) if idx == 0 else (stops[idx - 1].lat, stops[idx - 1].lon)
            nxt = (stops[idx].lat, stops[idx].lon) if idx < len(stops) else (pickup.lat, pickup.lon)
            if idx == len(stops):
                cost = haversine_km(prev[0], prev[1], pickup.lat, pickup.lon)
            else:
                cost = marginal_insertion_cost_km(prev, (pickup.lat, pickup.lon), nxt)

            new_stops = stops[:idx] + [pickup] + stops[idx:]
            new_route = [
                {"stop_id": s.stop_id, "lat": s.lat, "lon": s.lon, "size_units": s.size_units}
                for s in new_stops
            ]
            candidate = Assignment(
                assigned_truck_id=truck.truck_id,
                insertion_index=idx,
                new_route_array=new_route,
                expected_route_version=truck.route_version,
                marginal_km=round(cost, 3),
                pickup_hex=pickup_hex,
            )
            if best is None or candidate.marginal_km < best.marginal_km:
                best = candidate
    return best


def candidate_hexes(lat: float, lon: float, k: int = 1) -> list[str]:
    center = lat_lon_to_hex(lat, lon)
    return hex_ring(center, k)
