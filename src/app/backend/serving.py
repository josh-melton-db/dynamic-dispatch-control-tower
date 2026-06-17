"""Model Serving client for dispatch solver."""
from __future__ import annotations

import json
from typing import Any

from databricks.sdk import WorkspaceClient

from src.app.backend import config


def solve_pickup(pickup_id: str, lat: float, lon: float, size_units: int) -> dict[str, Any]:
    w = WorkspaceClient()
    resp = w.serving_endpoints.query(
        name=config.ENDPOINT_NAME,
        dataframe_records=[
            {"pickup_id": pickup_id, "lat": lat, "lon": lon, "size_units": size_units}
        ],
    )
    row = resp.predictions[0]
    payload = row["result"] if isinstance(row, dict) else row
    return json.loads(payload)
