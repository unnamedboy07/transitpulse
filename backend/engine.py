"""TransitPulse routing engine - route-level BFS on a pre-indexed bipartite graph.

Problem Statement 10 ("The City That Couldn't Find Its Way"): given a bus network,
recommend the journey that boards the **minimum number of buses** (not the minimum
number of stops).

Design
------
* The network is a bipartite graph  routes <-> stops.
* ``TransitEngine.__init__`` builds the index **once**:
      route_to_stops : route -> ordered list of stops
      stop_to_routes : stop  -> list of routes serving that stop
* Every ``query`` runs only against that index (no re-parsing, no re-building).
* BFS runs over *routes*, not stops.  One BFS level == one more bus boarded, so the
  first level in which the destination is reachable is the exact minimum number of
  buses.  ``visited_routes`` (pre-seeded with the suspended routes) guarantees each
  route is enqueued at most once and that suspended services are never used;
  ``visited_stops`` guarantees each stop - however many routes cross it - is expanded
  at most once per query.  Total work per query is O(R + S + A) where A is the total
  number of stop appearances (bounded by the index size, never by the answer length).

Routes are assumed to run in both directions (true for BMTC trunk services); a circular
route simply lists the same stop at both ends.
"""
from __future__ import annotations

import json
import math
import random
import re
import statistics
import time
from collections import OrderedDict
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

NO_JOURNEY_MESSAGE = "No valid journey exists"


class NetworkParseError(ValueError):
    """Raised when a user supplied network (text / JSON) cannot be understood."""


# --------------------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------------------
class TransitEngine:
    """Pre-indexed route/stop graph with a minimum-bus BFS query."""

    def __init__(self, route_to_stops: Dict[str, Sequence[str]]):
        t0 = time.perf_counter()
        self.route_to_stops: Dict[str, List[str]] = OrderedDict()
        for name, stops in route_to_stops.items():
            rname = str(name).strip()
            clean = [str(s).strip() for s in stops if str(s).strip()]
            if not rname:
                raise NetworkParseError("Route names must not be empty")
            if rname in self.route_to_stops:
                raise NetworkParseError(f"Duplicate route name: {rname!r}")
            self.route_to_stops[rname] = clean

        # stop -> routes (each route listed once per stop, network order preserved)
        self.stop_to_routes: Dict[str, List[str]] = {}
        # route -> stop -> positions along the route (only needed to rebuild legs)
        self._positions: Dict[str, Dict[str, List[int]]] = {}
        appearances = 0
        for rname, stops in self.route_to_stops.items():
            pos: Dict[str, List[int]] = {}
            for i, stop in enumerate(stops):
                pos.setdefault(stop, []).append(i)
            self._positions[rname] = pos
            for stop in pos:  # unique stops of this route
                self.stop_to_routes.setdefault(stop, []).append(rname)
            appearances += len(stops)
        self.appearances = appearances
        # case-insensitive stop lookup so judges can type "majestic (kbs)"
        self._lookup: Dict[str, str] = {}
        for stop in self.stop_to_routes:
            self._lookup.setdefault(_norm(stop), stop)
        self.build_ms = (time.perf_counter() - t0) * 1000.0

    # -- introspection ---------------------------------------------------------------
    @property
    def num_routes(self) -> int:
        return len(self.route_to_stops)

    @property
    def num_stops(self) -> int:
        return len(self.stop_to_routes)

    def stats(self) -> Dict[str, float]:
        return {
            "routes": self.num_routes,
            "stops": self.num_stops,
            "appearances": self.appearances,
            "build_ms": round(self.build_ms, 3),
        }

    def resolve_stop(self, name: Optional[str]) -> Optional[str]:
        """Return the canonical stop name for ``name`` (case/space-insensitive) or None."""
        if name is None:
            return None
        return self._lookup.get(_norm(name))

    # -- the query -------------------------------------------------------------------
    def query(self, source: str, destination: str,
              inactive_routes: Optional[Iterable[str]] = None) -> Dict:
        """Find the journey with the strictly minimum number of buses.

        Returns a dict with ``buses`` (int; 0 = already there, -1 = no journey),
        ``routes``, ``transfers``, ``steps``, ``legs`` and ``execution_ms``.
        """
        t0 = time.perf_counter_ns()
        inactive = frozenset(str(r).strip() for r in (inactive_routes or ()))
        src = self.resolve_stop(source)
        dst = self.resolve_stop(destination)

        if src is None or dst is None:
            unknown = [n for n, c in ((source, src), (destination, dst)) if c is None]
            res = self._failure(source, destination, "unknown_stop",
                                "Unknown stop: " + ", ".join(repr(str(u)) for u in unknown))
        elif src == dst:
            res = {
                "status": "same_stop", "buses": 0, "routes": [], "transfers": [], "legs": [],
                "steps": [f"You are already at {src} - no bus needed"],
                "source": src, "destination": dst,
                "message": f"Source and destination are the same stop ({src}): 0 buses needed.",
                "stats": {"routes_visited": 0, "stops_expanded": 0},
            }
        else:
            found, routes_seen, stops_seen = self._bfs(src, dst, inactive)
            if found is None:
                reason, why = "disconnected", "The two stops are not connected by any chain of routes."
                if inactive and self._bfs(src, dst, frozenset())[0] is not None:
                    reason = "inactive_routes"
                    why = "Every path between these stops is severed by suspended routes."
                res = self._failure(src, dst, reason, why)
                res["stats"] = {"routes_visited": routes_seen, "stops_expanded": stops_seen}
            else:
                res = self._build_result(src, dst, found)
                res["stats"] = {"routes_visited": routes_seen, "stops_expanded": stops_seen}
        res["execution_ms"] = round((time.perf_counter_ns() - t0) / 1e6, 4)
        return res

    # -- internals -------------------------------------------------------------------
    def _bfs(self, src: str, dst: str, inactive: frozenset):
        """Route-level BFS. Returns (chain, routes_visited, stops_expanded).

        ``chain`` is [(route, boarding_stop), ...] in travel order, or None.
        """
        stop_to_routes = self.stop_to_routes
        route_to_stops = self.route_to_stops
        visited_routes = set(inactive)           # suspended services are pre-visited
        visited_stops = {src}                    # each stop expanded at most once
        parent: Dict[str, Tuple[Optional[str], str]] = {}   # route -> (prev route, boarding stop)
        dest_routes = {r for r in stop_to_routes[dst] if r not in inactive}
        if not dest_routes:
            return None, 0, 1

        frontier: List[str] = []                 # level 1 = every route serving the source
        for r in stop_to_routes[src]:
            if r in visited_routes:
                continue
            visited_routes.add(r)
            parent[r] = (None, src)
            if r in dest_routes:
                return self._chain(parent, r), len(parent), 1
            frontier.append(r)

        while frontier:                          # each pass == one more bus boarded
            nxt: List[str] = []
            for r in frontier:
                for stop in route_to_stops[r]:
                    if stop in visited_stops:
                        continue
                    visited_stops.add(stop)
                    for r2 in stop_to_routes[stop]:
                        if r2 in visited_routes:
                            continue
                        visited_routes.add(r2)
                        parent[r2] = (r, stop)
                        if r2 in dest_routes:    # first discovery is at the minimum level
                            return self._chain(parent, r2), len(parent), len(visited_stops)
                        nxt.append(r2)
            frontier = nxt
        return None, len(parent), len(visited_stops)

    @staticmethod
    def _chain(parent, last_route):
        chain = []
        r: Optional[str] = last_route
        while r is not None:
            prev, board = parent[r]
            chain.append((r, board))
            r = prev
        chain.reverse()
        return chain

    def _segment(self, route: str, a: str, b: str) -> List[str]:
        """Stops ridden on ``route`` between a and b (shortest ride; handles loops)."""
        stops = self.route_to_stops[route]
        pos = self._positions[route]
        best = min(((i, j) for i in pos[a] for j in pos[b]), key=lambda ij: abs(ij[0] - ij[1]))
        i, j = best
        return stops[i:j + 1] if i <= j else stops[j:i + 1][::-1]

    def _build_result(self, src: str, dst: str, chain) -> Dict:
        legs, transfers, steps = [], [], []
        for k, (route, board) in enumerate(chain):
            alight = chain[k + 1][1] if k + 1 < len(chain) else dst
            ride = self._segment(route, board, alight)
            legs.append({"route": route, "board": board, "alight": alight,
                         "stops": ride, "hops": len(ride) - 1})
            if k == 0:
                steps.append(f"Board {route} at {board}")
            else:
                transfers.append(board)
                steps.append(f"Change to {route} at {board}")
        steps.append(f"Arrive at {dst}")
        n = len(chain)
        return {
            "status": "ok", "buses": n, "routes": [c[0] for c in chain],
            "transfers": transfers, "steps": steps, "legs": legs,
            "source": src, "destination": dst,
            "message": (f"Direct bus: {chain[0][0]}." if n == 1 else
                        f"{n} buses with {n - 1} transfer{'s' if n > 2 else ''}: "
                        + " \u2192 ".join(c[0] for c in chain)),
        }

    @staticmethod
    def _failure(source, destination, reason: str, detail: str) -> Dict:
        return {
            "status": "no_journey", "reason": reason, "buses": -1, "routes": [],
            "transfers": [], "steps": [], "legs": [],
            "source": source, "destination": destination,
            "message": f"{NO_JOURNEY_MESSAGE} - {detail}",
            "stats": {"routes_visited": 0, "stops_expanded": 0},
        }


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).casefold()


# --------------------------------------------------------------------------------------
# Custom network parsing (judge live input)
# --------------------------------------------------------------------------------------
_SPLIT = re.compile(r"\s*(?:,|;|\||->|\u2192|=>)\s*")


def parse_network(text: str) -> Dict[str, List[str]]:
    """Parse either JSON or ``RouteName: Stop1, Stop2, ...`` lines into route_to_stops.

    JSON accepted: {"R1": [..]}, {"routes": {"R1": [..]}}, [{"name": "R1", "stops": [..]}],
    or [["R1", [..]], ...].  Text separators between stops: ``,`` ``;`` ``|`` ``->``.
    """
    text = (text or "").strip()
    if not text:
        raise NetworkParseError("Network is empty")
    routes: Dict[str, List[str]] = OrderedDict()

    def add(name, stops):
        name = str(name).strip()
        if not name:
            raise NetworkParseError("A route has no name")
        if not isinstance(stops, (list, tuple)):
            raise NetworkParseError(f"Route {name!r}: stops must be a list")
        if name in routes:
            raise NetworkParseError(f"Duplicate route name: {name!r}")
        routes[name] = [str(s).strip() for s in stops if str(s).strip()]

    if text[0] in "{[":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise NetworkParseError(f"Invalid JSON: {exc}") from exc
        if isinstance(data, dict) and isinstance(data.get("routes"), (dict, list)):
            data = data["routes"]
        if isinstance(data, dict):
            for k, v in data.items():
                add(k, v)
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    name = item.get("name", item.get("route", item.get("id")))
                    add(name if name is not None else "", item.get("stops", []))
                elif isinstance(item, (list, tuple)) and len(item) == 2:
                    add(item[0], item[1])
                else:
                    raise NetworkParseError("Unsupported JSON route entry: " + repr(item)[:60])
        else:
            raise NetworkParseError("JSON must be an object or a list of routes")
    else:
        for lineno, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            if ":" not in line:
                raise NetworkParseError(f"Line {lineno}: expected 'RouteName: Stop1, Stop2, ...'")
            name, rest = line.split(":", 1)
            add(name, [s for s in _SPLIT.split(rest.strip()) if s])
    if not routes:
        raise NetworkParseError("No routes found")
    if all(len(v) == 0 for v in routes.values()):
        raise NetworkParseError("No stops found")
    return routes


# --------------------------------------------------------------------------------------
# Stress-test generator + benchmark
# --------------------------------------------------------------------------------------
def generate_stress_network(num_routes: int = 400, total_appearances: int = 40_000,
                            num_stops: int = 4_000, seed: int = 42,
                            island_stops: int = 60) -> Dict[str, List[str]]:
    """Deterministic city-scale network with *exactly* ``total_appearances`` stop appearances.

    85% of routes are local services riding a contiguous stretch of a ring of stops;
    15% are express services that skip across the whole city.  The result is a
    small-world network where good journeys need several buses.

    The last route, ``ISLAND`` (``island_stops`` stops named ``Island NNN``), is a
    disconnected component: a query from the mainland to an island stop must sweep the
    *entire* main component before answering "No valid journey exists" - the true BFS
    worst case.  It counts towards both ``num_routes`` and ``total_appearances``.
    """
    if num_routes < 1 or total_appearances < num_routes:
        raise ValueError("need at least one stop per route")
    rng = random.Random(seed)
    island = island_stops if (island_stops > 0 and num_routes > 1
                              and total_appearances > island_stops + num_routes) else 0
    if island:
        num_routes -= 1
        total_appearances -= island
    base, extra = divmod(total_appearances, num_routes)
    routes: Dict[str, List[str]] = OrderedDict()
    for i in range(num_routes):
        length = base + (1 if i < extra else 0)
        length = max(1, min(length, num_stops))
        if rng.random() < 0.85:
            stride = rng.choice((1, 1, 2, 3))
            start = rng.randrange(num_stops)
            idx = [(start + k * stride) % num_stops for k in range(length)]
            if len(set(idx)) < length:           # wrapped onto itself - fall back to stride 1
                idx = [(start + k) % num_stops for k in range(length)]
        else:
            idx = sorted(rng.sample(range(num_stops), length))
        routes[f"S{i + 1:03d}"] = [f"Stop {j:04d}" for j in idx]
    # top up (only when length was clipped) so the total stays exact
    short = total_appearances - sum(len(v) for v in routes.values())
    if short > 0:
        for name in routes:
            if short <= 0:
                break
            have = set(routes[name])
            for j in range(num_stops):
                if short <= 0:
                    break
                s = f"Stop {j:04d}"
                if s not in have:
                    routes[name].append(s)
                    have.add(s)
                    short -= 1
    if island:
        routes["ISLAND"] = [f"Island {k + 1:03d}" for k in range(island)]
    return routes


def benchmark(engine: TransitEngine, queries: int = 200, seed: int = 7,
              inactive_fraction: float = 0.0) -> Dict:
    """Run ``queries`` random queries on an already-built engine and report timings (ms)."""
    rng = random.Random(seed)
    stops = list(engine.stop_to_routes)
    routes = list(engine.route_to_stops)
    inactive = rng.sample(routes, int(len(routes) * inactive_fraction)) if inactive_fraction else []
    times, found, max_buses = [], 0, 0
    worst = None
    # a disconnected stop forces a sweep of the whole main component (the true worst case)
    sweep_stops = [s for s in stops if all(r == "ISLAND" for r in engine.stop_to_routes[s])]
    pairs = [(rng.choice(stops), rng.choice(stops)) for _ in range(queries)]
    if sweep_stops:
        for k in range(0, queries, 4):          # every 4th query is a full sweep
            pairs[k] = (rng.choice(stops), rng.choice(sweep_stops))
    for a, b in pairs:
        res = engine.query(a, b, inactive)
        times.append(res["execution_ms"])
        if res["buses"] > 0:
            found += 1
            max_buses = max(max_buses, res["buses"])
        if worst is None or res["execution_ms"] > worst["ms"]:
            worst = {"source": a, "destination": b, "ms": res["execution_ms"], "buses": res["buses"]}
    times_sorted = sorted(times)
    return {
        "queries": queries, "journeys_found": found, "max_buses": max_buses,
        "avg_ms": round(statistics.fmean(times), 4),
        "median_ms": round(statistics.median(times), 4),
        "p95_ms": round(times_sorted[min(len(times) - 1, math.ceil(0.95 * len(times)) - 1)], 4),
        "max_ms": round(times_sorted[-1], 4),
        "full_sweep_queries": len(range(0, queries, 4)) if sweep_stops else 0,
        "worst_case": worst, "target_ms": 15.0,
        "passed": times_sorted[-1] < 15.0,
        "index": engine.stats(),
    }
