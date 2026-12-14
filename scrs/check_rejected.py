
import pandas as pd

from pathlib import Path
from collections import Counter

from subway_schedule import (
    time_to_seconds,
    get_adjacency
)


DATA_DIR = Path(__file__).resolve().parent / "data"

df = pd.read_csv(
    DATA_DIR / "subway_timetable.csv",
    encoding="utf-8-sig",
    dtype=str,
    keep_default_na=False
)

rejected = pd.read_csv(
    DATA_DIR / "subway_rejected_5.csv",
    encoding="utf-8-sig",
    dtype=str
)

df = df[df["graph_line"] == "5"].copy()

df["arrival_sec"] = (
    df["ARRIVETIME"].apply(time_to_seconds)
)

df["departure_sec"] = (
    df["LEFTTIME"].apply(time_to_seconds)
)

df["event_sec"] = df["arrival_sec"].fillna(
    df["departure_sec"]
)

adjacency = get_adjacency(5)

invalid_segments = Counter()

error_rows = []


for _, train in rejected.iterrows():

    day_type = train["day_type"]
    train_no = train["train_no"]

    group = df[
        (df["request_day_type"] == day_type)
        & (df["TRAIN_NO"] == train_no)
    ].sort_values("event_sec").reset_index(drop=True)

    for i in range(len(group) - 1):

        current = group.iloc[i]
        following = group.iloc[i + 1]

        start = current["graph_station_name"]
        end = following["graph_station_name"]

        if (start, end) not in adjacency:

            invalid_segments[(start, end)] += 1

            error_rows.append({
                "day_type": day_type,
                "train_no": train_no,
                "station_count": len(group),
                "from": start,
                "to": end,
                "departure": current["LEFTTIME"],
                "arrival": following["ARRIVETIME"],
                "origin": current["SUBWAYSNAME"],
                "destination": current["SUBWAYENAME"],
                "express": current["EXPRESS_YN"]
            })


errors = pd.DataFrame(error_rows)

print("\n===== 잘못 연결된 구간 집계 =====")

for (start, end), count in invalid_segments.most_common():

    print(f"{start} -> {end}: {count}개")


print("\n===== 주요 오류 열차 =====")

print(
    errors[
        errors["train_no"].isin([
            "5153",
            "5694",
            "5901",
            "5902",
            "5903"
        ])
    ].to_string(index=False)
)


print("\n===== 제외된 열차의 역사 수 분포 =====")

print(
    rejected["station_count"]
    .astype(int)
    .value_counts()
    .sort_index()
)


print("\n===== 제외된 열차의 종착역 분포 =====")

rejected_events = df.merge(
    rejected[["day_type", "train_no"]],
    left_on=["request_day_type", "TRAIN_NO"],
    right_on=["day_type", "train_no"]
)

print(
    rejected_events
    .drop_duplicates(
        subset=["day_type", "train_no"]
    )["SUBWAYENAME"]
    .value_counts()
)


errors.to_csv(
    DATA_DIR / "subway_invalid_segments_5.csv",
    encoding="utf-8-sig",
    index=False
)

print("\n오류 구간 분석 완료")

print("\n===== 제외된 열차의 막차 영향 확인 =====")

tests = [
    ("광화문", "하남시청", "23:56:20"),
    ("강동", "하남검단산", "24:26:20"),
    ("강동", "하남시청", "24:26:20"),
    ("강동", "상일동", "24:50:20"),
    ("강동", "마천", "24:34:20")
]

weekday = rejected_events[
    rejected_events["request_day_type"] == "1"
]

for start, end, last_time in tests:

    departures = weekday[
        weekday["graph_station_name"] == start
    ]

    arrivals = weekday[
        weekday["graph_station_name"] == end
    ]

    matched = departures.merge(
        arrivals,
        on="TRAIN_NO",
        suffixes=("_from", "_to")
    )

    candidates = matched[
        (
            matched["departure_sec_from"]
            > time_to_seconds(last_time)
        )
        & (
            matched["arrival_sec_to"]
            > matched["departure_sec_from"]
        )
    ]

    print(
        f"{start} -> {end}",
        "| 기존 막차 이후 제외 후보:",
        len(candidates)
    )

    if not candidates.empty:

        print(
            candidates[[
                "TRAIN_NO",
                "LEFTTIME_from",
                "ARRIVETIME_to",
                "SUBWAYENAME_from"
            ]].to_string(index=False)
        )