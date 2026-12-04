"""서울 전체 대중교통 길찾기 (ODsay) + 교통약자 맞춤 안내.

ODsay가 주는 '도보 → 버스/지하철 → 환승 → 도보' 경로를 받아서
- 걷는 시간은 이용자 속도(일반·교통약자·휠체어)로 다시 계산하고
- 종로·중구 안의 걷는 구간은 우리 도보 데이터로 '우회전 후 120m' 같은 자세한 안내를 만들고
- 교통약자는 엘리베이터 위치·저상버스 안내를 붙이고, 걷기·환승이 적은 경로를 앞에 둔다.
"""
import math
from functools import lru_cache

import networkx as nx
import requests

import realtime
import routing
from routing import ELEVATORS, NO_LIFT, WALK_SPEED, _bearing, _compass, _dist

ODSAY_URL = "https://api.odsay.com/v1/api/searchPubTransPathT"

SUBWAY_COLOR = {"1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE",
                "5호선": "#996CAC", "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C",
                "9호선": "#BDB092", "경의중앙선": "#77C4A3", "공항철도": "#0090D2",
                "신분당선": "#D4003B", "수인분당선": "#FABE00", "경춘선": "#0C8E72",
                "우이신설선": "#B0CE18", "신림선": "#6789CA", "GTX-A": "#9A6292"}
BUS_COLOR = {11: "#0068B7", 12: "#53B332", 13: "#F2B70A", 14: "#E60012", 15: "#E60012",
             3: "#53B332", 6: "#0068B7", 26: "#0068B7"}  # 간선 파랑, 지선·마을 초록, 순환 노랑, 광역 빨강


class TransitError(Exception):
    """ODsay를 쓸 수 없을 때 (키 없음, 너무 가까움, 오류)."""


@lru_cache(maxsize=128)
def _odsay(sx, sy, ex, ey):
    key = realtime.secret("ODSAY_KEY")
    if not key:
        raise TransitError("ODsay 키가 없어요.")
    try:
        data = requests.get(ODSAY_URL, params={"SX": sx, "SY": sy, "EX": ex, "EY": ey, "apiKey": key},
                            timeout=12).json()
    except Exception as e:
        raise TransitError(f"길찾기 서버에 연결하지 못했어요 ({e.__class__.__name__}).")
    if "error" in data:
        err = data["error"]
        err = err[0] if isinstance(err, list) else err
        raise TransitError(err.get("msg") or err.get("message") or "길찾기 오류")
    return data["result"]["path"]


# ---------------------------------------------------------------- 걷는 구간
def _walk_leg(p, n, mode, target, hint_m=0):
    """p → n 걷기 안내. p, n: (위도, 경도). 반환: (단계 목록, 실제 거리 m)"""
    speed = WALK_SPEED[mode]
    straight = _dist(*p, *n)
    if straight < 25 and hint_m < 40:
        return [], straight
    if routing.in_area(*p) and routing.in_area(*n):  # 종로·중구: 실제 보행로로 자세히
        walk = routing.get_walk()
        a, b = walk.snap(*p), walk.snap(*n)
        try:
            path = nx.dijkstra_path(walk.G, a, b, weight=walk.weight(mode))
            steps = routing.walk_steps(walk, path, speed)
            if steps:
                steps[0]["text"] = f"{target}까지 걸어가요. " + steps[0]["text"]
                return steps, walk.real_length(path)
        except nx.NetworkXNoPath:
            pass
    meters = hint_m or straight * 1.3  # 데이터 밖: ODsay가 준 거리(없으면 직선의 1.3배)
    d = int(round(meters, -1)) or int(meters)
    return [{"kind": "walk", "meters": meters, "minutes": max(1, round(meters / speed)),
             "text": f"{target}까지 {_compass(_bearing(p[::-1], n[::-1]))} 방향으로 약 {d}m 걸어가세요",
             "coords": [p[::-1], n[::-1]]}], meters


def _lift(station, near, mode):
    """교통약자: 역 엘리베이터 중 near에 가장 가까운 것 (데이터가 있는 종로·중구 역만)."""
    if mode == "일반" or not ELEVATORS.get(station):
        return None
    return min(ELEVATORS[station], key=lambda e: _dist(e["lat"], e["lon"], *near))


def _gate(sp, end, near, mode):
    """역·정류장에 들어가는(end=False)/나오는(end=True) 지점. 반환: ((위도, 경도), 설명)"""
    pre = "end" if end else "start"
    if sp["trafficType"] == 1:
        e = _lift(sp[f"{pre}Name"], near, mode)
        if e:
            return (e["lat"], e["lon"]), e["desc"]
        if sp.get(f"{pre}ExitX"):
            no = sp.get(f"{pre}ExitNo")
            return (sp[f"{pre}ExitY"], sp[f"{pre}ExitX"]), (f"{no}번 출구" if no else None)
    return (sp[f"{pre}Y"], sp[f"{pre}X"]), None


def _line_name(sp):
    if sp["trafficType"] == 1:
        return sp["lane"][0]["name"].replace("수도권 ", "").replace("수인.분당선", "수인분당선")
    return ", ".join(l["busNo"] for l in sp["lane"])


def _stops(sp):
    return [(float(s["x"]), float(s["y"])) for s in sp.get("passStopList", {}).get("stations", [])]


# ---------------------------------------------------------------- 경로 하나 → 안내 단계
def _option(path, origin, dest, mode):
    subs = path["subPath"]
    rides = [s for s in subs if s["trafficType"] in (1, 2)]
    lift = mode != "일반"
    steps, walk_m, ride_min, badges = [], 0.0, 0, []
    cur = (origin["lat"], origin["lon"])
    last_sp = None

    def next_near(i):
        """i번째 이후 처음 타는 곳의 위치 (없으면 도착지) — 어느 출구로 나갈지 고를 때 쓴다."""
        for s in subs[i + 1:]:
            if s["trafficType"] in (1, 2):
                return (s["startY"], s["startX"])
        return (dest["lat"], dest["lon"])

    for i, sp in enumerate(subs):
        t = sp["trafficType"]
        if t == 3:  # 걷기
            nxt = subs[i + 1] if i + 1 < len(subs) else None
            if last_sp and nxt and last_sp["trafficType"] == 1 and nxt["trafficType"] == 1:
                how = " 역 안 엘리베이터 표지판을 따라 이동하세요." if lift else ""
                minutes = sp["sectionTime"] + (3 if lift else 0)
                ride_min += minutes
                steps.append({"kind": "transfer", "meters": 0, "minutes": minutes,
                              "text": f"{nxt['startName']}역에서 {_line_name(nxt)}으로 갈아타세요.{how}",
                              "coords": [(nxt["startX"], nxt["startY"])]})
                continue
            if nxt:
                target_xy, desc = _gate(nxt, False, cur, mode)
                kind = "역" if nxt["trafficType"] == 1 else " 정류장"
                target = f"{nxt['startName']}{kind}" + (f" {desc}" if desc else "")
            else:
                target_xy, target = (dest["lat"], dest["lon"]), dest["name"]
            st, m = _walk_leg(cur, target_xy, mode, target, sp.get("distance", 0))
            steps += st
            walk_m += m
            cur = target_xy
            continue

        name = _line_name(sp)
        stops = _stops(sp) or [(sp["startX"], sp["startY"]), (sp["endX"], sp["endY"])]
        if t == 1:  # 지하철
            color = SUBWAY_COLOR.get(name, "#7A6F95")
            badges.append((name.replace("호선", ""), color))
            _, desc = _gate(sp, False, cur, mode)
            if lift:
                if desc and "엘리베이터" in desc:
                    text = f"{desc}를 타고 승강장으로 내려가세요"
                else:
                    text = NO_LIFT
                place = f"{sp['startName']}역" + (f" {desc}" if desc and "엘리베이터" in desc else "")
                steps.append({"kind": "lift", "meters": 0, "minutes": 2, "text": text, "coords": [cur[::-1]],
                              "place": place})
                ride_min += 2
            nxt_name = sp["passStopList"]["stations"][1]["stationName"] if len(stops) > 1 else sp["endName"]
            door = f" (빠른 하차 {sp['door']})" if sp.get("door") not in (None, "", "null") else ""
            steps.append({"kind": "board", "line": name, "meters": 0, "minutes": sp.get("intervalTime", 6) // 2,
                          "text": f"{sp['startName']}역 {name} 승강장에서 {nxt_name}역 방면 열차를 타세요{door}",
                          "station": sp["startName"], "next": nxt_name,
                          "coords": [(sp["startX"], sp["startY"])]})
            steps.append({"kind": "ride", "line": name, "meters": 0, "minutes": sp["sectionTime"],
                          "text": f"{sp['stationCount']}개 역을 이동해 {sp['endName']}역에서 내리세요 "
                                  f"(약 {sp['sectionTime']}분)", "coords": stops, "color": color})
            out_xy, desc = _gate(sp, True, next_near(i), mode)
            nxt = subs[i + 2] if i + 2 < len(subs) else None
            transfer = nxt is not None and nxt["trafficType"] == 1 and subs[i + 1]["trafficType"] == 3
            if not transfer:
                if lift:
                    text = (f"{sp['endName']}역에서 {desc}를 타고 밖으로 나가세요" if desc and "엘리베이터" in desc
                            else NO_LIFT)
                    place = f"{sp['endName']}역" + (f" {desc}" if desc and "엘리베이터" in desc else "")
                    steps.append({"kind": "lift", "meters": 0, "minutes": 2, "text": text,
                                  "coords": [out_xy[::-1]], "place": place})
                    ride_min += 2
                elif desc:
                    steps.append({"kind": "info", "meters": 0, "minutes": 0,
                                  "text": f"{sp['endName']}역 {desc}로 나가세요", "coords": [out_xy[::-1]]})
                cur = out_xy
            else:
                cur = (sp["endY"], sp["endX"])
        else:  # 버스
            color = BUS_COLOR.get(sp["lane"][0].get("type"), "#7A6F95")
            badges.append((sp["lane"][0]["busNo"], color))
            low = " 교통약자는 저상버스(♿)를 기다렸다 타면 계단 없이 탈 수 있어요." if lift else ""
            steps.append({"kind": "bus_board", "meters": 0, "minutes": sp.get("intervalTime", 8) // 2,
                          "text": f"{sp['startName']} 정류장에서 {name}번 버스를 타세요.{low}",
                          "ars": sp.get("startArsID", "").replace("-", ""), "stop": sp["startName"],
                          "buses": [l["busNo"] for l in sp["lane"]],
                          "coords": [(sp["startX"], sp["startY"])]})
            steps.append({"kind": "bus_ride", "meters": 0, "minutes": sp["sectionTime"],
                          "text": f"{sp['stationCount']}개 정류장을 지나 {sp['endName']}에서 내리세요 "
                                  f"(약 {sp['sectionTime']}분)", "coords": stops, "color": color})
            cur = (sp["endY"], sp["endX"])
        ride_min += sp["sectionTime"] + sp.get("intervalTime", 6) // 2
        last_sp = sp

    steps.append({"kind": "arrive", "meters": 0, "minutes": 0, "text": f"{dest['name']}에 도착했어요",
                  "coords": [(dest["lon"], dest["lat"])]})
    speed = WALK_SPEED[mode]
    minutes = round(ride_min + walk_m / speed)
    transfers = max(0, len(rides) - 1)
    buses = sum(1 for s in rides if s["trafficType"] == 2)
    # 추천 점수: 일반은 시간, 교통약자는 걷기·환승을 무겁게
    cost = minutes if not lift else minutes + walk_m / speed * 0.7 + 8 * transfers + 3 * buses
    kinds = {s["trafficType"] for s in rides}
    summary = {frozenset({1}): "지하철", frozenset({2}): "버스"}.get(frozenset(kinds), "버스+지하철")
    return {"kind": "transit", "minutes": minutes, "meters": walk_m, "transfers": transfers,
            "cost": cost, "steps": steps, "badges": badges, "summary": summary,
            "lines": [b[0] for b in badges],
            "sub": f"{summary} · 걷기 {round(walk_m)}m · 환승 {transfers}회 · {path['info'].get('payment', 0):,}원"}


def _walk_only(origin, dest, mode):
    o, d = (origin["lat"], origin["lon"]), (dest["lat"], dest["lon"])
    steps, m = _walk_leg(o, d, mode, dest["name"])
    speed = WALK_SPEED[mode]
    steps.append({"kind": "arrive", "meters": 0, "minutes": 0, "text": f"{dest['name']}에 도착했어요",
                  "coords": [d[::-1]]})
    minutes = max(1, round(m / speed))
    return {"kind": "walk", "minutes": minutes, "meters": m, "transfers": 0,
            "cost": minutes * (1 if mode == "일반" else 1.5), "steps": steps,
            "badges": [("도보", "#7A6F95")], "summary": "도보", "lines": [],
            "sub": f"걸어서 {round(m)}m"}


def search(origin, dest, mode="일반", max_options=4):
    """출발·도착 장소({name, lat, lon})로 경로 후보를 추천 순서로. ODsay를 못 쓰면 TransitError."""
    straight = _dist(origin["lat"], origin["lon"], dest["lat"], dest["lon"])
    walk_limit = 2000 if mode == "일반" else 800
    options = []
    if straight <= walk_limit:
        options.append(_walk_only(origin, dest, mode))
    try:
        paths = _odsay(round(origin["lon"], 6), round(origin["lat"], 6),
                       round(dest["lon"], 6), round(dest["lat"], 6))
    except TransitError:
        if not options:  # 가까워서 ODsay가 거절한 경우 등: 걷기라도 안내
            if straight <= 3000:
                return [_walk_only(origin, dest, mode)]
            raise
        paths = []
    cands = [_option(p, origin, dest, mode) for p in paths[:12]]
    cands.sort(key=lambda o: o["cost"])
    # 지하철만 / 버스만 / 섞은 경로가 골고루 보이게: 종류별 최선을 먼저 고르고 나머지를 채운다
    best, seen = list(options), set()
    for o in cands:
        if o["summary"] not in seen:
            seen.add(o["summary"])
            best.append(o)
    best.sort(key=lambda o: o["cost"])
    return (best + [o for o in cands if o not in best])[:max_options]
