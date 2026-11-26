"""FastAPI service for TransitPulse.

Run:  uvicorn backend.main:app --reload     ->  http://127.0.0.1:8000
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import NetworkParseError, TransitEngine, benchmark, generate_stress_network
from .presets import get_registry

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"

app = FastAPI(title="TransitPulse - Journey Recommendation System",
              description="Minimum-bus route-level BFS over a pre-indexed route/stop graph.",
              version="1.0.0")
registry = get_registry()          # builds every preset index exactly once at start-up


class QueryRequest(BaseModel):
    network_id: str = Field("bmtc", description="Preset id or id returned by POST /api/network")
    source: str
    destination: str
    inactive_routes: List[str] = Field(default_factory=list)


class CustomNetworkRequest(BaseModel):
    text: str = Field(..., description="'Route: Stop1, Stop2' lines or JSON")
    name: Optional[str] = "Custom network"


def _spec_or_404(network_id: str):
    spec = registry.get(network_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown network '{network_id}'")
    return spec


@app.get("/api/presets")
def list_presets():
    """Available preset networks with index statistics, scenarios and sample queries."""
    return {"presets": [s.summary() for s in registry.presets()]}


@app.get("/api/network")
def get_network(id: str = Query("bmtc", description="network id")):
    """Full drawable network: stops + coordinates, routes, tiers, scenarios."""
    return _spec_or_404(id).payload()


@app.post("/api/network")
def import_network(req: CustomNetworkRequest):
    """Import a custom / unseen network (text or JSON). The index is built once here."""
    try:
        spec = registry.register_custom(req.text, (req.name or "Custom network").strip()[:60])
    except NetworkParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return spec.payload()


@app.post("/api/query")
def run_query(req: QueryRequest):
    """Minimum-bus journey. Always HTTP 200 for valid networks; see ``buses`` / ``status``."""
    spec = _spec_or_404(req.network_id)
    result = spec.engine.query(req.source, req.destination, req.inactive_routes)
    result["network_id"] = spec.id
    result["inactive_routes"] = [r for r in req.inactive_routes if r in spec.engine.route_to_stops]
    return result


@app.get("/api/benchmark")
def run_benchmark(
    queries: int = Query(300, ge=1, le=5000),
    network_id: Optional[str] = Query(None, description="preset/custom id; omit for the 400-route / 40,000-appearance stress network"),
    routes: Optional[int] = Query(None, ge=2, le=5000, description="generate a fresh network"),
    appearances: Optional[int] = Query(None, ge=2, le=500_000),
    inactive_fraction: float = Query(0.0, ge=0.0, le=0.9),
):
    """Benchmark the engine. With ``routes``/``appearances`` a new synthetic network is
    generated and indexed first (its build time is reported separately from query time)."""
    if network_id is None or routes is not None or appearances is not None:
        r = routes or 400
        a = appearances or (40_000 if routes is None else r * 100)
        if a < r:
            raise HTTPException(status_code=422, detail="appearances must be >= routes")
        net = generate_stress_network(r, a, num_stops=max(100, min(a // 10, 20_000)))
        engine = TransitEngine(net)
        label = f"generated {r} routes / {a} appearances"
    else:
        spec = _spec_or_404(network_id)
        engine, label = spec.engine, spec.name
    out = benchmark(engine, queries=queries, inactive_fraction=inactive_fraction)
    out["network"] = label
    return out


@app.exception_handler(Exception)
async def _unhandled(_, exc: Exception):                       # never leak a stack trace to the UI
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {exc}"})


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
