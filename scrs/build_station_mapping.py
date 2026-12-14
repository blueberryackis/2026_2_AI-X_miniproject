import pandas as pd

from pathlib import Path
from build_subway_graph import normalize_name


DATA_DIR = Path(__file__).resolve().parent / "data"


# 기존 역사 데이터
stations = pd.read_csv(
    DATA_DIR / "subway_stations.csv",
    encoding="cp949",
    dtype=str
)

# 공식 역사 데이터
master = pd.read_csv(
    DATA_DIR / "subway_station_master.csv",
    encoding="utf-8-sig",
    dtype=str
)


# 기존 데이터 호선 및 역명 정규화
stations["line"] = (
    stations["호선"]
    .str.extract(r"(\d+)")[0]
    .astype(int)
)

stations["normalized_name"] = stations.apply(
    lambda row: normalize_name(
        row["line"],
        row["역명"]
    ),
    axis=1
)

stations["original_code"] = (
    stations["고유역번호(외부역코드)"]
    .str.strip()
)


# 공식 데이터 중 1~8호선만 선택
master = master[
    master["LINE_NUM"].str.fullmatch(
        r"0?[1-8]호선",
        na=False
    )
].copy()

master["line"] = (
    master["LINE_NUM"]
    .str.extract(r"(\d+)")[0]
    .astype(int)
)

master["normalized_name"] = master.apply(
    lambda row: normalize_name(
        row["line"],
        row["STATION_NM"]
    ),
    axis=1
)

# 기존 그래프와의 호환을 위한 역명 보정
master.loc[
    (master["line"] == 4)
    & master["normalized_name"].isin([
        "불암산",
        "불암산(당고개)"
    ]),
    "normalized_name"
] = "당고개"

master = master[[
    "line",
    "normalized_name",
    "STATION_NM",
    "STATION_CD",
    "FR_CODE"
]].drop_duplicates()


# 호선과 역명이 같은 공식 역 찾기
rows = []

for _, station in stations.iterrows():

    matched = master[
        (master["line"] == station["line"])
        & (
            master["normalized_name"]
            == station["normalized_name"]
        )
    ]

    row = {
        "line": station["line"],
        "station_name": station["normalized_name"],
        "original_code": station["original_code"],
        "station_cd": None,
        "fr_code": None,
        "match_status": None
    }

    if len(matched) == 1:

        official = matched.iloc[0]

        row["station_cd"] = official["STATION_CD"]
        row["fr_code"] = official["FR_CODE"]
        row["match_status"] = "matched"

    elif matched.empty:

        row["match_status"] = "unmatched"

    else:

        row["match_status"] = "ambiguous"

    rows.append(row)


mapping = pd.DataFrame(rows)

# 기존 그래프에 별도로 추가한 암사역사공원역
extra_station = master[
    (master["line"] == 8)
    & (master["normalized_name"] == "암사역사공원")
]

if len(extra_station) == 1:

    official = extra_station.iloc[0]

    extra_row = {
        "line": 8,
        "station_name": "암사역사공원",
        "original_code": "amsa_history_park",
        "station_cd": official["STATION_CD"],
        "fr_code": official["FR_CODE"],
        "match_status": "matched"
    }

    mapping = pd.concat(
        [mapping, pd.DataFrame([extra_row])],
        ignore_index=True
    )

else:

    print("암사역사공원역 매핑 실패")

mapping.to_csv(
    DATA_DIR / "subway_station_mapping.csv",
    encoding="utf-8-sig",
    index=False
)


print("\n===== 역코드 매핑 결과 =====")

print("전체 역사:", len(mapping))

print(mapping["match_status"].value_counts())


print("\n===== 매칭 실패 또는 중복 역사 =====")

print(
    mapping[
        mapping["match_status"] != "matched"
    ].to_string(index=False)
)


changed = mapping[
    (mapping["match_status"] == "matched")
    & mapping["fr_code"].notna()
    & (mapping["original_code"] != mapping["fr_code"])
]

print("\n===== 외부역코드가 다른 역사 =====")

print("전체:", len(changed))
print(changed.to_string(index=False))


print("\n===== 5호선 주요 역사 =====")

print(
    mapping[
        (mapping["line"] == 5)
        & mapping["station_name"].isin([
            "강동",
            "길동",
            "둔촌동",
            "하남시청",
            "하남검단산",
            "마천"
        ])
    ].to_string(index=False)
)