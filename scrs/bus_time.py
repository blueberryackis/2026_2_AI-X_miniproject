
import math

from datetime import datetime, timezone, timedelta


KST = timezone(timedelta(hours=9))


# 유효한 운행시간인지 확인
def is_valid_time(value):

    try:

        value = float(value)

        return math.isfinite(value) and value > 0

    except (TypeError, ValueError):

        return False


# 시간대별 버스 운행시간 계산
def calculate_bus_time(data, enter_at):

    dt = datetime.fromtimestamp(
        enter_at,
        tz=KST
    )

    hour = dt.hour

    is_weekend = dt.weekday() >= 5

    day_type = (
        "weekend"
        if is_weekend
        else "weekday"
    )

    # 1순위: 요일 유형 + 시간대별 운행시간
    hourly_times = data.get(
        f"{day_type}_times"
    )

    if hourly_times is not None:

        if len(hourly_times) > hour:

            duration = hourly_times[hour]

            if is_valid_time(duration):

                return (
                    float(duration),
                    f"bus_{day_type}_hour"
                )

    # 2순위: 평일 또는 주말 중앙값
    duration = data.get(
        f"{day_type}_travel_time"
    )

    if is_valid_time(duration):

        return (
            float(duration),
            f"bus_{day_type}_median"
        )

    # 3순위: 전체 운행시간 또는 추정값
    duration = data.get("travel_time")

    if is_valid_time(duration):

        source = data.get("time_source")

        return (
            float(duration),
            "bus_estimated"
            if source == "estimated"
            else "bus_overall_median"
        )

    raise ValueError(
        "유효한 버스 운행시간이 없습니다."
    )



if __name__ == "__main__":

    # 가상의 버스 간선 데이터
    data = {
        "travel_time": 100,
        "weekday_travel_time": 120,
        "weekend_travel_time": 90,
        "weekday_times": [None] * 24,
        "weekend_times": [None] * 24
    }

    data["weekday_times"][8] = 180
    data["weekday_times"][18] = 200
    data["weekend_times"][8] = 80

    tests = [
        ("평일 출근시간", 9, 8, 180),
        ("평일 퇴근시간", 9, 18, 200),
        ("평일 데이터 누락", 9, 3, 120),
        ("주말 오전", 12, 8, 80),
        ("주말 데이터 누락", 12, 18, 90)
    ]

    for name, day, hour, expected in tests:

        dt = datetime(
            2026, 12, day, hour, 0,
            tzinfo=KST
        )

        duration, source = calculate_bus_time(
            data,
            dt.timestamp()
        )

        print(
            name,
            "| 운행시간:", duration,
            "| 출처:", source,
            "| 검증:", duration == expected
        )

    # 전체 중앙값 fallback 검증
    duration, source = calculate_bus_time(
        {"travel_time": 100},
        dt.timestamp()
    )

    print(
        "전체 중앙값",
        "| 운행시간:", duration,
        "| 출처:", source,
        "| 검증:", duration == 100
    )
