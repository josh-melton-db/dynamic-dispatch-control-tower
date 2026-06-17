"""Batch CVRP route initialization for the dispatch demo."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from src.common.geo import haversine_km, lat_lon_to_hex


@dataclass(frozen=True)
class BatchTruck:
    truck_id: int
    lat: float
    lon: float
    total_capacity: int


@dataclass(frozen=True)
class BatchDelivery:
    delivery_id: str
    lat: float
    lon: float
    size_units: int


@dataclass(frozen=True)
class BatchRoutePlan:
    routes: dict[int, list[dict[str, Any]]]
    dropped_delivery_ids: list[str]
    planned_load_by_truck: dict[int, int]


def _distance_matrix(trucks: list[BatchTruck], deliveries: list[BatchDelivery]) -> np.ndarray:
    # Node 0 is a synthetic depot at the fleet centroid. Vehicles still start
    # from their current locations via OR-Tools start nodes.
    lats = [sum(t.lat for t in trucks) / len(trucks), *(t.lat for t in trucks), *(d.lat for d in deliveries)]
    lons = [sum(t.lon for t in trucks) / len(trucks), *(t.lon for t in trucks), *(d.lon for d in deliveries)]
    size = len(lats)
    matrix = np.zeros((size, size), dtype=np.int64)
    for i in range(size):
        for j in range(size):
            if i != j:
                matrix[i, j] = int(round(haversine_km(lats[i], lons[i], lats[j], lons[j]) * 1000))
    return matrix


def solve_batch_routes(
    trucks: list[BatchTruck],
    deliveries: list[BatchDelivery],
    *,
    time_limit_s: int = 20,
) -> BatchRoutePlan:
    """Solve a capacitated initial plan and return Lakebase route JSON payloads."""
    if not trucks:
        return BatchRoutePlan(routes={}, dropped_delivery_ids=[d.delivery_id for d in deliveries], planned_load_by_truck={})
    if not deliveries:
        return BatchRoutePlan(routes={t.truck_id: [] for t in trucks}, dropped_delivery_ids=[], planned_load_by_truck={t.truck_id: 0 for t in trucks})

    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError as exc:  # pragma: no cover - job environment supplies ortools
        raise RuntimeError("ortools is required for batch route initialization") from exc

    n_trucks = len(trucks)
    start_nodes = list(range(1, n_trucks + 1))
    delivery_offset = n_trucks + 1
    end_node = 0
    manager = pywrapcp.RoutingIndexManager(
        n_trucks + len(deliveries) + 1,
        n_trucks,
        start_nodes,
        [end_node] * n_trucks,
    )
    routing = pywrapcp.RoutingModel(manager)
    distance = _distance_matrix(trucks, deliveries)

    def distance_cb(from_index: int, to_index: int) -> int:
        return int(distance[manager.IndexToNode(from_index), manager.IndexToNode(to_index)])

    distance_idx = routing.RegisterTransitCallback(distance_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(distance_idx)

    demands = [0, *([0] * n_trucks), *(d.size_units for d in deliveries)]

    def demand_cb(from_index: int) -> int:
        return int(demands[manager.IndexToNode(from_index)])

    demand_idx = routing.RegisterUnaryTransitCallback(demand_cb)
    routing.AddDimensionWithVehicleCapacity(
        demand_idx,
        0,
        [t.total_capacity for t in trucks],
        True,
        "Capacity",
    )

    drop_penalty = max(1_000_000, int(distance.max()) * 20)
    for node in range(delivery_offset, delivery_offset + len(deliveries)):
        routing.AddDisjunction([manager.NodeToIndex(node)], drop_penalty)

    search = pywrapcp.DefaultRoutingSearchParameters()
    search.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    search.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search.time_limit.seconds = time_limit_s

    solution = routing.SolveWithParameters(search)
    if solution is None:
        raise RuntimeError("No batch route solution found")

    routes: dict[int, list[dict[str, Any]]] = {t.truck_id: [] for t in trucks}
    planned_load_by_truck: dict[int, int] = {t.truck_id: 0 for t in trucks}
    assigned_ids: set[str] = set()

    for vehicle_idx, truck in enumerate(trucks):
        index = routing.Start(vehicle_idx)
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node >= delivery_offset:
                delivery = deliveries[node - delivery_offset]
                routes[truck.truck_id].append(
                    {
                        "stop_id": delivery.delivery_id,
                        "stop_type": "delivery",
                        "lat": delivery.lat,
                        "lon": delivery.lon,
                        "size_units": delivery.size_units,
                        "hex": lat_lon_to_hex(delivery.lat, delivery.lon),
                    }
                )
                planned_load_by_truck[truck.truck_id] += delivery.size_units
                assigned_ids.add(delivery.delivery_id)
            index = solution.Value(routing.NextVar(index))

    dropped = [d.delivery_id for d in deliveries if d.delivery_id not in assigned_ids]
    return BatchRoutePlan(routes=routes, dropped_delivery_ids=dropped, planned_load_by_truck=planned_load_by_truck)
