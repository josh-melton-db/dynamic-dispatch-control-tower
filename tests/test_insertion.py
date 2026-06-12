"""Unit tests for the insertion heuristic."""
from src.solver.insertion import Stop, TruckCandidate, best_insertion


def test_picks_lowest_marginal_cost_truck():
    trucks = [
        TruckCandidate(
            truck_id=1,
            lat=39.74,
            lon=-104.99,
            remaining_capacity=10,
            shift_ends_at="2099-01-01T00:00:00Z",
            route_version=1,
            stops=[Stop("A", 39.75, -104.98)],
        ),
        TruckCandidate(
            truck_id=2,
            lat=39.80,
            lon=-105.05,
            remaining_capacity=10,
            shift_ends_at="2099-01-01T00:00:00Z",
            route_version=1,
            stops=[],
        ),
    ]
    result = best_insertion(trucks, 39.741, -104.991, 2, "PKG-1")
    assert result is not None
    assert result.assigned_truck_id == 1


def test_rejects_infeasible_capacity():
    trucks = [
        TruckCandidate(
            truck_id=1,
            lat=39.74,
            lon=-104.99,
            remaining_capacity=0,
            shift_ends_at="2099-01-01T00:00:00Z",
            route_version=1,
            stops=[],
        )
    ]
    assert best_insertion(trucks, 39.741, -104.991, 2, "PKG-2") is None
