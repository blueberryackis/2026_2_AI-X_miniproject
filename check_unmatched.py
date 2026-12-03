
import pandas as pd
from pathlib import Path

official_path = Path("data/raw_data/subway_station_official.csv")

df = pd.read_csv(official_path, encoding="utf-8-sig")

# 확인할 역 이름
targets = [
    "청량리",
    "왕십리",
    "잠실",
    "삼성",
    "교대",
    "서울대입구",
    "대림",
    "충정로"
]

print("========== 미매칭 역 공식 데이터 검색 ==========")

for target in targets:
    print(f"\n[{target}]")

    # 공백을 제거한 역명으로 검색
    matched = df[
        df["역한글명칭"]
        .astype(str)
        .str.replace(" ", "", regex=False)
        .str.contains(target, regex=False)
    ]

    if matched.empty:
        print("이름에 해당하는 역을 찾지 못했습니다.")
    else:
        print(
            matched[
                [
                    "외구간_역_수",
                    "역한글명칭",
                    "호선명칭",
                    "환승역X좌표",
                    "환승역Y좌표"
                ]
            ].to_string(index=False)
        )
