"""Bengaluru BMTC dataset: 82 stops on a (0..1200, 0..1000) canvas + 52 routes in 5 tiers.

Coordinates are schematic but geographically faithful: north is up (small y), the CBD
(Majestic / MG Road) sits in the centre, Electronic City at the far south, the airport in
the far north-east, Whitefield/Kadugodi east and Kengeri far west.

The route patterns follow the real corridors (NH-44 airport road, Hosur Road, Outer Ring
Road, Mysore Road, Tumkur Road, Old Madras Road ...).  They are *representative*, not an
official BMTC timetable.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Dict, List, Tuple

CANVAS = (1200, 1000)

# alias, full name, x, y, region, BBMP zone (approximate)
_STOPS: List[Tuple[str, str, int, int, str, str]] = [
    # ---- Central / CBD ------------------------------------------------------------
    ("MAJ", "Majestic (KBS)", 480, 440, "Central / CBD", "West"),
    ("KRM", "KR Market", 485, 520, "Central / CBD", "West"),
    ("SHV", "Shivajinagar", 590, 395, "Central / CBD", "East"),
    ("MGR", "MG Road", 650, 450, "Central / CBD", "East"),
    ("BRG", "Brigade Road", 630, 480, "Central / CBD", "East"),
    ("RCH", "Richmond Circle", 600, 510, "Central / CBD", "South"),
    ("SHT", "Shanthinagar TTMC", 575, 545, "Central / CBD", "South"),
    ("CRC", "Corporation Circle", 545, 485, "Central / CBD", "West"),
    ("TWN", "Town Hall", 515, 500, "Central / CBD", "West"),
    ("CUB", "Cubbon Park", 595, 440, "Central / CBD", "East"),
    ("CNT", "Cantonment", 650, 395, "Central / CBD", "East"),
    ("KRC", "KR Circle", 548, 450, "Central / CBD", "East"),
    # ---- South & South-East -----------------------------------------------------------
    ("JY4", "Jayanagar 4th Block", 525, 600, "South & South-East", "South"),
    ("JY9", "Jayanagar 9th Block", 535, 650, "South & South-East", "South"),
    ("BSK", "Banashankari TTMC", 490, 685, "South & South-East", "South"),
    ("JPN", "JP Nagar 6th Phase", 535, 725, "South & South-East", "South"),
    ("BTM", "BTM Layout", 625, 635, "South & South-East", "Bommanahalli"),
    ("CSB", "Central Silk Board", 685, 665, "South & South-East", "Bommanahalli"),
    ("AGR", "Agara Junction", 715, 610, "South & South-East", "Bommanahalli"),
    ("HSR", "HSR Layout (BDA Complex)", 735, 690, "South & South-East", "Bommanahalli"),
    ("KRS", "Koramangala (Sony World)", 665, 560, "South & South-East", "South"),
    ("KRF", "Koramangala (Forum)", 650, 590, "South & South-East", "South"),
    ("MDW", "Madiwala", 660, 625, "South & South-East", "Bommanahalli"),
    ("BOM", "Bommanahalli", 705, 735, "South & South-East", "Bommanahalli"),
    ("EC1", "Electronic City Phase 1", 765, 830, "South & South-East", "Bommanahalli"),
    ("EC2", "Electronic City Phase 2", 800, 880, "South & South-East", "Bommanahalli"),
    ("BEG", "Begur", 705, 790, "South & South-East", "Bommanahalli"),
    ("BNP", "Bannerghatta National Park", 625, 925, "South & South-East", "Bommanahalli"),
    ("GOT", "Gottigere", 580, 810, "South & South-East", "Bommanahalli"),
    ("MEN", "Meenakshi Mall", 612, 775, "South & South-East", "Bommanahalli"),
    ("KNK", "Kanakapura Road (Konanakunte)", 480, 795, "South & South-East", "South"),
    ("UTH", "Uttarahalli", 435, 745, "South & South-East", "RR Nagar"),
    ("KML", "Kumaraswamy Layout", 450, 695, "South & South-East", "South"),
    ("PAD", "Padmanabhanagar", 470, 640, "South & South-East", "South"),
    # ---- East & Outer Ring Road -------------------------------------------------------
    ("IND", "Indiranagar (100ft Rd)", 700, 440, "East & ORR", "East"),
    ("DOM", "Domlur TTMC", 735, 490, "East & ORR", "East"),
    ("HAL", "HAL Main Gate", 775, 480, "East & ORR", "East"),
    ("MAR", "Marathahalli Bridge", 845, 505, "East & ORR", "Mahadevapura"),
    ("KAD", "Kadubeesanahalli", 845, 565, "East & ORR", "Mahadevapura"),
    ("BEL", "Bellandur", 815, 610, "East & ORR", "Mahadevapura"),
    ("SAR", "Sarjapur Road (Wipro)", 790, 655, "East & ORR", "Mahadevapura"),
    ("MAH", "Mahadevapura", 895, 470, "East & ORR", "Mahadevapura"),
    ("DOD", "Doddanekkundi", 880, 525, "East & ORR", "Mahadevapura"),
    ("KRP", "KR Puram Railway Station", 865, 400, "East & ORR", "Mahadevapura"),
    ("TIN", "Tin Factory", 815, 415, "East & ORR", "Mahadevapura"),
    ("HOO", "Hoodi", 945, 440, "East & ORR", "Mahadevapura"),
    ("ITP", "ITPL (Whitefield)", 995, 430, "East & ORR", "Mahadevapura"),
    ("KGD", "Kadugodi", 1065, 440, "East & ORR", "Mahadevapura"),
    ("VAR", "Varthur", 960, 585, "East & ORR", "Mahadevapura"),
    ("DMS", "Dommasandra", 1025, 705, "East & ORR", "Mahadevapura"),
    ("CVR", "CV Raman Nagar", 790, 445, "East & ORR", "East"),
    ("BAN", "Banaswadi", 770, 365, "East & ORR", "East"),
    ("KLY", "Kalyan Nagar", 740, 330, "East & ORR", "East"),
    ("RMN", "Ramamurthy Nagar", 825, 350, "East & ORR", "East"),
    ("HNJ", "Hennur Junction", 730, 295, "East & ORR", "East"),
    ("NAG", "Nagavara Junction", 690, 285, "East & ORR", "East"),
    ("MAN", "Manyata Tech Park", 650, 255, "East & ORR", "East"),
    # ---- North & Airport corridor ----------------------------------------------------
    ("MEK", "Mekhri Circle", 525, 340, "North & Airport", "West"),
    ("HEB", "Hebbal Bridge", 590, 230, "North & Airport", "Yelahanka"),
    ("EST", "Esteem Mall", 575, 195, "North & Airport", "Yelahanka"),
    ("RTN", "RT Nagar", 575, 320, "North & Airport", "East"),
    ("HEN", "Hennur", 775, 240, "North & Airport", "East"),
    ("BAG", "Bagalur", 860, 150, "North & Airport", "Yelahanka"),
    ("YEL", "Yelahanka", 535, 105, "North & Airport", "Yelahanka"),
    ("JAK", "Jakkur", 600, 150, "North & Airport", "Yelahanka"),
    ("KOG", "Kogilu Cross", 685, 100, "North & Airport", "Yelahanka"),
    ("SAD", "Sadahalli Gate", 765, 60, "North & Airport", "Yelahanka"),
    ("KIA", "KIA Airport", 820, 25, "North & Airport", "Yelahanka"),
    # ---- West & North-West ----------------------------------------------------------
    ("MAL", "Malleshwaram", 485, 385, "West & North-West", "West"),
    ("YPR", "Yeshwanthpur TTMC", 440, 340, "West & North-West", "Dasarahalli"),
    ("GOR", "Goraguntepalya", 400, 280, "West & North-West", "Dasarahalli"),
    ("PEE", "Peenya", 345, 250, "West & North-West", "Dasarahalli"),
    ("JAL", "Jalahalli Cross", 365, 190, "West & North-West", "Dasarahalli"),
    ("RAJ", "Rajajinagar", 420, 420, "West & North-West", "West"),
    ("VJN", "Vijayanagar TTMC", 385, 480, "West & North-West", "West"),
    ("ATT", "Attiguppe", 405, 525, "West & North-West", "West"),
    ("CHL", "Chandra Layout", 345, 505, "West & North-West", "West"),
    ("NGB", "Nagarabhavi", 305, 540, "West & North-West", "RR Nagar"),
    ("NYD", "Nayandahalli", 375, 580, "West & North-West", "RR Nagar"),
    ("RRN", "Rajarajeshwari Nagar", 295, 655, "West & North-West", "RR Nagar"),
    ("KEN", "Kengeri TTMC", 220, 705, "West & North-West", "RR Nagar"),
    ("MYS", "Mysore Road Satellite Bus Stand", 325, 600, "West & North-West", "RR Nagar"),
]

STOP_COORDS: Dict[str, Tuple[int, int]] = OrderedDict((n, (x, y)) for _, n, x, y, _, _ in _STOPS)
STOP_REGION: Dict[str, str] = {n: r for _, n, _, _, r, _ in _STOPS}
STOP_ZONE: Dict[str, str] = {n: z for _, n, _, _, _, z in _STOPS}
_A: Dict[str, str] = {a: n for a, n, *_ in _STOPS}

REGIONS = ["Central / CBD", "South & South-East", "East & ORR", "North & Airport", "West & North-West"]
ZONES = ["Bommanahalli", "Dasarahalli", "East", "Mahadevapura", "RR Nagar", "South", "West", "Yelahanka"]

# tier -> (UI label, colour, description)
TIERS: "OrderedDict[str, Dict[str, str]]" = OrderedDict([
    ("KIA", {"label": "KIA", "color": "#38bdf8", "name": "Vayu Vajra (airport)"}),
    ("500-ORR", {"label": "500-ORR", "color": "#10b981", "name": "Outer Ring Road 500-series"}),
    ("Vajra", {"label": "Vajra", "color": "#f43f5e", "name": "Vajra AC"}),
    ("Big-10", {"label": "Big-10", "color": "#f59e0b", "name": "Big-10 trunk routes"}),
    ("Feeder", {"label": "Feeder", "color": "#a78bfa", "name": "Metro feeder & core ordinary"}),
])


def _r(spec: str) -> List[str]:
    return [_A[a] for a in spec.split()]


_ROUTES: List[Tuple[str, str, str]] = [
    # ---- Vayu Vajra (KIA-*) --------------------------------------------------------
    ("KIA-4", "KIA", "KIA SAD KOG JAK HEB MEK MAL MAJ"),
    ("KIA-5", "KIA", "KIA SAD KOG HEB RTN MAJ"),
    ("KIA-6", "KIA", "KIA SAD HEB MEK MAJ KRM JY4 BSK"),
    ("KIA-7", "KIA", "KIA BAG HEN HNJ BAN SHV MAJ"),
    ("KIA-8", "KIA", "KIA SAD KOG HEB SHV MGR RCH KRF BTM CSB"),
    ("KIA-9", "KIA", "KIA SAD HEB MEK MAJ KRM ATT NYD MYS KEN"),
    ("KIA-10", "KIA", "KIA BAG HEN HNJ KLY RMN KRP MAH HOO ITP"),
    ("KIA-14", "KIA", "KIA SAD HEB SHV MGR SHT MDW BOM EC1"),
    ("KIA-15", "KIA", "KIA BAG HEN HNJ BAN CVR HAL MAR"),
    # ---- Outer Ring Road 500-series ------------------------------------------------
    ("500D", "500-ORR", "HEB MAN NAG KLY TIN KRP MAH MAR KAD BEL AGR HSR CSB"),
    ("500A", "500-ORR", "BSK JY9 BTM CSB AGR BEL KAD MAR"),
    ("500CA", "500-ORR", "KRP MAH MAR KAD BEL AGR CSB"),
    ("500K", "500-ORR", "MAR DOD MAH KRP TIN KLY NAG MAN HEB"),
    ("500F", "500-ORR", "ITP HOO MAH MAR KAD BEL SAR HSR CSB"),
    ("500L", "500-ORR", "YPR GOR PEE JAL HEB MEK MAL YPR"),  # circular loop route
    ("500Q", "500-ORR", "CSB BTM JY9 JPN BSK KML UTH KNK"),
    ("V-500D", "500-ORR", "HEB NAG TIN KRP MAH MAR BEL AGR CSB"),
    # ---- Vajra AC (V-*) ---------------------------------------------------------------
    ("V-335E", "Vajra", "MAJ KRC RCH DOM HAL MAR ITP KGD"),
    ("V-365J", "Vajra", "BSK JY4 SHT RCH MGR IND CVR TIN KRP"),
    ("V-500C", "Vajra", "HEB NAG BAN KRP MAH MAR KAD BEL AGR CSB"),
    ("V-201R", "Vajra", "RMN BAN CVR IND MGR SHV MAJ"),
    ("V-356CW", "Vajra", "CHL ATT VJN MAJ KRC MGR DOM HAL MAR MAH HOO ITP"),
    ("V-226M", "Vajra", "MAR HAL DOM KRS KRF BTM JY9 BSK"),
    ("V-401K", "Vajra", "KEN RRN NGB CHL VJN RAJ MAL MEK HEB"),
    ("V-285M", "Vajra", "MAJ MAL MEK RTN NAG MAN"),
    ("V-317G", "Vajra", "MAJ KRM JY4 JY9 JPN MEN GOT"),
    ("V-333P", "Vajra", "PEE GOR YPR MAL MAJ KRC MGR"),
    # ---- Big-10 trunk routes (G-*) -------------------------------------------------
    ("G-1", "Big-10", "MGR IND DOM HAL MAR MAH HOO ITP KGD"),
    ("G-2", "Big-10", "BRG KRS KRF AGR SAR"),
    ("G-3", "Big-10", "BRG SHT MDW CSB BOM EC1"),
    ("G-4", "Big-10", "BRG SHT JY4 JY9 JPN MEN GOT BNP"),
    ("G-6", "Big-10", "SHT KRM ATT NYD MYS RRN KEN"),
    ("G-7", "Big-10", "MAJ RAJ VJN CHL NGB"),
    ("G-8", "Big-10", "MAJ MAL YPR GOR PEE"),
    ("G-9", "Big-10", "MAJ MAL MEK HEB JAK YEL"),
    ("G-10", "Big-10", "MAJ MEK HEB JAK KOG BAG"),
    ("G-11", "Big-10", "MAJ MAL RTN NAG"),
    ("G-12", "Big-10", "MAJ KRC SHV CNT TIN KRP"),
    # ---- Metro feeder & core ordinary ------------------------------------------------
    ("335E", "Feeder", "MAJ TWN CRC RCH DOM HAL MAR MAH HOO ITP KGD"),
    ("MF-1", "Feeder", "IND DOM HAL CVR"),
    ("MF-5", "Feeder", "KAD MAR DOD MAH"),
    ("MF-7", "Feeder", "JY4 PAD BSK KML UTH"),
    ("MF-12", "Feeder", "EC2 EC1 BEG BOM"),
    ("201R", "Feeder", "RMN BAN KLY HNJ HEN"),
    ("215H", "Feeder", "JAK EST HEB RTN MEK"),
    ("401K", "Feeder", "KEN RRN NGB NYD ATT KRM"),
    ("410", "Feeder", "MDW BTM JY9 JY4 KRM MAJ"),
    ("13", "Feeder", "MAJ TWN CRC KRC CUB MGR"),
    ("25A", "Feeder", "SHV CUB KRC CRC TWN KRM"),
    ("171", "Feeder", "RAJ MAJ CRC RCH KRS KRF MDW"),
    ("342F", "Feeder", "KRF KRS DOM IND CVR BAN"),
    ("378", "Feeder", "DMS VAR KAD MAR"),
]

ROUTE_TO_STOPS: Dict[str, List[str]] = OrderedDict((n, _r(spec)) for n, _, spec in _ROUTES)
ROUTE_TIER: Dict[str, str] = {n: t for n, t, _ in _ROUTES}

# ---- Live disruption scenarios --------------------------------------------------------
SCENARIOS = [
    {"id": "silk-board", "name": "Central Silk Board Gridlock",
     "detail": "Close 500D, V-500D, 500A, KIA-8", "close": ["500D", "V-500D", "500A", "KIA-8"]},
    {"id": "orr-metro", "name": "ORR Metro Construction",
     "detail": "Close 500CA, 500K, V-500C", "close": ["500CA", "500K", "V-500C"]},
    {"id": "majestic", "name": "Majestic Terminal Maintenance",
     "detail": "Close V-335E, 335E, G-4, KIA-9", "close": ["V-335E", "335E", "G-4", "KIA-9"]},
]

SAMPLE_QUERIES = [
    ("Central Silk Board", "KIA Airport"),
    ("Kengeri TTMC", "ITPL (Whitefield)"),
    ("Dommasandra", "Bannerghatta National Park"),
    ("Jalahalli Cross", "Electronic City Phase 2"),
    ("Peenya", "Dommasandra"),
]

# ---- Decorative geography so the SVG reads as Bengaluru -----------------------------------
# (kind, label, cx, cy, rx, ry)
LANDMARKS = [
    ("park", "Cubbon Park", 585, 425, 38, 22),
    ("park", "Lalbagh", 515, 575, 28, 22),
    ("lake", "Hebbal Lake", 610, 262, 22, 10),
    ("lake", "Ulsoor Lake", 680, 470, 14, 10),
    ("lake", "Bellandur Lake", 790, 590, 34, 18),
    ("lake", "Varthur Lake", 930, 560, 30, 15),
    ("lake", "Sankey Tank", 505, 360, 14, 9),
    ("park", "Bannerghatta NP", 560, 940, 80, 28),
]
# Namma Metro lines drawn as faint helper lines (list of stop aliases)
METRO_LINES = [
    ("Purple Line", "#c084fc", "KGD ITP HOO KRP IND MGR MAJ VJN NYD KEN"),
    ("Green Line", "#4ade80", "PEE GOR YPR MAL MAJ KRM JY4 JY9 JPN"),
]
METRO_LINES = [(n, c, _r(s)) for n, c, s in METRO_LINES]
# Outer Ring Road trace (stop aliases, closed loop)
ORR_LOOP = _r("HEB MAN NAG KLY TIN KRP MAH MAR KAD BEL AGR CSB BTM JY9 BSK KNK UTH RRN NGB CHL VJN YPR GOR PEE JAL HEB")


def network_payload_extras() -> dict:
    """Static metadata the UI needs besides routes/stops."""
    return {
        "canvas": list(CANVAS),
        "regions": REGIONS,
        "zones": ZONES,
        "stop_meta": {n: {"region": STOP_REGION[n], "zone": STOP_ZONE[n]} for n in STOP_COORDS},
        "backdrop": {
            "landmarks": [dict(kind=k, label=l, cx=cx, cy=cy, rx=rx, ry=ry)
                          for k, l, cx, cy, rx, ry in LANDMARKS],
            "metro": [dict(name=n, color=c, points=[list(STOP_COORDS[s]) for s in stops])
                      for n, c, stops in METRO_LINES],
            "orr": [list(STOP_COORDS[s]) for s in ORR_LOOP],
        },
    }
