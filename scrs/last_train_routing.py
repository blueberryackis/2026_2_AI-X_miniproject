
import pandas as pd

from pathlib import Path
from functools import lru_cache

from mobility_profile import (
    MobilityProfile,
    calculate_edge_time
)

from subway_schedule import seconds_to_time


DATA_DIR = Path(__file__).resolve().parent / "data"


# 호선별 시간표 로딩 및 캐싱
@lru_cache(maxsize=8)
def load_schedule(line):

    df = pd.read_csv(
        DATA_DIR / f"subway_schedule_{line}.csv",
        encoding="utf-8-sig",
        dtype={
            "TRAIN_NO": str,
            "request_day_type": str
        }
    )

    return df


# 특정 역에서 특정 역까지 이용 가능한 직통 열차
def get_direct_trains(
    line,
    start,
    end,
    day_type=1
):

    schedule = load_schedule(line)

    df = schedule[
        schedule["request_day_type"] == str(day_type)
    ]

    departures = df[
        (df["graph_station_name"] == start)
        & df["departure_sec"].notna()
    ]

    arrivals = df[
        (df["graph_station_name"] == end)
        & df["arrival_sec"].notna()
    ]

    matched = departures.merge(
        arrivals,
        on=["request_day_type", "TRAIN_NO"],
        suffixes=("_from", "_to")
    )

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

    result = pd.DataFrame({
        "line": line,
        "train_no": valid["TRAIN_NO"],
        "start": start,
        "end": end,
        "departure": valid["departure_sec_from"],
        "arrival": valid["arrival_sec_to"],
        "destination": valid["SUBWAYENAME_from"]
    })

    return result.sort_values(
        "departure"
    ).reset_index(drop=True)


# 사용자별 환승 소요시간 계산
def get_transfer_duration(profile):

    transfer_edge = {
        "mode": "subway",
        "edge_type": "transfer",
        "length": 0,
        "travel_time": 180
    }

    walking_time = calculate_edge_time(
        transfer_edge,
        profile
    )

    return (
        profile.alighting_time
        + walking_time
        + profile.boarding_buffer
    )


# 환승 1회 포함 최종 막차 탐색
def find_last_transfer(
    start,
    transfer_station,
    end,
    first_line,
    second_line,
    profile,
    day_type=1
):

    # 첫 번째 교통수단
    first_trains = get_direct_trains(
        first_line,
        start,
        transfer_station,
        day_type
    )

    # 두 번째 교통수단
    second_trains = get_direct_trains(
        second_line,
        transfer_station,
        end,
        day_type
    )

    print(
        f"\n===== {start} -> "
        f"{transfer_station} -> {end} ====="
    )

    print(
        "첫 번째 노선 이용 가능 열차:",
        len(first_trains)
    )

    print(
        "두 번째 노선 이용 가능 열차:",
        len(second_trains)
    )

    if first_trains.empty or second_trains.empty:

        print("이용 가능한 열차 없음")

        return None

    transfer_duration = get_transfer_duration(
        profile
    )

    print(
        "필요 환승시간:",
        round(transfer_duration, 1),
        "초"
    )

    # 가능한 모든 열차 조합 생성
    combinations = first_trains.merge(
        second_trains,
        how="cross",
        suffixes=("_first", "_second")
    )

    # 두 열차 사이에 확보된 환승시간
    combinations["available_transfer_time"] = (
        combinations["departure_second"]
        - combinations["arrival_first"]
    )

    # 사용자별 환승시간을 충족하는 조합만 선택
    valid = combinations[
        combinations["available_transfer_time"]
        >= transfer_duration
    ].copy()

    print("전체 열차 조합:", len(combinations))
    print("환승 가능 조합:", len(valid))

    if valid.empty:

        print("환승 가능한 운행 일정 없음")

        return None

    # 필수 환승시간을 제외한 추가 여유시간
    valid["transfer_margin"] = (
        valid["available_transfer_time"]
        - transfer_duration
    )

    # 가장 늦게 출발하는 경로 우선
    # 출발시간이 동일하면 빨리 도착하는 경로 우선
    valid = valid.sort_values(
        ["departure_first", "arrival_second"],
        ascending=[False, True]
    )

    best = valid.iloc[0]

    latest_ready = (
        best["departure_first"]
        - profile.boarding_buffer
    )

    result = {
        "start": start,
        "transfer_station": transfer_station,
        "end": end,

        "first_line": first_line,
        "first_train": best["train_no_first"],
        "first_destination": best["destination_first"],

        "first_departure": best["departure_first"],
        "first_arrival": best["arrival_first"],

        "second_line": second_line,
        "second_train": best["train_no_second"],
        "second_destination": best["destination_second"],

        "second_departure": best["departure_second"],
        "second_arrival": best["arrival_second"],

        "required_transfer_time": transfer_duration,

        "available_transfer_time":
            best["available_transfer_time"],

        "transfer_margin": best["transfer_margin"],

        "latest_ready": latest_ready,

        "total_time": (
            best["arrival_second"]
            - best["departure_first"]
        )
    }

    return result


# 탐색 결과 출력
def print_result(result):

    if result is None:
        return

    print("\n===== 최종 막차 경로 =====")

    print(
        "최초 승강장 권장 도착시간:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        f"\n[{result['first_line']}호선]"
    )

    print("열차번호:", result["first_train"])
    print("종착역:", result["first_destination"])

    print(
        result["start"],
        "출발:",
        seconds_to_time(result["first_departure"])
    )

    print(
        result["transfer_station"],
        "도착:",
        seconds_to_time(result["first_arrival"])
    )

    print("\n[환승 정보]")

    print(
        "확보된 환승시간:",
        round(result["available_transfer_time"], 1),
        "초"
    )

    print(
        "필요 환승시간:",
        round(result["required_transfer_time"], 1),
        "초"
    )

    print(
        "추가 환승 여유시간:",
        round(result["transfer_margin"], 1),
        "초"
    )

    print(
        f"\n[{result['second_line']}호선]"
    )

    print("열차번호:", result["second_train"])
    print("종착역:", result["second_destination"])

    print(
        result["transfer_station"],
        "출발:",
        seconds_to_time(result["second_departure"])
    )

    print(
        result["end"],
        "도착:",
        seconds_to_time(result["second_arrival"])
    )

    print(
        "\n전체 소요시간:",
        round(result["total_time"] / 60, 2),
        "분"
    )


if __name__ == "__main__":

    profile = MobilityProfile(
        walk_speed=1.3,
        alighting_time=10,
        transfer_time=180,
        boarding_buffer=20
    )

    # 7호선 -> 5호선
    result = find_last_transfer(
        start="건대입구",
        transfer_station="군자",
        end="하남시청",
        first_line=7,
        second_line=5,
        profile=profile,
        day_type=1
    )

    print_result(result)

    # 2호선 -> 5호선
    result = find_last_transfer(
        start="잠실",
        transfer_station="왕십리",
        end="하남시청",
        first_line=2,
        second_line=5,
        profile=profile,
        day_type=1
    )

    print_result(result)

    # 8호선 -> 5호선
    result = find_last_transfer(
        start="잠실",
        transfer_station="천호",
        end="하남시청",
        first_line=8,
        second_line=5,
        profile=profile,
        day_type=1
    )

    print_result(result)