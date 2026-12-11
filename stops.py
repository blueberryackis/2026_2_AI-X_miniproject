"""내 위치 주변 버스정류장 찾기 (전국).

도착 정보: 국토교통부 TAGO '정류소별 도착 예정 정보' API (국토교통부_(TAGO)_버스도착정보)

찾는 순서:
1. 국토교통부 TAGO '좌표 기반 근접 정류소' API: 공공데이터포털에서
   '국토교통부_(TAGO)_버스정류소정보'를 활용신청하면 DATA_GO_KEY로 쓸 수 있어요.
2. 앱에 저장된 정류장 목록
   - data/sejong_bus_stops.csv: 세종 (OpenStreetMap, prepare_sejong.py로 받음)
   - data/bus_stops.csv: 서울 종로·중구 (서울시)
"""
import csv
import math
import time
from functools import lru_cache
from pathlib import Path

import requests

import realtime

TAGO_URL = "http://apis.data.go.kr/1613000/BusSttnInfoInqireService/getCrdntPrxmtSttnList"
ARRIVAL_URL = "http://apis.data.go.kr/1613000/ArvlInfoInqireService/getSttnAcctoArvlPrearngeInfoList"
DATA = Path(__file__).parent / "data"
POSITION_URL = "http://apis.data.go.kr/1613000/BusLcInfoInqireService/getRouteAcctoBusLcList"
LOCAL_CSVS = {"sejong_bus_stops.csv": "세종 (OpenStreetMap)", "bus_stops.csv": "서울시"}


def dist_m(lat1, lon1, lat2, lon2):
    """두 좌표 사이 거리(m)."""
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(a))


def _items(res):
    """TAGO 응답에서 item 목록 (결과가 하나면 dict, 없으면 ''로 오는 것까지 맞춘다)."""
    items = res.json()["response"]["body"].get("items") or {}
    items = items.get("item", []) if isinstance(items, dict) else []
    return [items] if isinstance(items, dict) else items


def _tago(lat, lon):
    """실패(시간 초과 등)는 기억하지 않고 다음에 다시 물어본다."""
    if not realtime.secret("DATA_GO_KEY"):
        return None
    try:
        return _tago_ok(lat, lon)
    except Exception:
        return None


@lru_cache(maxsize=256)
def _tago_ok(lat, lon):
    """성공한 답만 기억한다 (lru_cache는 예외를 기억하지 않는다)."""
    res = requests.get(TAGO_URL, timeout=8, params={
        "serviceKey": realtime.secret("DATA_GO_KEY"), "gpsLati": lat, "gpsLong": lon, "numOfRows": 40, "_type": "json"})
    res.raise_for_status()   # 활용신청 전이면 403 (등록되지 않은 서비스키)
    spots = []
    for i in _items(res):
        # 같은 정류장이 도시(운수회사)별로 여러 번 나온다 → 이름이 같고 15m 안이면 하나로 합치고 번호는 다 모은다
        la, lo = float(i["gpslati"]), float(i["gpslong"])
        s = next((s for s in spots if s["name"] == i["nodenm"] and dist_m(la, lo, s["lat"], s["lon"]) < 15),
                 None)
        if s is None:
            s = {"name": i["nodenm"], "lat": la, "lon": lo, "id": str(i.get("nodeid", "")),
                 "nodes": [], "source": "TAGO"}
            spots.append(s)
        s["nodes"].append((i.get("citycode"), str(i.get("nodeid", ""))))
    return spots


@lru_cache(maxsize=128)
def _arrivals(city, node, bucket):
    key = realtime.secret("DATA_GO_KEY")
    res = requests.get(ARRIVAL_URL, timeout=8, params={
        "serviceKey": key, "cityCode": city, "nodeId": node, "numOfRows": 40, "_type": "json"})
    out = [{"route": str(i.get("routeno", "")), "route_id": str(i.get("routeid", "")), "city": city, "min": max(0, round(int(i.get("arrtime", 0)) / 60)),
            "left": int(i.get("arrprevstationcnt", 0)), "low": i.get("vehicletp") == "저상버스",
            "type": i.get("routetp", "")} for i in _items(res)]
    return sorted(out, key=lambda a: a["min"])


def arrivals(stop):
    """정류장에 곧 오는 버스 [{route, min, left, low, type}] (가까운 순). TAGO 정류장이 아니면 None."""
    if stop.get("source") != "TAGO":
        return None
    bucket = int(time.time() // 30)  # 30초마다 새로 묻는다
    for city, node in stop["nodes"]:  # 정류장 번호마다 물어서 처음 답이 나오는 것
        try:
            found = _arrivals(city, node, bucket)
        except Exception:
            continue
        if found:
            return found
    return []


@lru_cache(maxsize=64)
def _positions(city, route_id, bucket):
    res = requests.get(POSITION_URL, timeout=5, params={
        "serviceKey": realtime.secret("DATA_GO_KEY"), "cityCode": city, "routeId": route_id,
        "numOfRows": 50, "_type": "json"})
    res.raise_for_status()   # 활용신청 전이면 403
    return [{"lat": float(i["gpslati"]), "lon": float(i["gpslong"]), "stop": str(i.get("nodenm") or ""),
             "no": str(i.get("vehicleno") or "")} for i in _items(res)]


def bus_positions(city, route_id):
    """노선을 달리는 버스들의 실제 현위치 [{lat, lon, stop(지금 있는 정류장), no(차량번호)}].
    공공데이터포털에서 '국토교통부_(TAGO)_버스위치정보'를 활용신청해야 나온다 (그 전에는 빈 목록)."""
    if not (city and route_id and realtime.secret("DATA_GO_KEY")):
        return []
    try:
        return _positions(city, route_id, int(time.time() // 15))
    except Exception:
        return []


def along(a, b, before=0, within=1500, gap=400):
    """a→b 직선(a 앞쪽으로 before m 더 길게) 옆의 정류장을 지나가는 순서로 [{name, at}].
    at: a에서 b 쪽으로 간 거리(m), a보다 앞이면 음수. 같은 이름은 한 번만, 최소 gap m 간격으로 고른다."""
    ky, kx = 111320, 111320 * math.cos(math.radians(a[0]))
    dx, dy = (b[1] - a[1]) * kx, (b[0] - a[0]) * ky
    length = math.hypot(dx, dy) or 1
    found = []
    for s in _local_all():
        x, y = (s["lon"] - a[1]) * kx, (s["lat"] - a[0]) * ky
        t = (x * dx + y * dy) / length             # 길을 따라 간 거리
        off = abs(x * dy - y * dx) / length        # 길에서 벗어난 거리
        if off <= within and (-before <= t <= -gap or gap <= t <= length - gap) and s["name"] != "이름 없는 정류장":
            found.append((t, s["name"]))
    out = []
    for t, name in sorted(found):
        if all(name != o["name"] and abs(t - o["at"]) >= gap for o in out):
            out.append({"name": name, "at": round(t)})
    return out


@lru_cache(maxsize=1)
def _local_all():
    out = []
    for name, source in LOCAL_CSVS.items():
        path = DATA / name
        if path.exists():
            with path.open(encoding="utf-8") as f:
                out += [{"name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                         "id": r["stop_no"], "source": source} for r in csv.DictReader(f)]
    return out


def nearby(lat, lon, limit=5):
    """가까운 정류장 순서로 [{name, lat, lon, id, source, dist}]. 같은 위치는 약 100m 단위로 캐시한다."""
    clat, clon = round(lat, 3), round(lon, 3)
    found = _tago(clat, clon) or [s for s in _local_all()
                                   if abs(s["lat"] - lat) < 0.02 and abs(s["lon"] - lon) < 0.025]
    out = [{**s, "dist": dist_m(lat, lon, s["lat"], s["lon"])} for s in found]
    return sorted(out, key=lambda s: s["dist"])[:limit]


if __name__ == "__main__":  # python stops.py : 세종 5-1생활권 주변 정류장 확인
    t = time.time()
    near = nearby(36.5274, 127.3349)
    for s in near:
        print(f"{s['name']:<20} {s['dist']:6.0f}m  ({s['source']})")
    if near:
        print(arrivals(near[0]))
    print(f"{time.time() - t:.1f}초")
