"""장소 이름 → 좌표. 종로·중구의 역·정류장·명소는 앱 데이터에서, 나머지는 카카오 장소 검색으로 찾는다."""
import re
from functools import lru_cache

import requests

import realtime
import routing

KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


@lru_cache(maxsize=512)
def kakao_search(query, size=5):
    """카카오 키워드 장소 검색. 반환: [{name, lat, lon, address, category}]  (키가 없거나 실패하면 [])"""
    key = realtime.secret("KAKAO_REST_KEY")
    if not key:
        return []
    try:
        res = requests.get(KAKAO_URL, headers={"Authorization": f"KakaoAK {key}"},
                           params={"query": query, "size": size}, timeout=8)
        docs = res.json().get("documents", [])
    except Exception:
        return []
    out = [{"name": d["place_name"], "lat": float(d["y"]), "lon": float(d["x"]),
            "address": d.get("road_address_name") or d.get("address_name", ""),
            "category": d.get("category_group_name", "")} for d in docs]
    # 서울 안의 장소를 먼저 (같은 이름의 지방 지점보다 앞에)
    return sorted(out, key=lambda p: not p["address"].startswith("서울"))


@lru_cache(maxsize=512)
def kakao_near(query, lat, lon, size=6):
    """내 위치 가까운 곳부터 찾는 카카오 장소 검색 (세종처럼 서울 밖에서도). 반환 형식은 kakao_search와 같고 dist(m) 추가."""
    key = realtime.secret("KAKAO_REST_KEY")
    if not key or not query.strip():
        return []
    try:
        res = requests.get(KAKAO_URL, headers={"Authorization": f"KakaoAK {key}"}, timeout=8,
                           params={"query": query, "x": lon, "y": lat, "radius": 20000,
                                   "sort": "accuracy", "size": size})
        docs = res.json().get("documents", [])
    except Exception:
        return []
    return [{"name": d["place_name"], "lat": float(d["y"]), "lon": float(d["x"]),
             "address": d.get("road_address_name") or d.get("address_name", ""),
             "category": d.get("category_group_name", ""), "dist": int(d.get("distance") or 0)}
            for d in docs]


@lru_cache(maxsize=256)
def kakao_address(query):
    """주소 검색 ('세종 합강동 57', '세종 한누리대로 2130'). 반환: [{name, lat, lon, address}]"""
    key = realtime.secret("KAKAO_REST_KEY")
    if not key or not query.strip():
        return []
    try:
        res = requests.get("https://dapi.kakao.com/v2/local/search/address.json",
                           headers={"Authorization": f"KakaoAK {key}"}, params={"query": query, "size": 3},
                           timeout=8).json()
    except Exception:
        return []
    return [{"name": d["address_name"], "lat": float(d["y"]), "lon": float(d["x"]),
             "address": d["address_name"], "category": "주소", "dist": 0} for d in res.get("documents", [])]


def find_place(query, lat, lon):
    """말한 장소 하나 찾기: 내 주변 장소 이름 → 주소 순서로. 못 찾으면 None."""
    # '합강동 57', '한누리대로 2130'처럼 번지가 붙은 말은 주소로 먼저 찾는다
    looks_address = re.search(r"(동|로|길|리|가)\s*\d+(-\d+)?\s*$", query.strip())
    searches = (lambda: kakao_address(query), lambda: kakao_near(query, lat, lon, size=3))
    for search in (searches if looks_address else searches[::-1]):
        hits = search()
        if hits:
            return hits[0]
    return None


@lru_cache(maxsize=256)
def address_of(lat, lon):
    """좌표 → '서울 종로구 대학로 101' 같은 주소 (못 찾으면 '')."""
    key = realtime.secret("KAKAO_REST_KEY")
    if not key:
        return ""
    try:
        res = requests.get("https://dapi.kakao.com/v2/local/geo/coord2address.json",
                           headers={"Authorization": f"KakaoAK {key}"},
                           params={"x": lon, "y": lat}, timeout=8).json()
        doc = res["documents"][0]
        road = doc.get("road_address") or {}
        return road.get("address_name") or doc["address"]["address_name"]
    except Exception:
        return ""


def _local(name):
    """앱에 들어 있는 역·정류장·명소인지 (띄어쓰기·'역' 무시하고 정확히 같은 이름만).
    정류장 이름의 일부('명동성당.남대문세무서'의 '명동성당')는 카카오가 더 정확해서 여기서 쓰지 않는다."""
    key = name.replace(" ", "")
    for cand in (key, key.removesuffix("역")):
        canon = routing.ALIASES.get(cand)
        if canon and (canon == cand or canon in routing.STATIONS or canon in routing.LANDMARKS):
            lat, lon = routing.PLACES[canon]
            shown = canon + "역" if canon in routing.STATIONS and not canon.endswith("역") else canon
            return {"name": shown, "lat": lat, "lon": lon, "address": ""}
    return None


def resolve(name):
    """장소 이름 하나를 좌표로. 못 찾으면 None."""
    if not name:
        return None
    found = _local(name)
    if found:
        return found
    hits = kakao_search(name)
    return hits[0] if hits else None
