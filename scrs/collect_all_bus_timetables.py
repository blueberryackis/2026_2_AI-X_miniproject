
import os
import json
import time
import requests
import pandas as pd

from pathlib import Path
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR.parent / ".env")

API_KEY = os.getenv("SEOUL_BUS_ROUTE_API_KEY")

BASE_URL = (
    "http://ws.bus.go.kr/api/rest/busRouteInfo"
)

KST = timezone(timedelta(hours=9))
COLLECTION_DATE = datetime.now(KST).strftime("%Y-%m-%d")

SNAPSHOT_DIR = (
    DATA_DIR
    / "bus_timetable_snapshots"
    / COLLECTION_DATE
)

RAW_DIR = SNAPSHOT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

REQUEST_INTERVAL = 0.2

session = requests.Session()


# API 요청
def fetch_api(service, route_id):

    params = {
        "ServiceKey": API_KEY,
        "busRouteId": str(route_id),
        "resultType": "json"
    }

    response = None

    for attempt in range(3):

        try:

            response = session.get(
                f"{BASE_URL}/{service}",
                params=params,
                timeout=30
            )

        except requests.RequestException:

            if attempt == 2:
                raise RuntimeError(
                    "API 연결 실패"
                ) from None

            time.sleep(2 ** attempt)
            continue

        if response.status_code >= 500 and attempt < 2:

            time.sleep(2 ** attempt)
            continue

        break

    time.sleep(REQUEST_INTERVAL)

    if response.status_code != 200:

        raise RuntimeError(
            f"HTTP 오류: {response.status_code}"
        )

    try:
        data = response.json()

    except ValueError:
        raise RuntimeError("JSON 변환 실패") from None

    header = data.get("msgHeader", {})
    code = str(header.get("headerCd"))

    # 데이터 없음
    if code == "4":

        return {
            "collected_at": datetime.now(KST).isoformat(),
            "status": "empty",
            "rows": []
        }

    if code != "0":

        raise RuntimeError(
            f"API 응답 오류: {code}"
        )

    body = data.get("msgBody") or {}
    rows = body.get("itemList") or []

    if isinstance(rows, dict):
        rows = [rows]

    # 요청한 노선과 실제 응답 노선 검증
    for row in rows:

        if str(row.get("busRouteId")) != str(route_id):

            raise ValueError("API 응답 노선 ID 불일치")

    return {
        "collected_at": datetime.now(KST).isoformat(),
        "status": "ok" if rows else "empty",
        "rows": rows
    }


# 요청별 원본 저장 및 재사용
def get_or_collect(service, route_id):

    path = RAW_DIR / f"{route_id}_{service}.json"

    if path.exists():

        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), True

    result = fetch_api(service, route_id)

    temp_path = path.with_suffix(".tmp")

    with open(temp_path, "w", encoding="utf-8") as f:

        json.dump(
            result,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp_path.replace(path)

    return result, False


# 전체 노선 수집
def collect_all():

    if not API_KEY:
        raise ValueError("버스 노선 API 인증키가 없습니다.")

    routes = pd.read_excel(
        DATA_DIR / "bus_routes.xlsx",
        dtype=str,
        keep_default_na=False
    )

    route_ids = sorted(
        set(routes["ROUTE_ID"].str.strip()) - {""}
    )

    total = len(route_ids)

    route_rows = []
    station_rows = []
    empty_requests = []

    reused = 0
    downloaded = 0

    print("\n===== 버스 시간표 수집 시작 =====")
    print("수집 날짜:", COLLECTION_DATE)
    print("대상 노선:", total)
    print("전체 요청 조합:", total * 2)

    for index, route_id in enumerate(route_ids, start=1):

        # 날짜가 달라진 데이터의 혼합 방지
        if datetime.now(KST).strftime("%Y-%m-%d") != COLLECTION_DATE:
            raise RuntimeError(
                "수집 날짜가 변경됐습니다."
            )

        route_name = routes.loc[
            routes["ROUTE_ID"] == route_id,
            "노선명"
        ].iloc[0]

        try:

            # 노선 기본정보
            info, cached = get_or_collect(
                "getRouteInfo",
                route_id
            )

            reused += int(cached)
            downloaded += int(not cached)

            # 노선별 전체 경유정류장
            stops, cached = get_or_collect(
                "getStaionByRoute",
                route_id
            )

            reused += int(cached)
            downloaded += int(not cached)

        except Exception as e:

            print("\n===== 수집 중단 =====")
            print("노선:", route_name, route_id)
            print("오류:", e)
            print("완료 노선:", index - 1, "/", total)
            print("같은 날짜에 재실행하면 이어서 수집합니다.")

            return

        for result, service in [
            (info, "getRouteInfo"),
            (stops, "getStaionByRoute")
        ]:

            if not result["rows"]:

                empty_requests.append({
                    "route_id": route_id,
                    "route_name": route_name,
                    "service": service
                })

        for row in info["rows"]:

            route_rows.append({
                **row,
                "collected_at": info["collected_at"]
            })

        for row in stops["rows"]:

            station_rows.append({
                **row,
                "collected_at": stops["collected_at"]
            })

        print(
            f"[{index}/{total}]",
            f"{route_name}번",
            "| 노선정보:", len(info["rows"]),
            "| 정류장:", len(stops["rows"])
        )

    route_df = pd.DataFrame(route_rows)
    station_df = pd.DataFrame(station_rows)

    if route_df.empty or station_df.empty:
        raise ValueError("통합할 데이터가 없습니다.")

    route_df.to_csv(
        SNAPSHOT_DIR / "bus_route_info.csv",
        index=False,
        encoding="utf-8-sig"
    )

    station_df.to_csv(
        SNAPSHOT_DIR / "bus_station_timetable.csv",
        index=False,
        encoding="utf-8-sig"
    )

    empty_df = pd.DataFrame(
        empty_requests,
        columns=["route_id", "route_name", "service"]
    )

    empty_df.to_csv(
        SNAPSHOT_DIR / "empty_requests.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n===== 전체 수집 완료 =====")

    print("노선 기본정보:", route_df.shape)
    print("정류장 시간표:", station_df.shape)
    print("이번 API 수집:", downloaded)
    print("기존 응답 재사용:", reused)
    print("빈 응답 수:", len(empty_requests))
    print("저장 위치:", SNAPSHOT_DIR)

    validate_stations(routes, station_df)


# 기존 버스 그래프 데이터와 정류장 매칭 검증
def validate_stations(routes, stations):

    original = routes[[
        "ROUTE_ID",
        "순번",
        "NODE_ID",
        "정류소명"
    ]].rename(columns={
        "ROUTE_ID": "route_id",
        "순번": "station_order",
        "NODE_ID": "station_id",
        "정류소명": "original_name"
    }).copy()

    official = stations[[
        "busRouteId",
        "seq",
        "station",
        "stationNm",
        "beginTm",
        "lastTm"
    ]].rename(columns={
        "busRouteId": "route_id",
        "seq": "station_order",
        "station": "station_id",
        "stationNm": "official_name"
    }).copy()

    keys = [
        "route_id",
        "station_order",
        "station_id"
    ]

    for frame in [original, official]:

        frame["station_order"] = pd.to_numeric(
            frame["station_order"]
        ).astype(int)

        for col in ["route_id", "station_id"]:

            frame[col] = (
                frame[col].astype(str).str.strip()
            )

    if original.duplicated(keys).any():
        raise ValueError("기존 정류장 키 중복")

    if official.duplicated(keys).any():
        raise ValueError("공식 정류장 키 중복")

    matched = original.merge(
        official,
        on=keys,
        how="outer",
        indicator=True,
        validate="one_to_one"
    )

    print("\n===== 정류장 매칭 결과 =====")
    print(matched["_merge"].value_counts())

    valid = matched[matched["_merge"] == "both"]

    print("\n===== 시간표 누락 현황 =====")

    for column in ["beginTm", "lastTm"]:

        missing = (
            valid[column].isna()
            | valid[column].isin(["", ":"])
        ).sum()

        print(column, "누락:", missing)

    unmatched = matched[matched["_merge"] != "both"]

    unmatched.to_csv(
        SNAPSHOT_DIR / "unmatched_stations.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n===== 매칭 실패 예시 =====")
    print(unmatched.head(10).to_string(index=False))


if __name__ == "__main__":

    started = time.perf_counter()

    collect_all()

    print(
        "\n전체 실행시간:",
        round(time.perf_counter() - started, 2),
        "초"
    )
