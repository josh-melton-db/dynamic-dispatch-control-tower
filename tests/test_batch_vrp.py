"""Unit tests for setup-time batch route optimization."""
from src.solver.batch_vrp import BatchDelivery, BatchTruck, solve_batch_routes


def test_batch_vrp_respects_capacity_and_covers_feasible_deliveries():
    trucks = [
        BatchTruck(1, 39.74, -104.99, 3),
        BatchTruck(2, 39.76, -105.01, 3),
    ]
    deliveries = [
        BatchDelivery("D-1", 39.741, -104.991, 2),
        BatchDelivery("D-2", 39.742, -104.992, 1),
        BatchDelivery("D-3", 39.761, -105.011, 2),
        BatchDelivery("D-4", 39.762, -105.012, 1),
    ]

    plan = solve_batch_routes(trucks, deliveries, time_limit_s=2)

    assigned = {stop["stop_id"] for route in plan.routes.values() for stop in route}
    assert assigned == {d.delivery_id for d in deliveries}
    assert plan.dropped_delivery_ids == []
    for truck in trucks:
        assert plan.planned_load_by_truck[truck.truck_id] <= truck.total_capacity


def test_batch_vrp_drops_over_capacity_delivery():
    trucks = [BatchTruck(1, 39.74, -104.99, 2)]
    deliveries = [
        BatchDelivery("D-1", 39.741, -104.991, 2),
        BatchDelivery("D-2", 39.742, -104.992, 2),
    ]

    plan = solve_batch_routes(trucks, deliveries, time_limit_s=2)

    assigned = {stop["stop_id"] for route in plan.routes.values() for stop in route}
    assert len(assigned) == 1
    assert len(plan.dropped_delivery_ids) == 1
