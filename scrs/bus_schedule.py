
import re
import math
import pandas as pd

from pathlib import Path
from datetime import datetime


DATA_DIR = Path(__file__).resolve().parent / "data"

SNAPSHOT_DATE = "2026-12-10"

SNAPSHOT_DIR = (
    DATA_DIR
    / "bus_timetable_snapshots"
    / SNAPSHOT_DATE
)

DAY_SECONDS = 86400

# 비정상적인 자정 보정을 방지하기 위한 임시 기준
MAX_ROUTE_DURATION = 8 * 3600


# HH:MM 형식 변환
def parse_clock(value):

    value = str(value).strip()

    if not re.fullmatch(r"\d{2}:\d{2}", value):
        return None

    h, m = map(int, value.split(":"))

    if not 0 <= h < 24 or not 0 <= m < 60:
        return None

    return h * 3600 + m * 60


# 날짜가 포함된 노선 첫차·막차 변환
def parse_route_time(value):

    try:

        dt = datetime.strptime(
            str(value),
            "%Y%m%d%H%M%S"
        )

        base = datetime.strptime(
            SNAPSHOT_DATE,
            "%Y-%m-%d"
        )

        return int((dt - base).total_seconds())

    except ValueError:
        return None


# 노선 시작시각을 기준으로 자정 보정

ANCHOR_TOLERANCE = 30 * 60


def normalize_station_time(value, anchor):

    clock = parse_clock(value)

    if clock is None or anchor is None:
        return None

    anchor_minute = (anchor // 60) * 60

    offset = (
        clock - anchor_minute
    ) % DAY_SECONDS

    # 기준시각보다 조금 빠른 경우
    # 다음 날로 잘못 해석하는 문제 방지
    if offset >= DAY_SECONDS - ANCHOR_TOLERANCE:
        offset -= DAY_SECONDS

    if not -ANCHOR_TOLERANCE <= offset <= MAX_ROUTE_DURATION:
        return None

    result = anchor_minute + offset

    if result < 0:
        return None

    return result


# 배차간격 변환
def parse_headway(value):

    try:

        minutes = float(value)

        if not math.isfinite(minutes) or minutes <= 0:
            return None

        return minutes * 60

    except (ValueError, TypeError):
        return None


# 초 단위 시간을 표시용 문자열로 변환
def seconds_to_time(value):

    if pd.isna(value):
        return "-"

    h, remainder = divmod(int(value), 3600)
    m, s = divmod(remainder, 60)

    return f"{h:02d}:{m:02d}:{s:02d}"


def build_bus_schedule():

    routes = pd.read_excel(
        DATA_DIR / "bus_routes.xlsx",
        dtype=str,
        keep_default_na=False
    )

    info = pd.read_csv(
        SNAPSHOT_DIR / "bus_route_info.csv",
        dtype=str,
        keep_default_na=False
    )

    stations = pd.read_csv(
        SNAPSHOT_DIR / "bus_station_timetable.csv",
        dtype=str,
        keep_default_na=False
    )

    # 기존 그래프에 존재하는 정류장 키
    original_keys = set()

    for row in routes.to_dict("records"):

        key = (
            row["ROUTE_ID"].strip(),
            int(row["순번"]),
            row["NODE_ID"].strip()
        )

        original_keys.add(key)

    if info["busRouteId"].duplicated().any():
        raise ValueError("노선 기본정보 ID 중복")

    route_info = (
        info.set_index("busRouteId")
        .to_dict("index")
    )

    stations["seq_num"] = pd.to_numeric(
        stations["seq"]
    ).astype(int)

    if stations.duplicated(
        ["busRouteId", "seq_num"]
    ).any():

        raise ValueError("노선별 정류장 순번 중복")

    records = []

    for route_id, group in stations.groupby("busRouteId"):

        group = group.sort_values("seq_num")

        meta = route_info.get(route_id, {})

        first_anchor = parse_route_time(
            meta.get("firstBusTm", "")
        )

        last_anchor = parse_route_time(
            meta.get("lastBusTm", "")
        )

        headway = parse_headway(
            meta.get("term")
        )

        first_anchor_valid = (
            first_anchor is not None
            and 0 <= first_anchor < 2 * DAY_SECONDS
        )

        last_anchor_valid = (
            last_anchor is not None
            and 0 <= last_anchor < 2 * DAY_SECONDS
        )

        # 첫차가 막차보다 늦다면 첫차 추정에 사용하지 않음
        if (
            first_anchor_valid
            and last_anchor_valid
            and first_anchor > last_anchor
        ):
            first_anchor_valid = False

        # 첫차·막차 모두 자정이고 배차간격도 없는 경우
        # 운행 정보가 불명확하므로 일단 제외
        if (
            first_anchor is not None
            and first_anchor == last_anchor
            and first_anchor % DAY_SECONDS == 0
            and headway is None
        ):
            first_anchor_valid = False
            last_anchor_valid = False

        block_no = 0

        previous_order = None
        previous_first = None
        previous_last = None

        first_order = group["seq_num"].min()
        last_order = group["seq_num"].max()

        for row in group.to_dict("records"):

            order = row["seq_num"]
            station_id = row["station"].strip()
            name = row["stationNm"]
            ars_id = row["arsId"].strip()

            key = (
                route_id,
                order,
                station_id
            )

            graph_matched = key in original_keys

            
            first_sec = None
            last_sec = None

            status = "ok"
            first_status = "not_checked"
            last_anchor_delta_min = None

            if not graph_matched:

                status = "unmatched_graph"

            elif not last_anchor_valid:

                status = "invalid_route_anchor"

            else:

                # 막차 시간 검증
                last_sec = normalize_station_time(
                    row["lastTm"],
                    last_anchor
                )

                if last_sec is None:

                    status = "missing_or_invalid_time"

                else:

                    last_anchor_delta_min = (
                        last_sec
                        - (last_anchor // 60) * 60
                    ) / 60

                # 첫차 시간은 별도로 검증
                if first_anchor_valid:

                    first_sec = normalize_station_time(
                        row["beginTm"],
                        first_anchor
                    )

                    if first_sec is None:

                        first_status = "missing_or_invalid"

                    elif first_sec < (first_anchor // 60) * 60:

                        first_status = "earlier_than_anchor"

                    else:

                        first_status = "ok"

                else:

                    first_status = "invalid_anchor"

                # 첫차가 막차보다 늦은 경우
                # 첫차만 제외하고 막차는 유지
                if (
                    first_sec is not None
                    and last_sec is not None
                    and first_sec > last_sec
                ):

                    first_sec = None
                    first_status = "invalid_service_window"

                # 이전 정류장과 시간 순서 비교
                if (
                    status == "ok"
                    and previous_order is not None
                    and order == previous_order + 1
                ):

                    # 막차 순서가 역전된 경우
                    if last_sec < previous_last:

                        status = "time_reversal"

                    # 첫차 순서가 역전된 경우
                    # 첫차만 제외
                    if (
                        first_sec is not None
                        and previous_first is not None
                        and first_sec < previous_first
                    ):

                        first_sec = None
                        first_status = "time_reversal"


            # 잘못된 데이터를 가로질러 연결하지 않음
            if status != "ok":

                block_id = ""

                previous_order = None
                previous_first = None
                previous_last = None

            else:

                if (
                    previous_order is None
                    or order != previous_order + 1
                ):

                    block_no += 1

                block_id = f"{route_id}_{block_no}"

                previous_order = order
                previous_first = first_sec
                previous_last = last_sec

            # 가상·미정차 정류장은 승하차 후보에서 제외
            is_virtual = (
                "가상" in name
                or "미정차" in name
                or not re.fullmatch(r"\d{5}", ars_id)
                or ars_id == "00000"
            )

            board_candidate = (
                status == "ok"
                and not is_virtual
                and order != last_order
            )

            alight_candidate = (
                status == "ok"
                and not is_virtual
                and order != first_order
            )

            records.append({
                "route_id": route_id,
                "route_name": row["busRouteNm"],
                "station_order": order,
                "station_id": station_id,
                "station_name": name,
                "ars_id": ars_id,

                "first_time_raw": row["beginTm"],
                "last_time_raw": row["lastTm"],

                "first_bus_sec": first_sec,
                "last_bus_sec": last_sec,

                "headway_sec": headway,

                "direction": row["direction"],

                "is_turnaround":
                    row["transYn"] == "Y",

                "is_virtual": is_virtual,

                "graph_matched": graph_matched,

                "block_id": block_id,

                "board_candidate": board_candidate,
                "alight_candidate": alight_candidate,

                "status": status,

                "first_status": first_status,

                "last_anchor_delta_min":
                    last_anchor_delta_min,

                "snapshot_date": SNAPSHOT_DATE,
                "collected_at": row["collected_at"],

                "time_source": "api_estimated"
            })

    schedule = pd.DataFrame(records)

    schedule.to_csv(
        SNAPSHOT_DIR / "bus_schedule.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n===== 버스 시간표 전처리 완료 =====")

    print("전체 데이터:", schedule.shape)

    print("\n[시간표 검증 결과]")
    print(schedule["status"].value_counts())

    valid = schedule[
        schedule["status"] == "ok"
    ]

    print("\n===== 정상 시간표 정보 =====")

    print("정상 데이터:", len(valid))
    print("정상 시간표 보유 노선:", valid["route_id"].nunique())
    print("운행 구간 수:", valid["block_id"].nunique())

    print(
        "자정 이후 막차 기록:",
        (valid["last_bus_sec"] >= DAY_SECONDS).sum()
    )

    print(
        "배차간격 누락:",
        valid["headway_sec"].isna().sum()
    )

    print(
        "승차 후보 정류장 기록:",
        valid["board_candidate"].sum()
    )

    print(
        "하차 후보 정류장 기록:",
        valid["alight_candidate"].sum()
    )

    print("\n===== 첫차 시간 검증 결과 =====")
    print(schedule["first_status"].value_counts())

    print("\n===== 막차시간 복구 정보 =====")

    print(
        "막차 정상 / 첫차 사용 불가:",
        valid["first_bus_sec"].isna().sum()
    )

    print(
        "기준시각보다 빠른 막차:",
        (valid["last_anchor_delta_min"] < 0).sum()
    )

    print(
        "정상 데이터 비율:",
        round(len(valid) / len(schedule) * 100, 2),
        "%"
    )

    errors = schedule[
        schedule["status"] != "ok"
    ]

    errors.to_csv(
        SNAPSHOT_DIR / "bus_schedule_errors.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 753번 검증
    sample = schedule[
        schedule["route_id"] == "100100118"
    ].copy()

    sample["first_time"] = (
        sample["first_bus_sec"].apply(seconds_to_time)
    )

    sample["last_time"] = (
        sample["last_bus_sec"].apply(seconds_to_time)
    )

    print("\n===== 753번 시간표 검증 =====")

    print(
        sample[
            sample["station_order"].isin(
                [1, 2, 27, 50, 52, 53, 59, 60, 79, 104]
            )
        ][[
            "station_order",
            "station_name",
            "first_time",
            "last_time",
            "block_id",
            "status"
        ]].to_string(index=False)
    )

    return schedule


if __name__ == "__main__":

    build_bus_schedule()
