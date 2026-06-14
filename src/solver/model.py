"""Dispatch solver PyFunc — extends lakebase_serving_poc auth pattern."""
from __future__ import annotations

import json
import os

import mlflow
import pandas as pd

from src.common.lakebase_client import LakebaseConnection
from src.solver.insertion import TruckCandidate, best_insertion, candidate_hexes, _parse_route


DEFAULT_CANDIDATE_H3_K = int(os.environ.get("DISPATCH_CANDIDATE_H3_K", "3"))


class DispatchSolver(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        self._db = LakebaseConnection.from_env()

    def predict(self, context, model_input, params=None):
        if hasattr(model_input, "to_dict"):
            records = model_input.to_dict(orient="records")
        elif isinstance(model_input, dict):
            records = model_input.get("dataframe_records") or [model_input]
        else:
            records = list(model_input)

        out = []
        for rec in records or []:
            pickup_id = rec.get("pickup_id", "PKG-UNKNOWN")
            lat = float(rec["lat"])
            lon = float(rec["lon"])
            size_units = int(rec.get("size_units", rec.get("size", 1)))

            hexes = candidate_hexes(lat, lon, k=DEFAULT_CANDIDATE_H3_K)
            trucks = self._hydrate_candidates(hexes)
            assignment = best_insertion(trucks, lat, lon, size_units, pickup_id)
            if assignment is None:
                error = "no_candidate_truck" if len(trucks) == 0 else "no_capacity_feasible_insertion"
                payload = {
                    "pickup_id": pickup_id,
                    "error": error,
                    "candidates_considered": len(trucks),
                    "candidate_h3_k": DEFAULT_CANDIDATE_H3_K,
                }
            else:
                payload = {
                    "pickup_id": pickup_id,
                    "assigned_truck_id": assignment.assigned_truck_id,
                    "insertion_index": assignment.insertion_index,
                    "new_route_array": assignment.new_route_array,
                    "expected_route_version": assignment.expected_route_version,
                    "marginal_km": assignment.marginal_km,
                    "pickup_hex": assignment.pickup_hex,
                }
            out.append(payload)
        return pd.DataFrame({"result": [json.dumps(x) for x in out]})

    def _hydrate_candidates(self, hexes: list[str]) -> list[TruckCandidate]:
        cur = self._db.cursor()
        cur.execute(
            """
            SELECT s.truck_id, s.current_hex, s.total_capacity, s.remaining_capacity, s.shift_ends_at,
                   l.lat, l.lon, r.route_array, r.version
            FROM public.truck_state s
            JOIN public.truck_locations l ON l.truck_id = s.truck_id
            JOIN public.truck_routes r ON r.truck_id = s.truck_id
            WHERE s.status = 'active'
              AND (
                s.current_hex = ANY(%s)
                OR EXISTS (
                  SELECT 1
                  FROM jsonb_array_elements(r.route_array) stop
                  WHERE stop->>'hex' = ANY(%s)
                )
              )
            ORDER BY s.truck_id
            """,
            (hexes, hexes),
        )
        rows = cur.fetchall()
        cur.close()
        trucks = []
        for row in rows:
            trucks.append(
                TruckCandidate(
                    truck_id=row[0],
                    lat=row[5],
                    lon=row[6],
                    total_capacity=row[2],
                    remaining_capacity=row[3],
                    shift_ends_at=str(row[4]),
                    route_version=row[8],
                    stops=_parse_route(row[7]),
                )
            )
        return trucks


mlflow.models.set_model(DispatchSolver())
