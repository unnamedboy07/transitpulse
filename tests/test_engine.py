"""Verification suite for the TransitPulse routing engine, data, presets and API.

Run:  pytest -q
"""
import gc
import random
from collections import deque

import pytest
from fastapi.testclient import TestClient

from backend import bmtc_data
from backend.engine import (NetworkParseError, TransitEngine, benchmark,
                            generate_stress_network, parse_network)
from backend.main import app
from backend.presets import get_registry

# ---------------------------------------------------------------------------- helpers
HACK = {"R1": ["A", "B", "C", "D", "E"], "R2": ["D", "F", "G", "H"], "R3": ["H", "I", "J"]}


def validate_journey(eng, res, src, dst, inactive=()):
    """Structural checks that must hold for every successful journey."""
    assert res["status"] == "ok" and res["buses"] == len(res["routes"]) == len(res["legs"]) >= 1
    assert not set(res["routes"]) & set(inactive)
    assert len(res["transfers"]) == res["buses"] - 1
    assert res["legs"][0]["board"] == src and res["legs"][-1]["alight"] == dst
    for i, leg in enumerate(res["legs"]):
        stops = eng.route_to_stops[leg["route"]]
        assert leg["board"] in stops and leg["alight"] in stops
        assert leg["stops"][0] == leg["board"] and leg["stops"][-1] == leg["alight"]
        # the ridden stops are a contiguous run of the route (either direction)
        n = len(leg["stops"])
        runs = [stops[i0:i0 + n] for i0 in range(len(stops) - n + 1)]
        assert leg["stops"] in runs or leg["stops"][::-1] in runs
        if i:
            assert res["legs"][i - 1]["alight"] == leg["board"] == res["transfers"][i - 1]
    assert len(res["steps"]) == res["buses"] + 1
    assert res["steps"][0] == f"Board {res['routes'][0]} at {src}"
    assert res["steps"][-1] == f"Arrive at {dst}"
    assert res["execution_ms"] >= 0


def brute_force_min_buses(routes, src, dst, inactive=()):
    """Independent oracle: 0-1 BFS over (stop, current-route) states."""
    inactive = set(inactive)
    on = {}
    for r, stops in routes.items():
        if r in inactive:
            continue
        for s in stops:
            on.setdefault(s, set()).add(r)
    if src not in on or dst not in on:
        return -1
    best = {}
    dq = deque()
    for r in on[src]:
        best[(src, r)] = 1
        dq.append((src, r))
    ans = None
    while dq:
        s, r = dq.popleft()
        d = best[(s, r)]
        if s == dst:
            return d
        for s2 in routes[r]:                    # keep riding: cost 0
            if best.get((s2, r), 10 ** 9) > d:
                best[(s2, r)] = d
                dq.appendleft((s2, r))
        for r2 in on[s]:                        # change bus: cost 1
            if best.get((s, r2), 10 ** 9) > d + 1:
                best[(s, r2)] = d + 1
                dq.append((s, r2))
    return -1


TRAP = {"LONG-EXPRESS": ["Start"] + [f"Scenic {i}" for i in range(1, 9)] + ["End"],
        "SHORT-1": ["Start", "Hub"], "SHORT-2": ["Hub", "End"]}


@pytest.fixture(scope="module")
def stress():
    """400 routes / 40,000 stop appearances (+ a disconnected island) - built once."""
    return TransitEngine(generate_stress_network(400, 40_000, num_stops=4_000, seed=42))


@pytest.fixture(scope="module")
def hack():
    return TransitEngine(HACK)


@pytest.fixture(scope="module")
def bmtc():
    return get_registry().get("bmtc").engine


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------- index
def test_index_structures_are_prebuilt(hack):
    assert hack.route_to_stops["R1"] == ["A", "B", "C", "D", "E"]
    assert hack.stop_to_routes["D"] == ["R1", "R2"]
    assert hack.stop_to_routes["A"] == ["R1"]
    assert hack.num_routes == 3 and hack.num_stops == 10 and hack.appearances == 12


def test_queries_do_not_rebuild_the_index(monkeypatch):
    eng = TransitEngine(HACK)
    r2s, s2r = eng.route_to_stops, eng.stop_to_routes
    snapshot = ({k: list(v) for k, v in r2s.items()}, {k: list(v) for k, v in s2r.items()})
    monkeypatch.setattr(TransitEngine, "__init__",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("rebuilt!")))
    for _ in range(50):
        assert eng.query("A", "J")["buses"] == 3
    assert eng.route_to_stops is r2s and eng.stop_to_routes is s2r
    assert ({k: list(v) for k, v in r2s.items()}, {k: list(v) for k, v in s2r.items()}) == snapshot


def test_duplicate_stop_in_route_listed_once_in_stop_to_routes():
    eng = TransitEngine({"L": ["A", "B", "C", "A"]})
    assert eng.stop_to_routes["A"] == ["L"]
    assert eng.appearances == 4


# ---------------------------------------------------------------------------- core behaviour
def test_hackathon_example_two_buses(hack):
    res = hack.query("A", "G")
    assert res["buses"] == 2 and res["routes"] == ["R1", "R2"] and res["transfers"] == ["D"]
    assert res["steps"] == ["Board R1 at A", "Change to R2 at D", "Arrive at G"]
    validate_journey(hack, res, "A", "G")


def test_direct_route_is_one_bus(hack):
    res = hack.query("A", "E")
    assert (res["buses"], res["routes"], res["transfers"]) == (1, ["R1"], [])
    assert res["steps"] == ["Board R1 at A", "Arrive at E"]


def test_three_buses_chain(hack):
    res = hack.query("A", "J")
    assert res["buses"] == 3 and res["routes"] == ["R1", "R2", "R3"] and res["transfers"] == ["D", "H"]
    validate_journey(hack, res, "A", "J")


def test_routes_are_bidirectional(hack):
    res = hack.query("J", "A")
    assert res["buses"] == 3 and res["routes"] == ["R3", "R2", "R1"]
    validate_journey(hack, res, "J", "A")
    assert hack.query("E", "A")["legs"][0]["stops"] == ["E", "D", "C", "B", "A"]


def test_execution_ms_reported(hack):
    res = hack.query("A", "J")
    assert isinstance(res["execution_ms"], float) and 0 <= res["execution_ms"] < 15


# ---------------------------------------------------------------------------- edge cases
def test_source_equals_destination_is_zero_bus(hack):
    res = hack.query("C", "C")
    assert res["buses"] == 0 and res["routes"] == [] and res["transfers"] == []
    assert res["status"] == "same_stop" and "0 buses" in res["message"]
    assert hack.query("c", " C ")["buses"] == 0          # case/space-insensitive


def test_same_unknown_stop_is_not_a_zero_bus_trip(hack):
    res = hack.query("Nowhere", "Nowhere")
    assert res["buses"] == -1 and res["reason"] == "unknown_stop"


@pytest.mark.parametrize("a,b", [("A", "ZZZ"), ("ZZZ", "A"), ("", "A"), ("Q", "W")])
def test_unknown_stops(hack, a, b):
    res = hack.query(a, b)
    assert res["buses"] == -1 and res["status"] == "no_journey" and res["reason"] == "unknown_stop"
    assert "No valid journey exists" in res["message"]
    assert res["routes"] == [] and res["transfers"] == [] and res["steps"] == []


def test_disconnected_components():
    eng = TransitEngine({"R1": ["A", "B"], "R2": ["C", "D"]})
    res = eng.query("A", "D")
    assert res["buses"] == -1 and res["reason"] == "disconnected"
    assert "No valid journey exists" in res["message"]


def test_inactive_route_severs_path(hack):
    res = hack.query("A", "G", inactive_routes=["R2"])
    assert res["buses"] == -1 and res["reason"] == "inactive_routes"
    assert "No valid journey exists" in res["message"]
    assert hack.query("A", "E", inactive_routes=["R2"])["buses"] == 1   # unaffected


def test_inactive_source_or_destination_only_route(hack):
    assert hack.query("A", "E", inactive_routes=["R1"])["buses"] == -1
    assert hack.query("I", "J", inactive_routes=["R3"])["buses"] == -1


def test_unknown_inactive_route_names_ignored(hack):
    assert hack.query("A", "G", inactive_routes=["NOPE"])["buses"] == 2


def test_inactive_routes_are_bypassed_for_an_alternative():
    routes = {"FAST": ["A", "B", "C"], "SLOW1": ["A", "X"], "SLOW2": ["X", "C"]}
    eng = TransitEngine(routes)
    assert eng.query("A", "C")["routes"] == ["FAST"]
    res = eng.query("A", "C", inactive_routes={"FAST"})
    assert res["buses"] == 2 and res["routes"] == ["SLOW1", "SLOW2"] and res["transfers"] == ["X"]
    validate_journey(eng, res, "A", "C", {"FAST"})


def test_min_buses_beats_min_stops_trap():
    eng = TransitEngine(TRAP)
    res = eng.query("Start", "End")
    assert res["buses"] == 1 and res["routes"] == ["LONG-EXPRESS"]
    assert res["legs"][0]["hops"] == 9                   # 9 hops by 1 bus beats 2 hops by 2 buses
    res2 = eng.query("Start", "End", ["LONG-EXPRESS"])
    assert res2["buses"] == 2 and res2["routes"] == ["SHORT-1", "SHORT-2"] and res2["transfers"] == ["Hub"]


def test_circular_loop_route():
    eng = TransitEngine({"LOOP": ["A", "B", "C", "D", "A"], "X": ["C", "Z"]})
    res = eng.query("A", "D")
    assert res["buses"] == 1
    assert res["legs"][0]["stops"] == ["A", "D"]         # shortest way round the loop
    res = eng.query("B", "Z")
    assert res["buses"] == 2 and res["transfers"] == ["C"]
    validate_journey(eng, res, "B", "Z")
    assert eng.query("A", "A")["buses"] == 0


def test_equal_transfer_ties_are_deterministic_and_minimal():
    routes = {"P": ["S", "M1", "T"], "Q": ["S", "M2", "T"], "R": ["S", "M3", "T"]}
    eng = TransitEngine(routes)
    first = eng.query("S", "T")
    assert first["buses"] == 1
    for _ in range(20):
        assert eng.query("S", "T")["routes"] == first["routes"]
    two_hop = TransitEngine({"A1": ["S", "H1"], "A2": ["S", "H2"], "B1": ["H1", "T"], "B2": ["H2", "T"]})
    r = two_hop.query("S", "T")
    assert r["buses"] == 2 and r["routes"] in (["A1", "B1"], ["A2", "B2"])
    assert two_hop.query("S", "T")["routes"] == r["routes"]


def test_overlapping_routes_heavy_hub():
    routes = {f"H{i}": ["S", "HUB", f"E{i}"] for i in range(30)}
    routes["TAIL"] = ["E7", "T"]
    eng = TransitEngine(routes)
    res = eng.query("S", "T")
    assert res["buses"] == 2 and res["routes"][1] == "TAIL"
    validate_journey(eng, res, "S", "T")
    # the heavily shared hub is expanded once, not once per overlapping route
    assert res["stats"]["stops_expanded"] <= eng.num_stops


def test_stops_expanded_at_most_once():
    eng = TransitEngine(generate_stress_network(120, 6000, num_stops=500, seed=5))
    rng = random.Random(1)
    stops = list(eng.stop_to_routes)
    for _ in range(50):
        res = eng.query(rng.choice(stops), rng.choice(stops))
        assert res["stats"]["stops_expanded"] <= eng.num_stops
        assert res["stats"]["routes_visited"] <= eng.num_routes


def test_min_buses_matches_brute_force_oracle_on_random_networks():
    rng = random.Random(2024)
    for trial in range(60):
        n_stops = rng.randint(4, 25)
        stops = [f"s{i}" for i in range(n_stops)]
        routes = {}
        for r in range(rng.randint(1, 10)):
            k = rng.randint(2, min(8, n_stops))
            seq = rng.sample(stops, k)
            if rng.random() < 0.2:
                seq.append(seq[0])                      # loop
            routes[f"r{r}"] = seq
        eng = TransitEngine(routes)
        inactive = [r for r in routes if rng.random() < 0.25]
        for _ in range(15):
            a, b = rng.choice(stops), rng.choice(stops)
            res = eng.query(a, b, inactive)
            if a == b:
                served = {s for v in routes.values() for s in v}
                assert res["buses"] == (0 if a in served else -1)   # unserved stop is unknown
                continue
            expect = brute_force_min_buses(routes, a, b, inactive)
            assert res["buses"] == expect, (trial, a, b, routes, inactive)
            if expect > 0:
                validate_journey(eng, res, a, b, inactive)


# ---------------------------------------------------------------------------- parsing
def test_parse_text_formats():
    text = "# comment\nR1: A, B, C\nR2: C -> D -> E\n\nR3: E | F ; G"
    assert parse_network(text) == {"R1": ["A", "B", "C"], "R2": ["C", "D", "E"], "R3": ["E", "F", "G"]}


def test_parse_json_formats():
    d = {"R1": ["A", "B"], "R2": ["B", "C"]}
    import json
    assert parse_network(json.dumps(d)) == d
    assert parse_network(json.dumps({"routes": d})) == d
    assert parse_network(json.dumps([{"name": "R1", "stops": ["A", "B"]}, {"route": "R2", "stops": ["B", "C"]}])) == d


@pytest.mark.parametrize("bad", ["", "   ", "no colon here", "R1: A\nR1: B", "{bad json", "[1,2]", "R1:"])
def test_parse_errors(bad):
    with pytest.raises(NetworkParseError):
        parse_network(bad)


# ---------------------------------------------------------------------------- BMTC dataset
def test_bmtc_dataset_scale_and_tiers():
    assert len(bmtc_data.STOP_COORDS) >= 75
    assert len(bmtc_data.ROUTE_TO_STOPS) >= 48
    assert set(bmtc_data.ROUTE_TIER.values()) == {"KIA", "500-ORR", "Vajra", "Big-10", "Feeder"}
    assert set(bmtc_data.ZONES) == set(bmtc_data.STOP_ZONE.values())     # all 8 zones represented
    assert len(bmtc_data.ZONES) == 8
    for name, (x, y) in bmtc_data.STOP_COORDS.items():
        assert 0 <= x <= 1200 and 0 <= y <= 1000, name


REQUIRED_STOPS = """Majestic (KBS)|KR Market|Shivajinagar|MG Road|Brigade Road|Richmond Circle|Shanthinagar TTMC|
Corporation Circle|Town Hall|Cubbon Park|Cantonment|KR Circle|Jayanagar 4th Block|Jayanagar 9th Block|
Banashankari TTMC|JP Nagar 6th Phase|BTM Layout|Central Silk Board|Agara Junction|HSR Layout (BDA Complex)|
Koramangala (Sony World)|Koramangala (Forum)|Madiwala|Bommanahalli|Electronic City Phase 1|
Electronic City Phase 2|Begur|Bannerghatta National Park|Gottigere|Meenakshi Mall|
Kanakapura Road (Konanakunte)|Uttarahalli|Kumaraswamy Layout|Padmanabhanagar|Indiranagar (100ft Rd)|
Domlur TTMC|HAL Main Gate|Marathahalli Bridge|Kadubeesanahalli|Bellandur|Sarjapur Road (Wipro)|
Mahadevapura|Doddanekkundi|KR Puram Railway Station|Tin Factory|Hoodi|ITPL (Whitefield)|Kadugodi|
Varthur|Dommasandra|CV Raman Nagar|Banaswadi|Kalyan Nagar|Ramamurthy Nagar|Hennur Junction|
Nagavara Junction|Manyata Tech Park|Mekhri Circle|Hebbal Bridge|Esteem Mall|RT Nagar|Hennur|Bagalur|
Yelahanka|Jakkur|Kogilu Cross|Sadahalli Gate|KIA Airport|Malleshwaram|Yeshwanthpur TTMC|
Goraguntepalya|Peenya|Jalahalli Cross|Rajajinagar|Vijayanagar TTMC|Attiguppe|Chandra Layout|
Nagarabhavi|Nayandahalli|Rajarajeshwari Nagar|Kengeri TTMC|Mysore Road Satellite Bus Stand"""

REQUIRED_ROUTES = """KIA-4 KIA-5 KIA-6 KIA-7 KIA-8 KIA-9 KIA-10 KIA-14 KIA-15 500D 500A 500CA 500K 500F 500L 500Q V-500D
V-335E V-365J V-500C V-201R V-356CW V-226M V-401K V-285M V-317G V-333P G-1 G-2 G-3 G-4 G-6 G-7 G-8 G-9 G-10
G-11 G-12 335E MF-1 MF-5 MF-7 MF-12 201R 215H 401K 410 13 25A 171 342F 378""".split()


def test_bmtc_contains_every_required_stop_and_route():
    stops = {s.strip() for s in REQUIRED_STOPS.replace("\n", "").split("|")}
    assert stops <= set(bmtc_data.STOP_COORDS)
    assert set(REQUIRED_ROUTES) <= set(bmtc_data.ROUTE_TO_STOPS)


def test_bmtc_spec_routes_match_brief():
    r = bmtc_data.ROUTE_TO_STOPS
    assert r["500D"] == ["Hebbal Bridge", "Manyata Tech Park", "Nagavara Junction", "Kalyan Nagar", "Tin Factory",
                         "KR Puram Railway Station", "Mahadevapura", "Marathahalli Bridge", "Kadubeesanahalli",
                         "Bellandur", "Agara Junction", "HSR Layout (BDA Complex)", "Central Silk Board"]
    assert r["V-335E"] == ["Majestic (KBS)", "KR Circle", "Richmond Circle", "Domlur TTMC", "HAL Main Gate",
                           "Marathahalli Bridge", "ITPL (Whitefield)", "Kadugodi"]
    for name, ends in {"G-1": ("MG Road", "Kadugodi"), "G-2": ("Brigade Road", "Sarjapur Road (Wipro)"),
                       "G-3": ("Brigade Road", "Electronic City Phase 1"),
                       "G-4": ("Brigade Road", "Bannerghatta National Park"),
                       "G-6": ("Shanthinagar TTMC", "Kengeri TTMC"), "G-7": ("Majestic (KBS)", "Nagarabhavi"),
                       "G-8": ("Majestic (KBS)", "Peenya"), "G-9": ("Majestic (KBS)", "Yelahanka"),
                       "G-10": ("Majestic (KBS)", "Bagalur"), "G-11": ("Majestic (KBS)", "Nagavara Junction"),
                       "G-12": ("Majestic (KBS)", "KR Puram Railway Station")}.items():
        assert (r[name][0], r[name][-1]) == ends, name
    for k in ("KIA-4 KIA-5 KIA-6 KIA-7 KIA-8 KIA-9 KIA-10 KIA-14 KIA-15".split()):
        assert "KIA Airport" in r[k] and bmtc_data.ROUTE_TIER[k] == "KIA"


def test_bmtc_every_stop_served_and_network_connected(bmtc):
    for s in bmtc_data.STOP_COORDS:
        assert s in bmtc.stop_to_routes, f"{s} has no route"
    for routes in bmtc_data.ROUTE_TO_STOPS.values():
        assert len(routes) >= 2 and all(s in bmtc_data.STOP_COORDS for s in routes)
    hub = "Majestic (KBS)"
    for s in bmtc_data.STOP_COORDS:
        assert bmtc.query(hub, s)["buses"] >= 0, s


def test_bmtc_all_pairs_match_oracle_sample(bmtc):
    rng = random.Random(9)
    stops = list(bmtc_data.STOP_COORDS)
    for _ in range(400):
        a, b = rng.choice(stops), rng.choice(stops)
        res = bmtc.query(a, b)
        if a == b:
            assert res["buses"] == 0
            continue
        assert res["buses"] == brute_force_min_buses(bmtc_data.ROUTE_TO_STOPS, a, b)
        validate_journey(bmtc, res, a, b)


def test_bmtc_example_journeys(bmtc):
    assert bmtc.query("Central Silk Board", "KIA Airport")["routes"] == ["KIA-8"]
    res = bmtc.query("Kengeri TTMC", "ITPL (Whitefield)")
    assert res["buses"] == 2
    assert bmtc.query("Dommasandra", "Bannerghatta National Park")["buses"] == 3


@pytest.mark.parametrize("scenario", bmtc_data.SCENARIOS, ids=lambda s: s["id"])
def test_bmtc_disruption_scenarios_never_use_closed_routes(bmtc, scenario):
    closed = set(scenario["close"])
    assert closed <= set(bmtc_data.ROUTE_TO_STOPS)
    stops = list(bmtc_data.STOP_COORDS)
    rng = random.Random(3)
    unreachable = 0
    for _ in range(600):
        a, b = rng.choice(stops), rng.choice(stops)
        res = bmtc.query(a, b, closed)
        if res["buses"] > 0:
            validate_journey(bmtc, res, a, b, closed)
            assert res["buses"] == brute_force_min_buses(bmtc_data.ROUTE_TO_STOPS, a, b, closed)
        elif res["buses"] < 0:
            unreachable += 1
    assert unreachable < 60            # the city stays largely connected under each disruption


def test_bmtc_silk_board_gridlock_forces_detour(bmtc):
    closed = bmtc_data.SCENARIOS[0]["close"]
    before = bmtc.query("Central Silk Board", "KIA Airport")
    after = bmtc.query("Central Silk Board", "KIA Airport", closed)
    assert before["buses"] == 1 and after["buses"] == 2
    assert not set(after["routes"]) & set(closed)


def test_bmtc_disruption_can_sever_a_stop(bmtc):
    # Dommasandra is only served by route 378 - closing it strands the stop
    res = bmtc.query("Dommasandra", "Majestic (KBS)", ["378"])
    assert res["buses"] == -1 and res["reason"] == "inactive_routes"


# ---------------------------------------------------------------------------- scale / performance
def test_stress_network_has_exact_scale():
    net = generate_stress_network(400, 40_000)
    assert len(net) == 400
    assert sum(len(v) for v in net.values()) == 40_000
    assert all(len(set(v)) == len(v) for v in net.values())          # no repeated stop in a route
    assert generate_stress_network(400, 40_000) == net               # deterministic


def test_stress_index_scale(stress):
    st = stress.stats()
    assert st["routes"] == 400 and st["appearances"] == 40_000


def test_400_routes_40000_stops_every_query_under_15ms(stress):
    eng = stress
    gc.collect()
    res = benchmark(eng, queries=400, seed=11)
    assert res["max_ms"] < 15, res
    assert res["journeys_found"] > 0 and res["full_sweep_queries"] > 0
    assert res["index"]["appearances"] == 40_000


def test_full_sweep_worst_case_under_15ms(stress):
    """Unreachable destination: BFS must expand the entire main component."""
    eng = stress
    res = eng.query("Stop 0000", "Island 030")
    assert res["buses"] == -1 and res["reason"] == "disconnected"
    assert res["stats"]["stops_expanded"] >= 3000          # genuinely swept the mainland
    assert min(eng.query("Stop 0000", "Island 030")["execution_ms"] for _ in range(5)) < 15


def test_stress_with_heavy_suspensions_under_15ms(stress):
    eng = stress
    res = benchmark(eng, queries=200, seed=5, inactive_fraction=0.3)
    assert res["max_ms"] < 15, res


def test_queries_scale_with_index_not_with_answer():
    big = TransitEngine(generate_stress_network(400, 40_000, num_stops=1500, seed=1))
    res = big.query("Stop 0001", "Stop 1200")
    validate_journey(big, res, "Stop 0001", "Stop 1200") if res["buses"] > 0 else None
    assert res["execution_ms"] < 15


# ---------------------------------------------------------------------------- API
def test_api_serves_dashboard(client):
    r = client.get("/")
    assert r.status_code == 200 and "TransitPulse" in r.text


def test_api_presets_only_full_bmtc(client):
    data = client.get("/api/presets").json()["presets"]
    assert [p["id"] for p in data] == ["bmtc"]
    p = data[0]
    assert p["stats"]["stops"] >= 75 and p["stats"]["routes"] >= 48 and len(p["scenarios"]) == 3


def test_api_network_payload(client):
    net = client.get("/api/network", params={"id": "bmtc"}).json()
    assert net["render_mode"] == "full" and len(net["routes"]) >= 48 and len(net["stops"]) >= 75
    assert {t["id"] for t in net["tiers"]} == {"KIA", "500-ORR", "Vajra", "Big-10", "Feeder"}
    assert all(r["stops"] for r in net["routes"]) and net["backdrop"]["landmarks"]
    assert client.get("/api/network", params={"id": "stress"}).status_code == 404   # presets removed
    assert client.get("/api/network", params={"id": "nope"}).status_code == 404


def test_api_query_variants(client):
    q = lambda **kw: client.post("/api/query", json={"network_id": "bmtc", **kw}).json()
    ok = q(source="Central Silk Board", destination="KIA Airport")
    assert ok["buses"] == 1 and ok["routes"] == ["KIA-8"]
    assert q(source="MG Road", destination="MG Road")["buses"] == 0
    closed = q(source="Central Silk Board", destination="KIA Airport", inactive_routes=bmtc_data.SCENARIOS[0]["close"])
    assert closed["buses"] == 2 and not set(closed["routes"]) & set(bmtc_data.SCENARIOS[0]["close"])
    assert q(source="Dommasandra", destination="MG Road", inactive_routes=["378"])["buses"] == -1
    bad = q(source="Central Silk Board", destination="Mars")
    assert bad["buses"] == -1 and "No valid journey exists" in bad["message"]
    assert client.post("/api/query", json={"network_id": "zzz", "source": "A", "destination": "B"}).status_code == 404
    assert client.post("/api/query", json={"source": "A"}).status_code == 422


def test_api_custom_network_import_and_query(client):
    r = client.post("/api/network", json={"text": "X1: P, Q, R\nX2: R, S, T"})
    assert r.status_code == 200
    net = r.json()
    assert net["custom"] and net["stats"]["routes"] == 2 and net["stats"]["stops"] == 5
    assert all(0 <= s["x"] <= 1200 and 0 <= s["y"] <= 1000 for s in net["stops"])
    res = client.post("/api/query", json={"network_id": net["id"], "source": "p", "destination": "t"}).json()
    assert res["buses"] == 2 and res["routes"] == ["X1", "X2"] and res["transfers"] == ["R"]
    bad = client.post("/api/network", json={"text": "garbage"})
    assert bad.status_code == 422 and "detail" in bad.json()
    js = client.post("/api/network", json={"text": '{"routes": {"A": ["1","2"], "B": ["2","3"]}}'})
    assert js.status_code == 200


def test_api_large_custom_network_uses_lite_render(client):
    lines = "\n".join(f"R{i}: " + ", ".join(f"s{(i * 7 + k) % 300}" for k in range(20)) for i in range(160))
    net = client.post("/api/network", json={"text": lines}).json()
    assert net["render_mode"] == "lite" and net["routes"][0]["stops"] is None


def test_api_large_custom_network(client):
    lines = "\n".join(f"R{i}: " + ", ".join(f"s{(i * 7 + k) % 300}" for k in range(20)) for i in range(60))
    r = client.post("/api/network", json={"text": lines})
    assert r.status_code == 200 and r.json()["stats"]["stops"] <= 300


def test_api_benchmark(client):
    r = client.get("/api/benchmark", params={"queries": 100}).json()      # default: 400 routes / 40k
    assert r["index"]["appearances"] == 40_000
    b = client.get("/api/benchmark", params={"queries": 100, "network_id": "bmtc"}).json()
    assert b["passed"] and b["index"]["routes"] == 52
    assert r["passed"] and r["index"]["routes"] == 400 and r["max_ms"] < 15
    g = client.get("/api/benchmark", params={"queries": 50, "routes": 400, "appearances": 40000}).json()
    assert g["index"]["appearances"] == 40000 and g["passed"]
    assert client.get("/api/benchmark", params={"routes": 10, "appearances": 5}).status_code == 422
