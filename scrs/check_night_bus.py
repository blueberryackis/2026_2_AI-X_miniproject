
import pandas as pd

from bus_schedule import SNAPSHOT_DIR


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

night_routes = info[
    info["busRouteNm"].str.startswith("N")
]

print("\n===== 심야버스 노선 기본정보 =====")

print(
    night_routes[[
        "busRouteNm",
        "firstBusTm",
        "lastBusTm",
        "term"
    ]].to_string(index=False)
)

night_schedule = schedule[
    schedule["route_name"].str.startswith("N")
]

print("\n===== 심야버스 검증 결과 =====")

print(
    pd.crosstab(
        night_schedule["route_name"],
        night_schedule["status"]
    ).to_string()
)

for name in ["N61", "N75", "N26"]:

    group = schedule[
        schedule["route_name"] == name
    ].copy()

    group["order"] = pd.to_numeric(
        group["station_order"]
    )

    group = group.sort_values("order")

    samples = pd.concat([
        group.head(8),
        group.iloc[::15],
        group[group["is_turnaround"] == "True"],
        group.tail(5)
    ])

    samples = (
        samples
        .drop_duplicates(["route_id", "order"])
        .sort_values("order")
    )

    print(f"\n===== {name} 시간표 표본 =====")

    print(
        samples[[
            "station_order",
            "station_name",
            "first_time_raw",
            "last_time_raw",
            "first_bus_sec",
            "last_bus_sec",
            "direction",
            "status"
        ]].to_string(index=False)
    )
