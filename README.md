# TransitPulse — Full Bengaluru BMTC Network Edition

**Problem Statement 10 — "The City That Couldn't Find Its Way."**
A journey recommendation system that finds the route with the **minimum number of buses** (not the
minimum number of stops) on a bus network — built around a pure-Python, pre-indexed, route-level BFS
and a dark-mode transit control center with a city-wide Bengaluru BMTC replica.

**Live Testing Link:** https://unnamedthings.qzz.io

```bash
python -m venv .venv && source .venv/bin/activate     # (Windows: .venv\Scripts\activate)
pip install -r requirements.txt
uvicorn backend.main:app --reload                      # → http://127.0.0.1:8000
pytest -q                                              # 59 tests
```

---

## 1. How the engine works (`backend/engine.py`)

The network is a **bipartite graph** of routes and stops, indexed **once** when the engine is built:

| Index | Meaning |
|---|---|
| `route_to_stops` | `route_name → ordered list of stops` |
| `stop_to_routes` | `stop → list of routes that pass through it` |

Queries only read these two dictionaries — nothing is re-parsed or rebuilt (a test monkey-patches the
constructor to prove it).

**Route-level BFS.** Instead of walking stop by stop, the BFS walks *routes*:

1. Level 1 = every active route through the source (one bus boarded).
2. For each route in the frontier, scan its stops; for every **unvisited stop**, look up
   `stop_to_routes[stop]` and enqueue each **unvisited route** with `parent[route] = (previous_route, transfer_stop)`.
3. Each new BFS level = **+1 bus**. The first route that serves the destination is found at the minimum level,
   so the bus count is *exactly* minimal; the parent chain rebuilds `routes`, `transfers`, `steps`.

* `visited_routes` is **pre-populated with `inactive_routes`**, so suspended services are bypassed with zero
  extra branches in the hot loop.
* `visited_stops` guarantees a hub shared by dozens of overlapping routes is expanded **at most once per query**.
* Destination routes are precomputed per query, giving an O(1) early exit on discovery.

### Response contract

```jsonc
{ "status": "ok",                 // ok | same_stop | no_journey
  "buses": 2,                     // 0 = already there, -1 = no valid journey
  "routes": ["500CA", "KIA-10"],
  "transfers": ["KR Puram Railway Station"],
  "steps": ["Board 500CA at Central Silk Board",
            "Change to KIA-10 at KR Puram Railway Station",
            "Arrive at KIA Airport"],
  "legs": [{"route": "500CA", "board": "...", "alight": "...", "stops": [...], "hops": 6}],
  "execution_ms": 0.0144,         // perf_counter_ns around the whole query
  "message": "2 buses with 1 transfer: 500CA → KIA-10",
  "stats": {"routes_visited": 5, "stops_expanded": 2} }
```

| Edge case | Result |
|---|---|
| `source == destination` | `buses: 0`, empty routes/transfers, "0 buses needed" message |
| Unknown stop | `buses: -1`, `reason: unknown_stop`, "No valid journey exists …" |
| Disconnected components | `buses: -1`, `reason: disconnected` |
| Path severed by suspensions | `buses: -1`, `reason: inactive_routes` (a second BFS ignoring closures proves it) |
| Loop route (`A,B,C,A`) | Stop listed once per route in the index; ride segment is the shortest way round |
| Equal-transfer ties | Deterministic: first route in network order wins (same answer every run) |
| Overlapping routes | Hub expanded once; checked against a brute-force oracle in the tests |

Routes are assumed bidirectional (true for BMTC trunk services). Stop lookup is case/whitespace-insensitive.

### Complexity

Let **R** = routes, **S** = distinct stops, **A** = total stop appearances (Σ route lengths).

| Phase | Cost |
|---|---|
| Build index (once) | **O(A)** time and space |
| One query | **O(R + S + A)** worst case — every route enqueued ≤ once (`visited_routes`), every stop expanded ≤ once (`visited_stops`), and each route's stop list is scanned only when dequeued. It is **independent of the answer length and of how many routes overlap** at a hub |
| Path reconstruction | O(buses × route length) |
| Memory | O(A) |

At the maximum scale (R = 400, A = 40 000) the worst case is a full sweep of ≈ 40 000 appearances:
**≈ 1.5 ms** measured here (unreachable-island query, whole mainland swept); typical queries finish in tens of
microseconds. The requirement is < 15 ms.

---

## 2. Project layout

```
backend/
  engine.py      pure BFS engine, custom-network parser, stress generator + benchmark
  bmtc_data.py   82 stops (8 BBMP zones) on a 1200×1000 canvas + 52 routes in 5 tiers
  presets.py     Full BMTC preset loader / network registry / auto-layout for judge-imported networks
  main.py        FastAPI: /api/presets /api/network /api/query /api/benchmark, serves the UI
static/index.html  Tailwind + vanilla JS dashboard with zoomable SVG map
tests/test_engine.py   59 pytest tests
```

### REST API

| Endpoint | Purpose |
|---|---|
| `GET /api/presets` | The Full Bengaluru BMTC preset with index stats, scenarios, sample queries |
| `GET /api/network?id=bmtc` | Drawable network (stops + coords, routes, tiers, backdrop) |
| `POST /api/network` `{text}` | Import a custom network (text or JSON); index built once, returns an id |
| `POST /api/query` `{network_id, source, destination, inactive_routes}` | Minimum-bus journey |
| `GET /api/benchmark?queries=300` | Timing stats on a freshly generated 400-route / 40,000-appearance network (or `&network_id=bmtc`, `&routes=..&appearances=..`) |

Interactive docs at `/docs`.

### Custom network format (judge live input)

```
# RouteName: Stop1, Stop2, Stop3            (also accepts  ->  ;  |  as separators)
R1: Majestic, Shivajinagar, Hebbal, Yelahanka
R2: Hebbal, Airport
Loop-1: Yelahanka, Jakkur, Hebbal, Yelahanka
```
or JSON: `{"R1": ["A","B"], "R2": ["B","C"]}`, `{"routes": {...}}`, `[{"name":"R1","stops":[...]}]`.

---

## 3. The Bengaluru BMTC dataset

* **82 stops** across Central/CBD, South & South-East, East & ORR, North & Airport, and West & North-West, with
  every stop tagged with its (approximate) **BBMP zone** — all 8 zones are represented.
* **52 routes** in 5 colour-coded tiers: Vayu Vajra `KIA-*` (9), ORR `500*` (8), Vajra AC `V-*` (10),
  Big-10 `G-*` (11), Metro Feeder / core ordinary (14).
* Schematic geography (Cubbon Park, Lalbagh, lakes, Namma Metro lines, ORR ring) is drawn as a faint backdrop.
* Route patterns follow the real corridors but are representative, not an official BMTC timetable.

**Live disruption scenarios:** *Central Silk Board Gridlock* (500D, V-500D, 500A, KIA-8) ·
*ORR Metro Construction* (500CA, 500K, V-500C) · *Majestic Terminal Maintenance* (V-335E, 335E, G-4, KIA-9).

---

## 4. Team module ownership

| # | Member | Module | Files |
|---|---|---|---|
| 1 | B Maadhu Tejas | Core BFS engine | `backend/engine.py`, `backend/__init__.py`, `requirements.txt`, `.gitignore` |
| 2 | Deekshith Naik | BMTC dataset & presets | `backend/bmtc_data.py`, `backend/presets.py` |
| 3 | Akshay R | FastAPI backend & interactive SVG map UI | `backend/main.py`, `static/index.html` |
| 4 | Bharat D | Tests, benchmark & documentation | `tests/test_engine.py`, `README.md` |

---

## 5. Live demo walkthrough for judges (≈ 5 minutes)

1. **Launch** — `uvicorn backend.main:app --reload`, open `http://127.0.0.1:8000`. Point at the header:
   *82 stops · 52 routes · 376 appearances · index built once in ~0.2 ms*.
2. **The headline query** — `Central Silk Board → KIA Airport` loads by default: **1 bus (KIA-8)**, query time in
   microseconds, glowing journey on the map. Scroll-zoom to reveal local stop names; click *Fit / Reset*.
3. **Disruption** — click **Central Silk Board Gridlock**. KIA-8, 500D, V-500D and 500A turn dashed red;
   the card now says **2 buses** (500CA → KIA-10 at KR Puram) with an *Impact: 1 → 2 buses* banner.
4. **Toggle live** — search `KIA` in the closure list and flip routes; the journey recomputes instantly.
5. **Edge cases** — query `MG Road → MG Road` (0 buses). Type a nonsense stop (structured "No valid journey
   exists"). Close `378` and query `Dommasandra → Majestic (KBS)` to show a stop severed by a suspension.
6. **Min-buses vs. min-stops** — paste into *Judge live input*: `LONG: Start, S1, S2, S3, S4, S5, End` /
   `SH1: Start, Hub` / `SH2: Hub, End`, query `Start → End`: the 1-bus long route beats the 2-hop 2-bus shortcut.
7. **Unseen network** — paste the judge's own routes into *Judge live input* → *Load custom network* and
   query any pair; the engine indexes once, answers instantly, and auto-lays out a map.
8. **Scale** — click **⚡ 400-route / 40k-stop benchmark** (avg well under 1 ms, max a few ms vs. the 15 ms
   budget; the synthetic network includes a disconnected island that forces full-sweep worst cases).
9. **Proof** — `pytest -q`: 59 tests incl. a brute-force oracle on 900 random network queries.

---

## 6. Testing

`pytest -q` covers: index structure & no-rebuild, the hackathon example, direct/2/3-bus journeys,
bidirectional rides, `source == destination`, unknown stops, disconnected graphs, inactive routes
(sever / bypass), min-buses vs. min-stops trap, loop routes, equal-transfer ties, overlapping hubs,
`visited_stops` bound, an independent 0-1-BFS oracle on random networks, parser formats/errors,
BMTC dataset completeness and every disruption scenario (never uses a closed route, matches the oracle),
the exact 400-route / 40 000-appearance stress network (every query < 15 ms, including the full-sweep worst
case and 30 % suspended routes), and the REST API.
