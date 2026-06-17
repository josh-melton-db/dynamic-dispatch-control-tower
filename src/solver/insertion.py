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
    stop_type: str = "delivery"
    hex: str | None = None


@dataclass
class TruckCandidate:
    truck_id: int
    lat: float
    lon: float
    total_capacity: int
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
                stop_type=str(item.get("stop_type", "pickup" if str(item.get("stop_id", "")).startswith("PKG-") else "delivery")),
                hex=item.get("hex"),
            )
        )
    return stops


def feasible(truck: TruckCandidate, size_units: int) -> bool:
    return truck.remaining_capacity >= size_units


def _stop_to_dict(stop: Stop) -> dict[str, Any]:
    return {
        "stop_id": stop.stop_id,
        "stop_type": stop.stop_type,
        "lat": stop.lat,
        "lon": stop.lon,
        "size_units": stop.size_units,
        "hex": stop.hex or lat_lon_to_hex(stop.lat, stop.lon),
    }


def route_capacity_feasible(truck: TruckCandidate, stops: list[Stop]) -> bool:
    open_capacity = truck.remaining_capacity
    for stop in stops:
        if stop.stop_type == "delivery":
            open_capacity = min(truck.total_capacity, open_capacity + stop.size_units)
        else:
            open_capacity -= stop.size_units
        if open_capacity < 0 or open_capacity > truck.total_capacity:
            return False
    return True


def best_insertion(
    trucks: list[TruckCandidate],
    pickup_lat: float,
    pickup_lon: float,
    size_units: int,
    pickup_id: str,
) -> Assignment | None:
    pickup_hex = lat_lon_to_hex(pickup_lat, pickup_lon)
    pickup = Stop(
        stop_id=pickup_id,
        lat=pickup_lat,
        lon=pickup_lon,
        size_units=size_units,
        stop_type="pickup",
        hex=pickup_hex,
    )

    best: Assignment | None = None
    for truck in trucks:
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
            if not route_capacity_feasible(truck, new_stops):
                continue
            new_route = [
                _stop_to_dict(s)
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
