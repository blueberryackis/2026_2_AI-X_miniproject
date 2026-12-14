import os
import requests
import pandas as pd

from pathlib import Path
from dotenv import load_dotenv


load_dotenv(
    Path(__file__).resolve().parent.parent / ".env"
)

API_KEY = os.getenv("SEOUL_WALK_API_KEY")

SERVICE = "SearchSTNTimeTableByFRCodeService"

BASE_URL = "http://openapi.seoul.go.kr:8088"


def get_timetable(
    station_code,
    day_type=1,
    direction=2,
    start=1,
    end=1000
):

    if not API_KEY:
        raise ValueError("API 인증키가 없습니다.")

    url = (
        f"{BASE_URL}/{API_KEY}/json/"
        f"{SERVICE}/{start}/{end}/"
        f"{station_code}/{day_type}/{direction}/"
    )

    response = requests.get(url, timeout=30)
    response.raise_for_status()

    data = response.json()

    if SERVICE not in data:

        print("API 응답:", data.get("RESULT", data.keys()))

        return pd.DataFrame()

    result = data[SERVICE]

    print(
        "전체 시간표 수:",
        result.get("list_total_count")
    )

    return pd.DataFrame(
        result.get("row", [])
    )


if __name__ == "__main__":

    # 삼각지역 4호선
    df = get_timetable(
        station_code="428",
        day_type=1,
        direction=2
    )

    print("\n===== 데이터 크기 =====")
    print(df.shape)

    print("\n===== 컬럼 목록 =====")
    print(df.columns.tolist())

    print("\n===== 처음 5개 =====")
    print(df.head().to_string(index=False))

    print("\n===== 마지막 10개 =====")
    print(df.tail(10).to_string(index=False))