
import pandas as pd

from pathlib import Path
from subway_schedule import seconds_to_time


DATA_DIR = Path(__file__).resolve().parent / "data"

schedule = pd.read_csv(
    DATA_DIR / "subway_schedule_5.csv",
    encoding="utf-8-sig",
    dtype={
        "TRAIN_NO": str,
        "request_day_type": str
    }
)


def find_last_train(
    start,
    end,
    day_type=1,
    boarding_buffer=20
):

    df = schedule[
        schedule["request_day_type"] == str(day_type)
    ]

    # 출발역의 승차 가능 열차
    departures = df[
        (df["graph_station_name"] == start)
        & df["departure_sec"].notna()
    ].copy()

    # 목적지역의 하차 가능 열차
    arrivals = df[
        (df["graph_station_name"] == end)
        & df["arrival_sec"].notna()
    ].copy()

    # 동일 열차의 출발 및 도착 기록 연결
    matched = departures.merge(
        arrivals,
        on=["request_day_type", "TRAIN_NO"],
        suffixes=("_from", "_to")
    )

    # 출발역이 목적지역보다 앞에 있는 경우만 허용
    valid = matched[
        (
            matched["event_seq_from"]
            < matched["event_seq_to"]
        )
        & (
            matched["departure_sec_from"]
            < matched["arrival_sec_to"]
        )
    ].copy()

    print(f"\n===== {start} -> {end} =====")
    print("이용 가능 열차:", valid["TRAIN_NO"].nunique())

    if valid.empty:

        print("직통 운행 일정 없음")
        return None

    valid["travel_time"] = (
        valid["arrival_sec_to"]
        - valid["departure_sec_from"]
    )

    valid = valid.sort_values(
        "departure_sec_from",
        ascending=False
    )

    print("\n[마지막 열차 3개]")

    print(
        valid.head(3)[[
            "TRAIN_NO",
            "SUBWAYENAME_from",
            "LEFTTIME_from",
            "ARRIVETIME_to",
            "travel_time"
        ]].to_string(index=False)
    )

    last = valid.iloc[0]

    departure = last["departure_sec_from"]
    arrival = last["arrival_sec_to"]

    print("\n[최종 막차]")

    print("열차번호:", last["TRAIN_NO"])
    print("종착역:", last["SUBWAYENAME_from"])
    print("출발시간:", seconds_to_time(departure))
    print("도착시간:", seconds_to_time(arrival))

    print(
        "승강장 권장 도착시간:",
        seconds_to_time(departure - boarding_buffer)
    )

    print(
        "열차 이동시간:",
        round((arrival - departure) / 60, 2),
        "분"
    )

    return last


if __name__ == "__main__":

    find_last_train("광화문", "하남시청")

    find_last_train("강동", "하남검단산")

    find_last_train("강동", "상일동")

    find_last_train("강동", "마천")

    find_last_train("강동", "하남시청")
