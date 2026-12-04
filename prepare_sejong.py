"""세종시 버스정류장 위치를 OpenStreetMap에서 한 번 받아 data/sejong_bus_stops.csv 로 저장한다 (처음 한 번만).

    python prepare_sejong.py

키가 필요 없어요. 공개 서버가 바쁘면 시간이 걸리거나 실패할 수 있어서, 다른 서버로 몇 번 다시 시도한다.
"""
import csv
import time
from pathlib import Path

import requests

OUT = Path(__file__).parent / "data" / "sejong_bus_stops.csv"
SERVERS = ["https://overpass-api.de/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter",
           "https://overpass.private.coffee/api/interpreter"]
# 세종특별자치시를 감싸는 네모 (남, 서, 북, 동). 행정경계로 찾는 것보다 서버 부담이 적다.
BBOX = "36.40,127.13,36.74,127.41"
QUERY = f"""[out:json][timeout:90];
(node["highway"="bus_stop"]({BBOX}); node["public_transport"="platform"]["bus"="yes"]({BBOX}););
out;"""


def fetch():
    for attempt in range(2):
        for url in SERVERS:
            try:
                print(f"받는 중: {url}")
                res = requests.post(url, data={"data": QUERY}, timeout=120,
                                    headers={"User-Agent": "smartroad-student-project/1.0"})
                if res.status_code == 200:
                    return res.json()["elements"]
                print(f"  실패 ({res.status_code}) {res.text[:120]!r}")
            except Exception as e:
                print(f"  실패 ({type(e).__name__})")
        time.sleep(5)
    raise SystemExit("정류장 정보를 받지 못했어요. 잠시 뒤에 다시 실행해 주세요.")


def main():
    seen, rows = set(), []
    for e in fetch():
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        tags = e.get("tags", {})
        rows.append({"name": tags.get("name") or tags.get("name:ko") or "이름 없는 정류장",
                     "lat": round(e["lat"], 7), "lon": round(e["lon"], 7), "stop_no": f"osm{e['id']}"})
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "lat", "lon", "stop_no"])
        w.writeheader()
        w.writerows(rows)
    named = sum(r["name"] != "이름 없는 정류장" for r in rows)
    print(f"저장했어요: {OUT} (정류장 {len(rows)}개, 이름 있는 것 {named}개)")


if __name__ == "__main__":
    main()
