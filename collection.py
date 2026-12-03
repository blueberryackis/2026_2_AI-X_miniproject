
import requests
import pandas as pd
import os
import time
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("SEOUL_WALK_API_KEY")
BASE_URL = "http://openapi.seoul.go.kr:8088"
SERVICE = "TbTraficWlkNet"

# 전체 데이터 개수 확인
url = f"{BASE_URL}/{API_KEY}/json/{SERVICE}/1/1/"
response = requests.get(url, timeout=60)
response.raise_for_status()
total = response.json()[SERVICE]["list_total_count"]
total = min(total,30000)

# 저장 폴더 생성
os.makedirs("data", exist_ok=True)

# 수집 설정
batch_size = 1000
file_path = "data/walking_network.csv"

# 데이터 수집
for start in range(1, total + 1, batch_size):
    end = min(start + batch_size - 1, total)

    url = f"{BASE_URL}/{API_KEY}/json/{SERVICE}/{start}/{end}/"

    response = requests.get(url, timeout=60)
    response.raise_for_status()
    result = response.json()[SERVICE]

    if result["RESULT"]["CODE"] != "INFO-000":
        raise RuntimeError(result["RESULT"])

    rows = result["row"]

    if len(rows) != end - start + 1:
        raise RuntimeError("요청한 데이터 개수와 응답 개수가 다릅니다.")

    df = pd.DataFrame(rows)

    # 첫 번째는 파일 생성, 이후에는 이어서 저장
    df.to_csv(
        file_path,
        mode="w" if start == 1 else "a",
        header=(start == 1),
        index=False,
        encoding="utf-8-sig" if start == 1 else "utf-8"
    )

    print(f"{end}/{total} 수집 완료 ({end/total*100:.2f}%)")

    time.sleep(0.2)

print("전체 데이터 저장 완료!")
