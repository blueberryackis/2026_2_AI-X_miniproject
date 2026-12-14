
import pandas as pd

from collections import Counter

from bus_schedule import (
    SNAPSHOT_DIR,
    parse_clock,
    parse_route_time,
    DAY_SECONDS,
    MAX_ROUTE_DURATION
)


schedule = pd.read_csv(
    SNAPSHOT_DIR / "bus_schedule.csv",
    dtype=str,
    keep_default_na=False
)

info = pd.read_csv(
    SNAPSHOT_DIR / "bus_route_info.csv",
    dtype=str,
    keep_default_na=False
)

meta = info.set_index("busRouteId").to_dict("index")


def diagnose_time(raw_time, anchor):

    clock = parse_clock(raw_time)

    if clock is None:
        return "raw_time_missing_or_invalid"

    if anchor is None:
        return "anchor_missing"

    anchor = (anchor // 60) * 60

    offset = (clock - anchor) % DAY_SECONDS

    if offset <= MAX_ROUTE_DURATION:
        return "normal"

    # 기준시각과 가장 가까운 시간 차이
    signed_offset = (
        (clock - anchor + DAY_SECONDS // 2)
        % DAY_SECONDS
        - DAY_SECONDS // 2
    )

    if -300 <= signed_offset < 0:
        return "earlier_than_anchor_5min"

    if -1800 <= signed_offset < -300:
        return "earlier_than_anchor_30min"

    if signed_offset < 0:
        return "earlier_than_anchor_over_30min"

    return "exceeds_max_duration"


errors = schedule[
    schedule["status"] == "missing_or_invalid_time"
]

first_errors = Counter()
last_errors = Counter()

records = []

for row in errors.to_dict("records"):

    route = meta.get(row["route_id"], {})

    first_anchor = parse_route_time(
        route.get("firstBusTm", "")
    )

    last_anchor = parse_route_time(
        route.get("lastBusTm", "")
    )

    first_reason = diagnose_time(
        row["first_time_raw"],
        first_anchor
    )

    last_reason = diagnose_time(
        row["last_time_raw"],
        last_anchor
    )

    first_errors[first_reason] += 1
    last_errors[last_reason] += 1

    records.append({
        "route_id": row["route_id"],
        "route_name": row["route_name"],
        "station_order": row["station_order"],
        "station_name": row["station_name"],
        "first_raw": row["first_time_raw"],
        "last_raw": row["last_time_raw"],
        "first_anchor": route.get("firstBusTm"),
        "last_anchor": route.get("lastBusTm"),
        "first_reason": first_reason,
        "last_reason": last_reason
    })


diagnosis = pd.DataFrame(records)

print("\n===== 첫차 시간 오류 원인 =====")

for reason, count in first_errors.most_common():
    print(reason, ":", count)


print("\n===== 막차 시간 오류 원인 =====")

for reason, count in last_errors.most_common():
    print(reason, ":", count)


print("\n===== 오류 발생 노선 TOP 20 =====")

print(
    errors["route_name"].value_counts().head(20)
)


print("\n===== 기준시간보다 빠른 막차 예시 =====")

print(
    diagnosis[
        diagnosis["last_reason"].str.startswith(
            "earlier_than_anchor"
        )
    ].head(15).to_string(index=False)
)


print("\n===== 최대 운행시간 초과 예시 =====")

print(
    diagnosis[
        diagnosis["last_reason"]
        == "exceeds_max_duration"
    ].head(10).to_string(index=False)
)


print("\n===== 노선 기준시각 오류 =====")

invalid_routes = schedule[
    schedule["status"] == "invalid_route_anchor"
]["route_id"].unique()

print(
    info[
        info["busRouteId"].isin(invalid_routes)
    ][[
        "busRouteId",
        "busRouteNm",
        "firstBusTm",
        "lastBusTm",
        "term"
    ]].to_string(index=False)
)


print("\n===== 시간 순서 역전 발생 노선 =====")

reversed_times = schedule[
    schedule["status"] == "time_reversal"
]

print(
    reversed_times["route_name"]
    .value_counts()
    .head(20)
)


print("\n===== 시간 순서 역전 예시 =====")

print(
    reversed_times[[
        "route_name",
        "station_order",
        "station_name",
        "first_time_raw",
        "last_time_raw"
    ]].head(20).to_string(index=False)
)


diagnosis.to_csv(
    SNAPSHOT_DIR / "bus_time_diagnosis.csv",
    encoding="utf-8-sig",
    index=False
)
