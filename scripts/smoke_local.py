#!/usr/bin/env python3
"""Smoke-test backend imports and insertion solver."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.solver.insertion import Stop, TruckCandidate, best_insertion


def main():
    trucks = [
        TruckCandidate(
            truck_id=1,
            lat=39.74,
            lon=-104.99,
            remaining_capacity=5,
            shift_ends_at="2099-01-01",
            route_version=1,
            stops=[Stop("D-1", 39.75, -104.98)],
        )
    ]
    result = best_insertion(trucks, 39.741, -104.991, 1, "PKG-SMOKE")
    assert result is not None
    print({"smoke": "ok", "assigned_truck_id": result.assigned_truck_id})


if __name__ == "__main__":
    main()
