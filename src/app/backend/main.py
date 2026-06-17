"""FastAPI backend for the Dynamic Dispatch Control Tower."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.app.backend import lakebase, serving

app = FastAPI(title="Dynamic Dispatch Control Tower")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DIST = Path(__file__).resolve().parents[3] / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


class PickupRequest(BaseModel):
    lat: float
    lon: float
    size_units: int = Field(default=1, ge=1, le=10)
    pickup_id: str | None = None


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/reset")
def reset_demo():
    raise HTTPException(
        status_code=501,
        detail="Re-run databricks bundle run dispatch_setup to reseed Lakebase demo state",
    )


@app.get("/api/state")
def get_state():
    try:
        return lakebase.fetch_state()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/pickup")
def create_pickup(req: PickupRequest):
    pickup_id = req.pickup_id or f"PKG-{uuid.uuid4().hex[:8].upper()}"
    for attempt in range(2):
        try:
            assignment = serving.solve_pickup(pickup_id, req.lat, req.lon, req.size_units)
            if assignment.get("error"):
                raise HTTPException(status_code=409, detail=assignment)
            result = lakebase.commit_pickup_assignment(
                pickup_id, req.lat, req.lon, req.size_units, assignment
            )
            return {"assignment": assignment, "commit": result}
        except ValueError as exc:
            if attempt == 0 and str(exc) == "version_conflict":
                continue
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    raise HTTPException(status_code=409, detail="version_conflict_after_retry")


@app.get("/")
def index():
    index_path = DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "Build frontend with npm run build"}


@app.get("/{full_path:path}")
def spa(full_path: str):
    file_path = DIST / full_path
    if file_path.exists() and file_path.is_file():
        return FileResponse(file_path)
    index_path = DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="Not found")
