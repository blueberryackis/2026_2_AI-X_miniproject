import requests
import pandas as pd
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("SEOUL_BUS_API_KEY")
BASE_URL = "http://ws.bus.go.kr/api/rest/arrive"

BUS_TYPE = {
    "0": "일반버스",
    "1": "저상버스",
    "2": "굴절버스"
}

CROWD = {
    "3": "여유",
    "4": "보통",
    "5": "혼잡"
}


# API 요청 및 JSON 파싱
def request_api(service, params):
    params = {
        **params,
        "ServiceKey": API_KEY,
        "resultType": "json"
    }

    response = requests.get(
        f"{BASE_URL}/{service}",
        params=params,
        timeout=30
    )

    response.raise_for_status()
    data = response.json()

    header = data.get("msgHeader", {})

    if str(header.get("headerCd")) != "0":
        raise RuntimeError(header.get("headerMsg", "API 요청 실패"))

    body = data.get("msgBody") or {}

    return body.get("itemList") or []


# 특정 노선에서 정류소 검색
def find_stations(route_id, keyword):
    items = request_api(
        "getArrInfoByRouteAll",
        {"busRouteId": route_id}
    )

    rows = []

    for item in items:
        station_name = item.get("stNm", "")

        if keyword in station_name:
            rows.append({
                "station_name": station_name,
                "station_order": item.get("staOrd"),
                "station_id": item.get("stId")
            })

    return pd.DataFrame(rows)


# 버스 실시간 도착정보 조회
def get_bus_arrival(route_id, station_id, station_order):
    items = request_api(
        "getArrInfoByRoute",
        {
            "stId": station_id,
            "busRouteId": route_id,
            "ord": station_order
        }
    )

    if not items:
        return pd.DataFrame()

    item = items[0]
    rows = []

    for n in ("1", "2"):
        bus_type = item.get(f"busType{n}")
        crowd_type = item.get(f"rerdie_Div{n}")
        crowd_value = item.get(f"reride_Num{n}")

        # 실제 조회된 차량이 있는지 확인
        vehicle_id = item.get(f"vehId{n}")
        has_vehicle = vehicle_id not in (None, "", "0", 0, " ")

        rows.append({
            "station_name": item.get("stNm"),
            "station_id": station_id,
            "station_order": station_order,
            "route_id": route_id,
            "route_name": item.get("rtNm"),
            "arrival_order": int(n),
            "arrival_message": item.get(f"arrmsg{n}"),
            "is_low_floor": (
                bus_type == "1"
                if has_vehicle and bus_type in BUS_TYPE
                else None
            ),
            "bus_type": (
                BUS_TYPE.get(bus_type, "정보없음")
                if has_vehicle else "정보없음"
            ),
            "crowd": (
                CROWD.get(crowd_value, "정보없음")
                if has_vehicle and crowd_type == "4"
                else "정보없음"
            )
        })

    return pd.DataFrame(rows)


# 단독 실행 테스트
if __name__ == "__main__":
    route_id = "100100118"

    keyword = input("정류소 이름을 입력하세요: ").strip()

    stations = find_stations(route_id, keyword)

    if stations.empty:
        print("정류소를 찾지 못했습니다.")

    else:
        print(stations.to_string())

        if len(stations) == 1:
            selected = stations.iloc[0]

        else:
            index = int(input("정류소 인덱스를 선택하세요: "))

            if index not in stations.index:
                raise SystemExit("잘못된 인덱스입니다.")

            selected = stations.loc[index]

        df = get_bus_arrival(
            route_id,
            selected["station_id"],
            selected["station_order"]
        )

        print("\n버스 도착정보")
        print(df.to_string(index=False))
