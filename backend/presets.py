"""Preset loader + network registry.

Every preset is a :class:`NetworkSpec` (routes, map coordinates, tiers, scenarios) paired
with a **pre-built** :class:`~backend.engine.TransitEngine`.  Presets are built once at
start-up; custom (judge-supplied) networks are built once on import and cached, so every
subsequent query only touches the existing index.
"""
from __future__ import annotations

import hashlib
import math
import random
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import bmtc_data
from .engine import TransitEngine, generate_stress_network, parse_network

CANVAS = (1200, 1000)
PALETTE = ["#38bdf8", "#34d399", "#f472b6", "#fbbf24", "#a78bfa", "#fb923c", "#2dd4bf",
           "#f87171", "#a3e635", "#60a5fa", "#e879f9", "#facc15"]
LITE_ROUTE_THRESHOLD = 150          # above this many routes the map does not draw every polyline


@dataclass
class NetworkSpec:
    id: str
    name: str
    description: str
    route_to_stops: Dict[str, List[str]]
    coords: Dict[str, Tuple[float, float]]
    route_tier: Dict[str, str]
    tiers: "OrderedDict[str, Dict[str, str]]"
    scenarios: List[dict] = field(default_factory=list)
    samples: List[Tuple[str, str]] = field(default_factory=list)
    extras: dict = field(default_factory=dict)
    custom: bool = False
    engine: Optional[TransitEngine] = None

    @property
    def render_mode(self) -> str:
        return "lite" if len(self.route_to_stops) > LITE_ROUTE_THRESHOLD else "full"

    def summary(self) -> dict:
        s = self.engine.stats()
        return {"id": self.id, "name": self.name, "description": self.description,
                "custom": self.custom, "stats": s, "scenarios": self.scenarios,
                "samples": [list(p) for p in self.samples]}

    def payload(self) -> dict:
        """Everything the UI needs to draw the network."""
        eng = self.engine
        lite = self.render_mode == "lite"
        routes = []
        for name, stops in eng.route_to_stops.items():
            tier = self.route_tier.get(name, "Network")
            routes.append({
                "name": name, "tier": tier,
                "color": self.extras.get("route_colors", {}).get(name) or self.tiers[tier]["color"],
                "stop_count": len(stops), "first": stops[0] if stops else "",
                "last": stops[-1] if stops else "",
                "stops": None if lite else stops,
            })
        # degree = number of routes through the stop (drives label priority)
        stops = [{"name": s, "x": round(self.coords[s][0], 1), "y": round(self.coords[s][1], 1),
                  "degree": len(eng.stop_to_routes[s])} for s in eng.stop_to_routes]
        return {"id": self.id, "name": self.name, "description": self.description,
                "custom": self.custom, "render_mode": self.render_mode,
                "canvas": list(CANVAS), "stats": eng.stats(),
                "tiers": [{"id": k, **v} for k, v in self.tiers.items()],
                "routes": routes, "stops": stops, "scenarios": self.scenarios,
                "samples": [list(p) for p in self.samples],
                **{k: v for k, v in self.extras.items() if k != "route_colors"}}


# --------------------------------------------------------------------------------------
# layouts
# --------------------------------------------------------------------------------------
def auto_layout(route_to_stops: Dict[str, List[str]], seed: int = 1) -> Dict[str, Tuple[float, float]]:
    """Deterministic layout for networks without coordinates (Fruchterman-Reingold)."""
    stops: List[str] = []
    seen = set()
    edges = set()
    for seq in route_to_stops.values():
        for i, s in enumerate(seq):
            if s not in seen:
                seen.add(s)
                stops.append(s)
            if i:
                a, b = seq[i - 1], s
                if a != b:
                    edges.add((a, b) if a < b else (b, a))
    n = len(stops)
    W, H = CANVAS
    rng = random.Random(seed)
    if n == 0:
        return {}
    if n == 1:
        return {stops[0]: (W / 2, H / 2)}
    if n > 150:
        return {s: (80 + rng.random() * (W - 160), 60 + rng.random() * (H - 120)) for s in stops}
    idx = {s: i for i, s in enumerate(stops)}
    pos = [[W / 2 + 300 * math.cos(2 * math.pi * i / n) + rng.uniform(-20, 20),
            H / 2 + 280 * math.sin(2 * math.pi * i / n) + rng.uniform(-20, 20)] for i in range(n)]
    e = [(idx[a], idx[b]) for a, b in edges]
    k = math.sqrt(W * H / n) * 0.7
    temp = W / 8
    for _ in range(150):
        disp = [[0.0, 0.0] for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
                d = math.hypot(dx, dy) or 0.01
                f = k * k / d
                disp[i][0] += dx / d * f; disp[i][1] += dy / d * f
                disp[j][0] -= dx / d * f; disp[j][1] -= dy / d * f
        for i, j in e:
            dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
            d = math.hypot(dx, dy) or 0.01
            f = d * d / k
            disp[i][0] -= dx / d * f; disp[i][1] -= dy / d * f
            disp[j][0] += dx / d * f; disp[j][1] += dy / d * f
        for i in range(n):
            d = math.hypot(*disp[i]) or 0.01
            step = min(d, temp)
            pos[i][0] += disp[i][0] / d * step
            pos[i][1] += disp[i][1] / d * step
        temp *= 0.96
    xs, ys = [p[0] for p in pos], [p[1] for p in pos]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    sx = (W - 200) / ((x1 - x0) or 1)
    sy = (H - 200) / ((y1 - y0) or 1)
    s = min(sx, sy)
    ox = (W - (x1 - x0) * s) / 2
    oy = (H - (y1 - y0) * s) / 2
    return {stops[i]: (ox + (pos[i][0] - x0) * s, oy + (pos[i][1] - y0) * s) for i in range(n)}


def _palette_color(name: str) -> str:
    return PALETTE[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(PALETTE)]


def _single_tier(label: str = "Network"):
    return OrderedDict([(label, {"label": label, "color": "#38bdf8", "name": label})])


# --------------------------------------------------------------------------------------
# preset builders
# --------------------------------------------------------------------------------------
def build_bmtc() -> NetworkSpec:
    return NetworkSpec(
        id="bmtc", name="Full Bengaluru BMTC (75+ Stops / 48+ Routes)",
        description="City-wide BMTC replica: 82 stops across all 8 BBMP zones and 52 routes in "
                    "5 service tiers (Vayu Vajra, ORR 500-series, Vajra AC, Big-10, Metro Feeder).",
        route_to_stops=bmtc_data.ROUTE_TO_STOPS, coords=dict(bmtc_data.STOP_COORDS),
        route_tier=bmtc_data.ROUTE_TIER, tiers=bmtc_data.TIERS,
        scenarios=bmtc_data.SCENARIOS, samples=bmtc_data.SAMPLE_QUERIES,
        extras=bmtc_data.network_payload_extras())


def build_hackathon() -> NetworkSpec:
    routes = OrderedDict([
        ("R1", ["A", "B", "C", "D", "E"]),
        ("R2", ["D", "F", "G", "H"]),
        ("R3", ["H", "I", "J"]),
    ])
    coords = {"A": (140, 300), "B": (300, 300), "C": (460, 300), "D": (620, 300), "E": (780, 300),
              "F": (730, 450), "G": (840, 570), "H": (960, 660), "I": (1010, 780), "J": (1060, 890)}
    tiers = OrderedDict([("Hackathon", {"label": "Hackathon", "color": "#38bdf8", "name": "Illustrative"})])
    return NetworkSpec(
        id="hackathon", name="Hackathon Example (R1, R2)",
        description="The illustrative example: A\u2192G needs R1 then R2 (change at D). "
                    "R3 extends it so A\u2192J needs three buses.",
        route_to_stops=routes, coords=coords, route_tier={r: "Hackathon" for r in routes}, tiers=tiers,
        scenarios=[{"id": "r2", "name": "Suspend R2", "detail": "Severs A\u2192G", "close": ["R2"]}],
        samples=[("A", "G"), ("A", "J"), ("C", "C"), ("B", "E")])


def build_trap() -> NetworkSpec:
    long_stops = [f"Scenic {i}" for i in range(1, 9)]
    routes = OrderedDict([
        ("LONG-EXPRESS", ["Start"] + long_stops + ["End"]),
        ("SHORT-1", ["Start", "Hub"]),
        ("SHORT-2", ["Hub", "End"]),
    ])
    coords = {"Start": (120, 520), "End": (1080, 520), "Hub": (600, 740)}
    for i, s in enumerate(long_stops):
        t = (i + 1) / 9
        coords[s] = (120 + 960 * t, 520 - 330 * math.sin(math.pi * t))
    tiers = OrderedDict([("Trap", {"label": "Trap", "color": "#fbbf24", "name": "Trap"})])
    spec = NetworkSpec(
        id="trap", name="Min-Buses vs. Min-Stops Trap",
        description="Start\u2192End: a 2-hop shortcut needs TWO buses (SHORT-1 + SHORT-2) while the "
                    "9-hop scenic route needs ONE. A min-stops router fails; min-buses BFS wins. "
                    "Suspend LONG-EXPRESS to watch the fallback to two buses.",
        route_to_stops=routes, coords=coords, route_tier={r: "Trap" for r in routes}, tiers=tiers,
        scenarios=[{"id": "no-direct", "name": "Close LONG-EXPRESS", "detail": "Forces 2 buses",
                    "close": ["LONG-EXPRESS"]},
                   {"id": "no-hub", "name": "Close SHORT-2", "detail": "Direct buses unaffected",
                    "close": ["SHORT-2"]}],
        samples=[("Start", "End"), ("Start", "Hub"), ("Scenic 4", "Hub")])
    return spec


def build_stress() -> NetworkSpec:
    routes = generate_stress_network(400, 40_000, num_stops=4_000, seed=42)
    n = 4_000
    rng = random.Random(3)
    coords = {}
    for j in range(n):
        ang = 2 * math.pi * j / n
        rad = 0.78 + 0.22 * rng.random()
        coords[f"Stop {j:04d}"] = (600 + 540 * rad * math.cos(ang), 500 + 430 * rad * math.sin(ang))
    for k in range(60):                      # the disconnected island sits in the middle
        coords[f"Island {k + 1:03d}"] = (600 + 70 * math.cos(k * 2.4) * math.sqrt(k / 60 + .05),
                                         500 + 70 * math.sin(k * 2.4) * math.sqrt(k / 60 + .05))
    tiers = OrderedDict([("Stress", {"label": "Stress", "color": "#22d3ee", "name": "Synthetic"})])
    return NetworkSpec(
        id="stress", name="400-Route / 40,000-Stop Stress Test",
        description="Synthetic city-scale network: exactly 400 routes and 40,000 stop appearances "
                    "(4,000 mainland stops + a disconnected 60-stop island). Every query must finish in < 15 ms.",
        route_to_stops=routes, coords=coords, route_tier={r: "Stress" for r in routes}, tiers=tiers,
        scenarios=[{"id": "storm", "name": "Suspend 40 routes", "detail": "S001\u2013S040 offline",
                    "close": [f"S{i:03d}" for i in range(1, 41)]}],
        samples=[("Stop 0000", "Stop 2000"), ("Stop 0100", "Stop 3900"),
                 ("Stop 0000", "Island 030"), ("Stop 1000", "Stop 1000")])


# --------------------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------------------
class NetworkRegistry:
    MAX_CUSTOM = 16

    def __init__(self):
        self._specs: "OrderedDict[str, NetworkSpec]" = OrderedDict()
        self._custom: "OrderedDict[str, NetworkSpec]" = OrderedDict()
        for builder in (build_bmtc, build_hackathon, build_trap, build_stress):
            spec = builder()
            spec.engine = TransitEngine(spec.route_to_stops)   # index built exactly once
            self._specs[spec.id] = spec

    def presets(self) -> List[NetworkSpec]:
        return list(self._specs.values())

    def get(self, network_id: str) -> Optional[NetworkSpec]:
        return self._specs.get(network_id) or self._custom.get(network_id)

    def register_custom(self, text: str, name: str = "Custom network") -> NetworkSpec:
        routes = parse_network(text)                      # raises NetworkParseError
        engine = TransitEngine(routes)
        coords = auto_layout(engine.route_to_stops)
        # a stop mentioned in a route is always present in coords by construction
        tier = "Custom"
        spec = NetworkSpec(
            id="custom-" + uuid.uuid4().hex[:8], name=name,
            description="Judge-supplied network (auto-laid-out).",
            route_to_stops=engine.route_to_stops, coords=coords,
            route_tier={r: tier for r in routes},
            tiers=OrderedDict([(tier, {"label": "All routes", "color": "#38bdf8", "name": "Custom"})]),
            custom=True, engine=engine)
        # per-route colours so overlapping custom routes stay distinguishable
        spec.extras = {"route_colors": {r: _palette_color(r) for r in routes}}
        self._custom[spec.id] = spec
        while len(self._custom) > self.MAX_CUSTOM:
            self._custom.popitem(last=False)
        return spec


_registry: Optional[NetworkRegistry] = None


def get_registry() -> NetworkRegistry:
    global _registry
    if _registry is None:
        _registry = NetworkRegistry()
    return _registry
