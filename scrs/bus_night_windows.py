import pandas as pd

from bus_schedule import (
    SNAPSHOT_DIR,
    parse_clock,
    parse_route_time,
    seconds_to_time
)


DAY_SECONDS = 86400


def normalize_night_time(value):

    clock = parse_clock(value)

    if clock is None:
        return None

    # 저녁 18시 이후
    if clock >= 18 * 3600:
        return clock

    # 다음 날 오전 12시 이전
    if clock < 12 * 3600:
        return clock + DAY_SECONDS

    # 심야 운행 범위를 벗어난 값
    return None


def build_night_windows():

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

    meta = info.set_index(
        "busRouteId"
    ).to_dict("index")

    night = schedule[
        schedule["route_name"].str.startswith("N")
    ].copy()

    records = []

    for row in night.to_dict("records"):

        route = meta.get(row["route_id"], {})

        first_anchor = parse_route_time(
            route.get("firstBusTm", "")
        )

        last_anchor = parse_route_time(
            route.get("lastBusTm", "")
        )

        anchor_valid = (
            first_anchor is not None
            and last_anchor is not None
            and 18 * 3600 <= first_anchor
            <= last_anchor < 36 * 3600
        )

        first_sec = normalize_night_time(
            row["first_time_raw"]
        )

        last_sec = normalize_night_time(
            row["last_time_raw"]
        )

        status = "ok"

        if row["graph_matched"] != "True":
            status = "unmatched_graph"

        elif not anchor_valid:
            status = "invalid_route_anchor"

        elif first_sec is None or last_sec is None:
            status = "missing_time"

        elif first_sec > last_sec:
            status = "invalid_service_window"

        records.append({
            **row,

            "first_bus_sec": first_sec,
            "last_bus_sec": last_sec,

            "window_status": status,

            "time_source": "api_station_window"
        })

    windows = pd.DataFrame(records)

    windows["station_order"] = pd.to_numeric(
        windows["station_order"]
    )

    windows = windows.sort_values([
        "route_id",
        "station_order"
    ])

    windows.to_csv(
        SNAPSHOT_DIR / "bus_night_windows.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n===== 심야버스 시간 범위 검증 =====")

    print(
        pd.crosstab(
            windows["route_name"],
            windows["window_status"]
        ).to_string()
    )

    valid = windows[
        windows["window_status"] == "ok"
    ]

    print("\n전체 데이터:", len(windows))
    print("정상 시간 범위:", len(valid))
    print("활용 가능 노선:", valid["route_id"].nunique())

    print(
        "정상 비율:",
        round(len(valid) / len(windows) * 100, 2),
        "%"
    )

    for name in ["N61", "N75", "N26"]:

        sample = valid[
            valid["route_name"] == name
        ].copy()

        sample["first_time"] = (
            sample["first_bus_sec"].apply(seconds_to_time)
        )

        sample["last_time"] = (
            sample["last_bus_sec"].apply(seconds_to_time)
        )

        print(f"\n===== {name} 시간 범위 =====")

        print(
            sample.iloc[::15][[
                "station_order",
                "station_name",
                "first_time",
                "last_time",
                "direction"
            ]].to_string(index=False)
        )

    return windows


if __name__ == "__main__":

    build_night_windows()