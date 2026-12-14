import pandas as pd

from pathlib import Path
from collect_subway_timetable import get_timetable


DATA_DIR = Path(__file__).resolve().parent / "data"


def time_to_seconds(value):

    h, m, s = map(int, value.split(":"))

    return h * 3600 + m * 60 + s


# 기존 역사 데이터 불러오기
stations = pd.read_csv(
    DATA_DIR / "subway_stations.csv",
    encoding="cp949",
    dtype=str
)

station_names = ["삼각지", "신용산", "이촌"]

timetables = {}


# 4호선 연속된 3개 역 시간표 조회
for name in station_names:

    station = stations[
        (stations["호선"].str.extract(r"(\d+)")[0].astype(int) == 4)
        & (stations["역명"].str.strip() == name)
    ]

    if len(station) != 1:
        raise ValueError(f"역사 매칭 오류: {name}")

    code = station.iloc[0]["고유역번호(외부역코드)"]

    print(f"\n===== {name}역 ({code}) =====")

    df = get_timetable(
        station_code=code,
        day_type=1,
        direction=2
    )

    if df.empty:
        raise ValueError(f"시간표 조회 실패: {name}")

    timetables[name] = df

    print("전체 열차 수:", len(df))
    print("고유 열차번호 수:", df["TRAIN_NO"].nunique())
    print("열차번호 중복 수:", df["TRAIN_NO"].duplicated().sum())


# 공통 열차번호 확인
common_trains = set.intersection(
    *[
        set(df["TRAIN_NO"])
        for df in timetables.values()
    ]
)

print("\n===== 공통 열차 분석 =====")

print("3개 역 공통 열차 수:", len(common_trains))

for name, df in timetables.items():

    print(
        name,
        "공통 열차 비율:",
        round(len(common_trains) / len(df) * 100, 2),
        "%"
    )


# 동일한 열차의 역사별 도착·출발시간 비교
rows = []

for name, df in timetables.items():

    matched = df[
        df["TRAIN_NO"].isin(common_trains)
    ].copy()

    matched["station"] = name

    rows.append(matched)


combined = pd.concat(
    rows,
    ignore_index=True
)

combined["departure_seconds"] = (
    combined["LEFTTIME"].apply(time_to_seconds)
)


print("\n===== K4711 열차 추적 =====")

print(
    combined[
        combined["TRAIN_NO"] == "K4711"
    ].sort_values(
        "departure_seconds"
    )[[
        "TRAIN_NO",
        "station",
        "ARRIVETIME",
        "LEFTTIME",
        "SUBWAYENAME"
    ]].to_string(index=False)
)


# 모든 공통 열차의 출발시간 순서 검증
valid = 0
invalid = 0

for train_no, group in combined.groupby("TRAIN_NO"):

    times = []

    for name in station_names:

        matched = group[group["station"] == name]

        if len(matched) != 1:
            break

        times.append(
            matched.iloc[0]["departure_seconds"]
        )

    if (
        len(times) == 3
        and times[0] < times[1] < times[2]
    ):
        valid += 1

    else:
        invalid += 1


print("\n===== 열차 이동 순서 검증 =====")

print("정상 열차:", valid)
print("비정상 열차:", invalid)


print("\n===== 삼각지역 종착역별 막차 =====")

df = timetables["삼각지"].copy()

df["departure_seconds"] = (
    df["LEFTTIME"].apply(time_to_seconds)
)

last_trains = (
    df.sort_values("departure_seconds")
    .groupby("SUBWAYENAME")
    .tail(1)
    .sort_values("departure_seconds")
)

print(
    last_trains[[
        "TRAIN_NO",
        "SUBWAYENAME",
        "ARRIVETIME",
        "LEFTTIME"
    ]].to_string(index=False)
)