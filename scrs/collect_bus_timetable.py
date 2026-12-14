
import os
import requests
import pandas as pd

from pathlib import Path
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR.parent / ".env")

API_KEY = os.getenv("SEOUL_BUS_API_KEY")

BASE_URL = (
    "http://ws.bus.go.kr/api/rest/"
    "stationinfo/getBustimeByStation"
)


def get_bus_timetable(ars_id, route_id):

    if not API_KEY:
        raise ValueError("버스 API 인증키가 없습니다.")

    params = {
        "ServiceKey": API_KEY,
        "arsId": str(ars_id),
        "busRouteId": str(route_id),
        "resultType": "json"
    }

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            timeout=30
        )

    except requests.RequestException:
        raise RuntimeError("버스 API 연결 실패") from None

    if response.status_code != 200:

        raise RuntimeError(
            f"HTTP 오류: {response.status_code}"
        )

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

    routes = pd.read_excel(
        DATA_DIR / "bus_routes.xlsx",
        dtype=str
    )

    routes = routes[
        routes["노선명"].str.strip() == "753"
    ].copy()

    routes["순번_num"] = pd.to_numeric(
        routes["순번"]
    )

    routes = routes.sort_values("순번_num")

    print("\n===== 753번 노선 정보 =====")

    print(
        routes[[
            "ROUTE_ID",
            "노선명",
            "순번",
            "NODE_ID",
            "ARS_ID",
            "정류소명"
        ]].to_string(index=False)
    )

    # 노선의 시작·중간·끝 부분을 표본으로 조회
    samples = routes.dropna(
        subset=["ARS_ID", "ROUTE_ID"]
    )

    samples = samples[
        samples["ARS_ID"].str.strip() != ""
    ]

    if samples.empty:
        raise ValueError("조회 가능한 정류장이 없습니다.")

    indices = sorted(set([
        0,
        len(samples) // 4,
        len(samples) // 2,
        len(samples) * 3 // 4,
        len(samples) - 1
    ]))

    for i in indices:

        row = samples.iloc[i]

        print(
            f"\n===== {row['정류소명']} ====="
        )

        print("노선 ID:", row["ROUTE_ID"])
        print("정류장 순번:", row["순번"])
        print("ARS ID:", row["ARS_ID"])

        df = get_bus_timetable(
            row["ARS_ID"].strip().zfill(5),
            row["ROUTE_ID"]
        )

        print("응답 크기:", df.shape)
        print("응답 컬럼:", df.columns.tolist())
        print(df.to_string(index=False))
