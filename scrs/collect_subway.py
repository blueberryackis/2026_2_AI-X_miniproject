import requests
import pandas as pd
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("SEOUL_SUBWAY_API_KEY")
BASE_URL = "http://swopenapi.seoul.go.kr/api/subway"
SERVICE = "realtimeStationArrival"


# 지하철 실시간 도착정보 조회
def get_subway_arrival(station):
    station = station.strip().removesuffix("역")

    url = f"{BASE_URL}/{API_KEY}/json/{SERVICE}/0/10/{station}"

    response = requests.get(url, timeout=30)
    response.raise_for_status()

    data = response.json()

    if "realtimeArrivalList" not in data:
        print("조회 결과:", data.get("message", data.get("errorMessage")))
        return pd.DataFrame()

    df = pd.DataFrame(data["realtimeArrivalList"])

    return df


# 단독 실행 테스트
if __name__ == "__main__":
    station = input("지하철역 이름을 입력하세요: ")

    df = get_subway_arrival(station)

    if not df.empty:
        columns = [
            "statnNm",
            "subwayId",
            "updnLine",
            "trainLineNm",
            "barvlDt",
            "arvlMsg2"
        ]

        print(df.reindex(columns=columns).to_string(index=False))
        print("\n전체 컬럼:")
        print(df.columns)
