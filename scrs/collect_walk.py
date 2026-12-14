
import requests
import pandas as pd
import os
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("SEOUL_WALK_API_KEY")
BASE_URL = "http://openapi.seoul.go.kr:8088"
SERVICE = "TbTraficWlkNet"

# 저장 경로 설정
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FILE_PATH = DATA_DIR / "walking_network.csv"

# 수집 설정
BATCH_SIZE = 1000
MAX_RETRIES = 5
REQUEST_INTERVAL = 0.5


# API 요청 및 재시도
def request_api(start, end):
    url = f"{BASE_URL}/{API_KEY}/json/{SERVICE}/{start}/{end}/"

    for attempt in range(MAX_RETRIES):
        try:
            response = requests.get(url, timeout=60)
            response.raise_for_status()

            data = response.json()
            result = data[SERVICE]

            if result["RESULT"]["CODE"] != "INFO-000":
                raise ValueError(result["RESULT"])

            rows = result["row"]

            # 응답 데이터 개수 검증
            if len(rows) != end - start + 1:
                raise ValueError("응답 데이터 개수 불일치")

            return result

        except (requests.RequestException, ValueError, KeyError) as e:

            print(f"\n요청 실패: {start}~{end}")
            print(f"시도 횟수: {attempt + 1}/{MAX_RETRIES}")
            print("오류 유형:", type(e).__name__)

            if attempt == MAX_RETRIES - 1:
                raise SystemExit(
                    "최대 재시도 횟수 초과. "
                    "다시 실행하면 이어서 수집합니다."
                )

            wait_time = 2 ** (attempt + 1)

            print(f"{wait_time}초 후 재시도")
            time.sleep(wait_time)


# 도보 네트워크 데이터 수집
def collect_walk_data():

    if not API_KEY:
        raise SystemExit("SEOUL_WALK_API_KEY가 설정되지 않았습니다.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 전체 데이터 개수 확인
    result = request_api(1, 1)
    total = int(result["list_total_count"])

    # 기존 저장 데이터 개수 확인
    saved_count = 0

    if FILE_PATH.exists() and FILE_PATH.stat().st_size > 0:
        try:
            for chunk in pd.read_csv(
                FILE_PATH,
                usecols=["NODE_TYPE"],
                chunksize=10000
            ):
                saved_count += len(chunk)

        except pd.errors.EmptyDataError:
            saved_count = 0

    print("\n전체 데이터:", total)
    print("기존 수집 데이터:", saved_count)
    print("남은 데이터:", max(0, total - saved_count))

    # 기존 수집 완료 여부 확인
    if saved_count == total:
        print("이미 전체 데이터가 저장되어 있습니다.")
        return

    if saved_count > total:
        raise SystemExit("저장 데이터와 API 전체 개수를 확인하세요.")

    print(f"\n{saved_count + 1}번째 데이터부터 수집 시작\n")

    # 중단된 위치부터 데이터 수집
    for start in range(saved_count + 1, total + 1, BATCH_SIZE):

        end = min(start + BATCH_SIZE - 1, total)

        result = request_api(start, end)

        df = pd.DataFrame(result["row"])

        # CSV 저장
        df.to_csv(
            FILE_PATH,
            mode="w" if start == 1 else "a",
            header=(start == 1),
            index=False,
            encoding="utf-8-sig" if start == 1 else "utf-8"
        )

        print(
            f"{end}/{total} 수집 완료 "
            f"({end / total * 100:.2f}%)"
        )

        time.sleep(REQUEST_INTERVAL)

    print("\n전체 데이터 수집 완료!")
    print("저장 위치:", FILE_PATH)


# 단독 실행
if __name__ == "__main__":
    collect_walk_data()
