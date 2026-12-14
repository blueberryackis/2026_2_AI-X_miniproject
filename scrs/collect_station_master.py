import os
import requests
import pandas as pd

from pathlib import Path
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR.parent / ".env")

API_KEY = os.getenv("SEOUL_WALK_API_KEY")

BASE_URL = "http://openapi.seoul.go.kr:8088"

SERVICE = "SearchSTNBySubwayLineInfo"


def collect_station_master():

    if not API_KEY:
        raise ValueError("API 인증키가 없습니다.")

    rows = []
    start = 1
    batch_size = 1000

    while True:

        end = start + batch_size - 1

        url = (
            f"{BASE_URL}/{API_KEY}/json/"
            f"{SERVICE}/{start}/{end}/"
        )

        response = requests.get(url, timeout=30)
        response.raise_for_status()

        data = response.json()

        if SERVICE not in data:
            raise ValueError(data.get("RESULT", data.keys()))

        result = data[SERVICE]

        if result["RESULT"]["CODE"] != "INFO-000":
            raise ValueError(result["RESULT"])

        total = int(result["list_total_count"])

        batch = result.get("row", [])

        if not batch:
            raise ValueError("전체 수집 전 데이터가 끊겼습니다.")

        rows.extend(batch)

        print(f"수집 진행: {len(rows)} / {total}")

        if len(rows) >= total:
            break

        start += len(batch)

    df = pd.DataFrame(rows)

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    df.to_csv(
        DATA_DIR / "subway_station_master.csv",
        index=False,
        encoding="utf-8-sig"
    )

    return df


if __name__ == "__main__":

    df = collect_station_master()

    print("\n===== 데이터 크기 =====")
    print(df.shape)

    print("\n===== 컬럼 목록 =====")
    print(df.columns.tolist())

    print("\n===== 호선별 역사 수 =====")
    print(df["LINE_NUM"].value_counts())

    print("\n===== 주요 역사 코드 확인 =====")

    names = [
        "성수",
        "용답",
        "도림천",
        "강동",
        "길동",
        "둔촌동",
        "응암",
        "하남시청",
        "하남검단산"
    ]

    print(
        df[df["STATION_NM"].isin(names)][[
            "LINE_NUM",
            "STATION_NM",
            "STATION_CD",
            "FR_CODE"
        ]].to_string(index=False)
    )