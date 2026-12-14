
import requests
import pandas as pd

import os

from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

API_KEY = os.getenv("SEOUL_BUS_ROUTE_API_KEY")

if not API_KEY:
    raise ValueError("노선정보조회 API 키가 없습니다.")


BASE_URL = (
    "http://ws.bus.go.kr/api/rest/busRouteInfo"
)


def request_route_api(service, route_id):

    params = {
        "ServiceKey": API_KEY,
        "busRouteId": str(route_id),
        "resultType": "json"
    }

    try:
        response = requests.get(
            f"{BASE_URL}/{service}",
            params=params,
            timeout=30
        )

        print("요청 서비스:", service)
        print("HTTP 상태코드:", response.status_code)

        print(
            "응답 내용:",
            response.text[:1000].replace(API_KEY, "[KEY]")
        )

        response.raise_for_status()

    except requests.RequestException as e:
        print("오류 유형:", type(e).__name__)

        if e.response is not None:
            print("HTTP 상태:", e.response.status_code)

        return pd.DataFrame()

    data = response.json()

    header = data.get("msgHeader", {})

    if str(header.get("headerCd")) != "0":
        print("API 응답:", header)
        return pd.DataFrame()

    body = data.get("msgBody") or {}

    items = body.get("itemList") or []

    if isinstance(items, dict):
        items = [items]

    return pd.DataFrame(items)


if __name__ == "__main__":

    route_id = "100100118"

    # 1. 노선 기본정보
    info = request_route_api(
        "getRouteInfo",
        route_id
    )

    print("\n===== 753번 노선 기본정보 =====")

    if not info.empty:
        print(info.T.to_string())


    # 2. 노선별 전체 경유정류소
    stations = request_route_api(
        "getStaionByRoute",
        route_id
    )

    print("\n===== 노선별 전체 정류장 정보 =====")

    print("데이터 크기:", stations.shape)
    print("컬럼 목록:", stations.columns.tolist())

    if stations.empty:
        raise ValueError("정류장 조회 실패")

    columns = [
        "seq",
        "station",
        "stationNm",
        "arsId",
        "beginTm",
        "lastTm",
        "transYn",
        "direction"
    ]

    available_columns = [
        col for col in columns
        if col in stations.columns
    ]

    stations["seq_num"] = pd.to_numeric(
        stations["seq"]
    )

    stations = stations.sort_values("seq_num")

    # 앞서 조회한 정류장과 비교
    samples = stations[
        stations["seq_num"].isin([
            1, 27, 53, 79, 104
        ])
    ]

    print("\n===== 기존 조회 결과와 비교 =====")

    print(
        samples[available_columns]
        .to_string(index=False)
    )

    print("\n===== 시간값 종류 수 =====")

    for col in ["beginTm", "lastTm"]:

        if col in stations.columns:

            print(
                col,
                "| 고유값 수:",
                stations[col].nunique()
            )

            print(
                stations[col]
                .value_counts(dropna=False)
                .head(10)
            )

    print("\n===== 회차지 정보 =====")

    if "transYn" in stations.columns:

        print(
            stations["transYn"]
            .value_counts(dropna=False)
        )

        print(
            stations[
                stations["transYn"] == "Y"
            ][available_columns]
            .to_string(index=False)
        )

    print("\n===== 전체 정류장 시간표 =====")

    print(
        stations[available_columns]
        .to_string(index=False)
    )
