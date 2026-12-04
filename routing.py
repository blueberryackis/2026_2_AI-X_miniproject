"""길찾기 엔진: 도보 네트워크(종로·중구) + 지하철 노선 + 안내 문구 만들기."""
import math
from functools import lru_cache
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd

DATA = Path(__file__).parent / "data"

# ---------------------------------------------------------------- 장소 데이터
# 역·정류장 좌표는 서울시 공공데이터(prepare_places.py로 만든 data/ 파일)에서 읽어요.
LINES = {  # 호선: 종로·중구 안의 역 순서 (실제 노선 순서 그대로, 구 밖의 역은 뺐어요)
    "1호선": ["서울역", "시청", "종각", "종로3가", "종로5가", "동대문", "동묘앞"],
    "2호선": ["충정로", "시청", "을지로입구", "을지로3가", "을지로4가",
              "동대문역사문화공원", "신당"],
    "3호선": ["독립문", "경복궁", "안국", "종로3가", "을지로3가", "충무로",
              "동대입구", "약수"],
    "4호선": ["혜화", "동대문", "동대문역사문화공원", "충무로", "명동", "회현", "서울역"],
    "5호선": ["서대문", "광화문", "종로3가", "을지로4가", "동대문역사문화공원", "청구"],
    "6호선": ["창신", "동묘앞", "신당", "청구", "약수", "버티고개"],
}
LINE_COLOR = {"1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C",
              "4호선": "#00A5DE", "5호선": "#996CAC", "6호선": "#CD7C2F"}
LANDMARKS = {  # 장소 이름: (위도, 경도)
    "광화문광장": (37.5720, 126.9769), "종묘": (37.5744, 126.9944),
    "탑골공원": (37.5714, 126.9883), "인사동": (37.5743, 126.9858),
    "동대문디자인플라자": (37.5671, 127.0092), "청계광장": (37.5693, 126.9779),
}


def _load_places():
    """반환: STATIONS, BUS_STOPS, PLACES, ALIASES(문장 속 이름 → PLACES의 이름)"""
    st = pd.read_csv(DATA / "stations.csv")
    stations = {r.name: (r.lat, r.lon) for r in st.itertuples(index=False)}
    missing = {n for names in LINES.values() for n in names} - set(stations)
    if missing:
        raise RuntimeError(f"data/stations.csv에 없는 역: {missing} (prepare_places.py 확인)")

    aliases = {}
    for r in st.itertuples(index=False):
        aliases[r.name] = r.name
        if not r.name.endswith("역"):
            aliases[r.name + "역"] = r.name            # '혜화역'도 '혜화'로
        if isinstance(r.alias, str) and len(r.alias) >= 3:
            aliases.setdefault(r.alias, r.name)        # '세종문화회관' → 광화문
    for n in LANDMARKS:
        aliases.setdefault(n, n)

    # 버스정류장: 역 이름과 겹치는 정류장(예: '광화문역')은 역으로 안내한다
    bus = {}
    for r in pd.read_csv(DATA / "bus_stops.csv").itertuples(index=False):
        name = str(r.name).replace(" ", "")
        if name in aliases:
            continue
        bus[name] = (r.lat, r.lon)
        aliases[name] = name
        for part in name.split("."):                   # '종로2가.삼일교' → '삼일교'로도 찾기
            if len(part) >= 3:
                aliases.setdefault(part, name)
    places = {**stations, **LANDMARKS, **bus}
    return stations, bus, places, aliases


STATIONS, BUS_STOPS, PLACES, ALIASES = _load_places()


def _load_elevators():
    """역 이름 → [{lat, lon, desc}]  (data/elevators.csv, 출구 번호는 근처 정류장 이름에서 알아낸 것)"""
    path = DATA / "elevators.csv"
    out = {}
    if not path.exists():
        return out
    for r in pd.read_csv(path).itertuples(index=False):
        if pd.notna(r.exit):
            desc = f"{int(r.exit)}번 출구 엘리베이터"
        elif pd.notna(r.landmark):
            desc = f"{r.side} '{r.landmark}' 정류장 근처 엘리베이터"
        else:
            desc = f"{r.side} 엘리베이터"
        out.setdefault(r.station, []).append({"lat": r.lat, "lon": r.lon, "desc": desc})
    return out


ELEVATORS = _load_elevators()

WALK_SPEED = {"일반": 75, "교통약자": 50, "휠체어": 55}  # m/분
TRANSFER_MIN = {"일반": 4, "교통약자": 7, "휠체어": 7}   # 환승 걷는 시간(분)
WAIT_MIN = 3                                              # 평균 대기시간(분)


# ---------------------------------------------------------------- 도보 그래프
def _dist(lat1, lon1, lat2, lon2):
    """두 지점 사이 거리(m)."""
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class Walk:
    def __init__(self):
        nodes = pd.read_csv(DATA / "nodes.csv")
        edges = pd.read_csv(DATA / "edges.csv")
        self.ids = nodes["id"].to_numpy()
        self.lat = nodes["lat"].to_numpy()
        self.lon = nodes["lon"].to_numpy()
        self.xy = {int(i): (float(a), float(b)) for i, a, b in
                   zip(nodes["id"], nodes["lon"], nodes["lat"])}
        self.G = nx.Graph()
        for r in edges.itertuples(index=False):
            self.G.add_edge(int(r.u), int(r.v), length=r.length,
                            crosswalk=r.crosswalk, overpass=r.overpass,
                            tunnel=r.tunnel)

    def snap(self, lat, lon):
        """가장 가까운 도보 노드 번호."""
        d = (self.lat - lat) ** 2 + ((self.lon - lon) * 0.8) ** 2
        return int(self.ids[int(d.argmin())])

    def weight(self, mode):
        """교통약자·휠체어는 육교·지하도(계단 가능성)를 크게 피한다."""
        avoid = mode != "일반"

        def w(u, v, d):
            f = 30 if (avoid and (d["overpass"] or d["tunnel"])) else 1
            return d["length"] * f
        return w

    def from_point(self, lat, lon, mode):
        """한 지점에서 모든 노드까지의 거리·경로."""
        s = self.snap(lat, lon)
        dist, paths = nx.single_source_dijkstra(self.G, s, weight=self.weight(mode))
        return s, dist, paths

    def real_length(self, path):
        return sum(self.G[a][b]["length"] for a, b in zip(path, path[1:]))


@lru_cache(maxsize=1)
def get_walk():
    return Walk()


# ---------------------------------------------------------------- 걷기 안내 문구
def _bearing(a, b):
    (lon1, lat1), (lon2, lat2) = a, b
    x = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = lat2 - lat1
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def _compass(b):
    names = ["북쪽", "북동쪽", "동쪽", "남동쪽", "남쪽", "남서쪽", "서쪽", "북서쪽"]
    return names[int((b + 22.5) // 45) % 8]


def walk_steps(walk, path, speed):
    """노드 경로를 '우회전 후 120m 직진' 같은 안내 문장으로 바꾼다."""
    if len(path) < 2:
        return []
    groups = []  # 각 묶음: dict(dist, cross, turn, coords, bearing)
    prev_b = None
    for a, b in zip(path, path[1:]):
        e = walk.G[a][b]
        pa, pb = walk.xy[a], walk.xy[b]
        br = _bearing(pa, pb)
        cross = bool(e["crosswalk"])
        turn = 0 if prev_b is None else (br - prev_b + 540) % 360 - 180
        new = (not groups or cross != groups[-1]["cross"] or abs(turn) > 35)
        if new:
            groups.append({"dist": e["length"], "cross": cross, "turn": turn,
                           "coords": [pa, pb], "bearing": br})
        else:
            g = groups[-1]
            g["dist"] += e["length"]
            g["coords"].append(pb)
            g["bearing"] = br
        prev_b = br

    merged = []  # 20m 미만의 짧은 구간은 앞 구간에 합친다
    for g in groups:
        if merged and g["dist"] < 20 and not g["cross"] and not merged[-1]["cross"]:
            merged[-1]["dist"] += g["dist"]
            merged[-1]["coords"] += g["coords"][1:]
        else:
            merged.append(g)

    steps = []
    for i, g in enumerate(merged):
        d = int(round(g["dist"]))
        if g["cross"]:
            text = f"횡단보도를 건너세요 ({d}m)"
        elif i == 0:
            text = f"{_compass(g['bearing'])} 방향으로 {d}m 걸어가세요"
        else:
            t = g["turn"]
            if t > 150 or t < -150:
                turn = "뒤로 돌아"
            elif t > 0:
                turn = "우회전 후"
            else:
                turn = "좌회전 후"
            text = f"{turn} {d}m 직진하세요"
        steps.append({"kind": "walk", "text": text, "meters": d,
                      "minutes": max(1, round(g["dist"] / speed)) if d >= 30 else 0,
                      "coords": g["coords"]})
    return steps


# ---------------------------------------------------------------- 지하철
def _build_subway():
    G = nx.Graph()
    for line, names in LINES.items():
        for a, b in zip(names, names[1:]):
            m = _dist(*STATIONS[a], *STATIONS[b]) * 1.2 / 500  # 시속 약 30km + 정차
            G.add_edge((a, line), (b, line), minutes=max(1.5, m + 0.7), kind="ride")
    by_name = {}
    for line, names in LINES.items():
        for n in names:
            by_name.setdefault(n, []).append((n, line))
    return G, by_name


SUBWAY, STATION_LINES = _build_subway()


def _ride(boarding, alighting, mode):
    """두 역 사이 최적 승차 경로. 반환: (상태 목록, 총 분)"""
    tr = TRANSFER_MIN[mode]
    pen = 0 if mode == "일반" else 8  # 약자는 환승을 더 싫어하게 만든다
    G = SUBWAY.copy()
    for name, states in STATION_LINES.items():
        for i, s1 in enumerate(states):
            for s2 in states[i + 1:]:
                G.add_edge(s1, s2, minutes=tr + pen, kind="transfer")
    G.add_node("S")
    G.add_node("T")
    for s in STATION_LINES[boarding]:
        G.add_edge("S", s, minutes=0, kind="start")
    for s in STATION_LINES[alighting]:
        G.add_edge(s, "T", minutes=0, kind="end")
    path = nx.shortest_path(G, "S", "T", weight="minutes")[1:-1]
    mins = sum(G[a][b]["minutes"] for a, b in zip(path, path[1:]))
    real = mins - sum(pen for a, b in zip(path, path[1:]) if G[a][b]["kind"] == "transfer")
    return path, real


def _legs(path):
    """상태 목록을 '같은 호선으로 이동한 구간'들로 묶는다."""
    legs = []
    for (n1, l1), (n2, l2) in zip(path, path[1:]):
        if l1 == l2:
            if legs and legs[-1]["line"] == l1:
                legs[-1]["stations"].append(n2)
            else:
                legs.append({"line": l1, "stations": [n1, n2]})
    return legs


# ---------------------------------------------------------------- 경로 만들기
def _nearest_stations(lat, lon, k=3, limit=1500):
    ds = sorted((_dist(lat, lon, *c), n) for n, c in STATIONS.items())
    return [(n, d) for d, n in ds[:k] if d <= limit]


NO_LIFT = "엘리베이터 위치 정보가 없는 역이에요. 역 안 엘리베이터 표지판을 따라가거나 역무원에게 도움을 요청하세요."


def _entry(walk, station, dist, lift):
    """역에 들어가거나 나올 지점. 교통약자는 걸어서 가장 가까운 엘리베이터를 고른다.
    반환: (도보 노드, (경도, 위도), 엘리베이터 설명 또는 None)"""
    if lift:
        best = None
        for e in ELEVATORS.get(station, []):
            node = walk.snap(e["lat"], e["lon"])
            if node in dist and (best is None or dist[node] < best[0]):
                best = (dist[node], node, e)
        if best:
            e = best[2]
            return best[1], (e["lon"], e["lat"]), e["desc"]
    return walk.snap(*STATIONS[station]), STATIONS[station][::-1], None


def _station_steps(legs, mode, enter=None, leave=None):
    """enter/leave: 타는 역·내리는 역에서 쓸 (좌표, 엘리베이터 설명). 교통약자 모드에서만 넘긴다."""
    steps = []
    lift = mode != "일반"
    if lift:
        xy, desc = enter
        text = f"{desc}를 타고 승강장으로 내려가세요" if desc else NO_LIFT
        first = legs[0]["stations"][0]
        steps.append({"kind": "lift", "meters": 0, "minutes": 2, "text": text, "coords": [xy],
                      "place": f"{first}역" + (f" {desc}" if desc else "")})
    for i, leg in enumerate(legs):
        st = leg["stations"]
        n = len(st) - 1
        mins = round(sum(SUBWAY[(a, leg["line"])][(b, leg["line"])]["minutes"]
                         for a, b in zip(st, st[1:])))
        if i > 0:
            how = " 역 안 엘리베이터 표지판을 따라 이동하세요." if lift else ""
            steps.append({"kind": "transfer", "line": leg["line"], "meters": 0, "minutes": 0,
                          "text": f"{st[0]}역에서 {leg['line']}으로 환승하세요.{how}",
                          "coords": [STATIONS[st[0]][::-1]]})
        steps.append({"kind": "board", "line": leg["line"], "meters": 0, "minutes": WAIT_MIN,
                      "text": f"{st[0]}역 {leg['line']} 승강장에서 {st[1]}역 방면 열차를 타세요.",
                      "station": st[0], "next": st[1],
                      "coords": [STATIONS[st[0]][::-1]]})
        steps.append({"kind": "ride", "line": leg["line"], "meters": 0, "minutes": mins,
                      "text": f"{n}개 역을 이동해 {st[-1]}역에서 내리세요 (약 {mins}분)",
                      "coords": [STATIONS[s][::-1] for s in st]})
    if lift:
        xy, desc = leave
        last = legs[-1]["stations"][-1]
        text = f"{last}역에서 {desc}를 타고 밖으로 나가세요" if desc else NO_LIFT
        steps.append({"kind": "lift", "meters": 0, "minutes": 2, "text": text, "coords": [xy],
                      "place": f"{last}역" + (f" {desc}" if desc else "")})
    return steps


def in_area(lat, lon, limit=300):
    """종로·중구 도보 데이터 안(가장 가까운 보행 노드가 limit m 이내)인지."""
    walk = get_walk()
    n_lon, n_lat = walk.xy[walk.snap(lat, lon)]
    return _dist(lat, lon, n_lat, n_lon) <= limit


def plan(origin, dest, mode="일반", max_options=3):
    """출발·도착 장소로 경로 후보를 만든다 (추천 순서).
    origin, dest: {"name", "lat", "lon"} (places.resolve 결과)"""
    walk = get_walk()
    speed = WALK_SPEED[mode]
    o_lat, o_lon = origin["lat"], origin["lon"]
    d_lat, d_lon = dest["lat"], dest["lon"]
    o_node, o_dist, o_paths = walk.from_point(o_lat, o_lon, mode)
    d_node, d_dist, d_paths = walk.from_point(d_lat, d_lon, mode)
    mult = 1 if mode == "일반" else 1.5   # 약자는 걷는 시간을 더 무겁게 본다

    options = []
    # 1) 걷기만
    wm = o_paths[d_node] if d_node in o_paths else None
    if wm:
        meters = walk.real_length(wm)
        if meters <= (2500 if mode == "일반" else 1000):
            st = walk_steps(walk, wm, speed)
            options.append({"kind": "walk", "meters": meters, "cost": meters / speed * mult,
                            "minutes": round(meters / speed), "transfers": 0,
                            "steps": st, "summary": "도보", "lines": []})
    # 2) 지하철
    seen = set()
    for b, _ in _nearest_stations(o_lat, o_lon):
        for a, _ in _nearest_stations(d_lat, d_lon):
            if b == a or (b, a) in seen:
                continue
            seen.add((b, a))
            lift = mode != "일반"
            bn, b_xy, b_desc = _entry(walk, b, o_dist, lift)
            an, a_xy, a_desc = _entry(walk, a, d_dist, lift)
            if bn not in o_paths or an not in d_paths:
                continue
            w1 = walk.real_length(o_paths[bn])
            w2 = walk.real_length(d_paths[an][::-1])
            path, ride_min = _ride(b, a, mode)
            legs = _legs(path)
            total = w1 / speed + WAIT_MIN * len(legs) + ride_min + w2 / speed
            cost = (w1 + w2) / speed * mult + WAIT_MIN * len(legs) + ride_min \
                + (0 if mode == "일반" else 8) * (len(legs) - 1)
            steps = []
            if w1 >= 30:
                steps += walk_steps(walk, o_paths[bn], speed)
                where = f"{b}역 {b_desc} 앞에" if b_desc else f"{b}역에"
                steps.append({"kind": "info", "meters": 0, "minutes": 0,
                              "text": f"{where} 도착했어요", "coords": [b_xy]})
            steps += _station_steps(legs, mode, (b_xy, b_desc), (a_xy, a_desc))
            if w2 >= 30:
                steps += walk_steps(walk, d_paths[an][::-1], speed)
            options.append({"kind": "subway", "meters": w1 + w2, "cost": cost,
                            "minutes": round(total), "transfers": len(legs) - 1,
                            "steps": steps, "lines": [l["line"] for l in legs],
                            "summary": " → ".join(l["line"] for l in legs),
                            "board": b, "alight": a})
    options.sort(key=lambda o: o["cost"])
    if mode != "일반":  # 교통약자는 걷는 거리가 긴 후보를 뒤로 미루고, 가능하면 제외한다
        short = [o for o in options if o["meters"] <= 1200]
        options = short or options
    uniq, keys = [], set()
    for o in options:
        k = (o["kind"], tuple(o["lines"]), o.get("board"), o.get("alight"))
        if k not in keys:
            keys.add(k)
            uniq.append(o)
    for o in uniq:
        o["steps"].append({"kind": "arrive", "meters": 0, "minutes": 0,
                           "text": f"{dest['name']}에 도착했어요", "coords": [(d_lon, d_lat)]})
    return uniq[:max_options]
