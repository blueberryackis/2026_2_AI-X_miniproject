
import math
import pandas as pd
import networkx as nx

from datetime import datetime, timedelta, timezone

from bus_schedule import (
    SNAPSHOT_DIR,
    SNAPSHOT_DATE,
    seconds_to_time
)

from build_bus_graph import add_bus_graph
from bus_time import calculate_bus_time
from mobility_profile import MobilityProfile


KST = timezone(timedelta(hours=9))


class BusLastRouter:

    def __init__(self, G):

        self.G = G

        self.base_date = datetime.fromisoformat(
            SNAPSHOT_DATE
        ).replace(tzinfo=KST)

        self.base_timestamp = self.base_date.timestamp()

        self.duration_cache = {}

        self.routes = {}

        self.load_schedules()


    def load_schedules(self):

        normal = pd.read_csv(
            SNAPSHOT_DIR / "bus_schedule.csv",
            dtype=str,
            keep_default_na=False
        )

        night = pd.read_csv(
            SNAPSHOT_DIR / "bus_night_windows.csv",
            dtype=str,
            keep_default_na=False
        )

        # 일반 버스와 심야버스 중복 제거
        normal = normal[
            ~normal["route_name"].str.startswith("N")
        ].copy()

        normal["bus_type"] = "normal"
        night["bus_type"] = "night"

        normal["valid"] = normal["status"] == "ok"

        night["valid"] = (
            night["window_status"] == "ok"
        )

        schedule = pd.concat(
            [normal, night],
            ignore_index=True
        )

        schedule["station_order"] = pd.to_numeric(
            schedule["station_order"]
        ).astype(int)

        numeric_columns = [
            "first_bus_sec",
            "last_bus_sec",
            "headway_sec"
        ]

        for column in numeric_columns:

            schedule[column] = pd.to_numeric(
                schedule[column],
                errors="coerce"
            )

        for route_id, group in schedule.groupby("route_id"):

            group = group.sort_values(
                "station_order"
            )

            self.routes[route_id] = (
                group.set_index("station_order")
                .to_dict("index")
            )

        print("\n===== 버스 탐색 데이터 로딩 =====")
        print("전체 노선:", len(self.routes))
        print("정상 시간 기록:", schedule["valid"].sum())


    # 출발 정류장부터 도착 정류장까지 구간 확보
    def get_segment(self, route_id, start_order, end_order):

        route = self.routes.get(str(route_id))

        if route is None or start_order >= end_order:
            return None

        segment = []

        for order in range(start_order, end_order + 1):

            row = route.get(order)

            if row is None or not row["valid"]:
                return None

            segment.append({
                **row,
                "station_order": order
            })

        start = segment[0]
        end = segment[-1]

        # 가상·미정차 정류장 승하차 방지
        if (
            start["is_virtual"] == "True"
            or end["is_virtual"] == "True"
        ):
            return None

        if start["bus_type"] == "normal":

            # 같은 운행 구간인지 검증
            blocks = {
                row["block_id"]
                for row in segment
            }

            if len(blocks) != 1 or "" in blocks:
                return None

        else:

            # 심야버스는 방향 변경 구간 제외
            directions = {
                row["direction"]
                for row in segment
            }

            if len(directions) != 1:
                return None

        return segment


    # 기존 버스 그래프에서 구간 간선 가져오기
    def get_ride_edges(self, route_id, segment):

        edges = []

        for current, following in zip(
            segment,
            segment[1:]
        ):

            u = (
                f"bus_{route_id}_"
                f"{current['station_order']}"
            )

            v = (
                f"bus_{route_id}_"
                f"{following['station_order']}"
            )

            if u not in self.G or v not in self.G:
                return None

            # 시간표와 그래프의 정류장 ID 검증
            if (
                str(self.G.nodes[u]["station_id"])
                != str(current["station_id"])
            ):
                return None

            if (
                str(self.G.nodes[v]["station_id"])
                != str(following["station_id"])
            ):
                return None

            edge_data = self.G.get_edge_data(
                u, v, default={}
            )

            candidates = [
                data
                for data in edge_data.values()
                if data.get("edge_type") == "ride"
            ]

            if len(candidates) != 1:
                return None

            edges.append(candidates[0])

        return edges


    # 해당 정류장의 운행 시간 범위 확인
    @staticmethod
    def within_window(row, arrival_sec):

        first_sec = row["first_bus_sec"]
        last_sec = row["last_bus_sec"]

        if (
            first_sec is None
            or last_sec is None
            or first_sec is pd.NA
            or last_sec is pd.NA
        ):
            return False

        return bool(
            first_sec <= arrival_sec <= last_sec
        )


    def simulate_trip(
        self,
        segment,
        edges,
        departure
    ):

        current_time = departure

        if not self.within_window(
            segment[0],
            current_time
        ):
            return None

        cache = self.duration_cache
        base_timestamp = self.base_timestamp

        for edge, station in zip(
            edges,
            segment[1:]
        ):

            # 운행일 자정 기준 시간대
            hour_index = int(
                current_time // 3600
            )

            # 간선과 시간대를 기준으로 캐싱
            cache_key = (
                id(edge),
                hour_index
            )

            duration = cache.get(cache_key)

            # 캐시에 없는 경우에만 계산
            if duration is None:

                enter_timestamp = (
                    base_timestamp
                    + hour_index * 3600
                )

                raw_duration, source = (
                    calculate_bus_time(
                        edge,
                        enter_timestamp
                    )
                )

                if (
                    not math.isfinite(raw_duration)
                    or raw_duration <= 0
                ):

                    duration = 0

                else:

                    duration = math.ceil(
                        raw_duration
                    )

                cache[cache_key] = duration

            if duration <= 0:
                return None

            current_time += duration

            if not self.within_window(
                station,
                current_time
            ):
                return None

        return current_time

    # 가장 늦은 탑승 가능 차량 탐색
    def find_last_bus(
        self,
        route_id,
        start_order,
        end_order,
        profile,
        arrival_deadline=None
    ):

        route_id = str(route_id)

        segment = self.get_segment(
            route_id,
            start_order,
            end_order
        )

        if segment is None:
            return None

        edges = self.get_ride_edges(
            route_id,
            segment
        )

        if edges is None:
            return None

        start = segment[0]
        end = segment[-1]

        first = start["first_bus_sec"]
        last = start["last_bus_sec"]
        headway = start["headway_sec"]

        if pd.isna(last):
            return None

        last = int(last)

        deadline = (
            float("inf")
            if arrival_deadline is None
            else arrival_deadline
        )

        boarding_buffer = (
            profile.boarding_buffer
            + profile.boarding_time
        )

        def make_result(departure, arrival, source):

            return {
                "route_id": route_id,
                "route_name": start["route_name"],
                "bus_type": start["bus_type"],
                "start": start["station_name"],
                "end": end["station_name"],
                "start_order": start_order,
                "end_order": end_order,
                "latest_ready":
                    departure - boarding_buffer,
                "departure": departure,
                "arrival": arrival,
                "travel_time": arrival - departure,
                "time_source": source,
                "snapshot_date": SNAPSHOT_DATE
            }

        # 1. 일반 버스의 막차 예정시간 우선 확인
        if start["bus_type"] == "normal":

            arrival = int(end["last_bus_sec"])

            if (
                arrival > last
                and arrival + profile.alighting_time
                <= deadline
            ):

                return make_result(
                    last,
                    arrival,
                    "api_last_pattern"
                )

            # 막차로 도착 불가능하면 이전 차량 탐색
            first_candidate = 1

        else:

            # 심야버스는 막차도 통계 기반으로 검증
            first_candidate = 0

        # 2. 이전 차량 추정에 필요한 데이터 확인
        if pd.isna(first):
            return None

        if pd.isna(headway) or headway <= 0:

            # 배차간격 없으면 이전 차량 추정 불가
            max_candidate = 0

        else:

            max_candidate = int(
                (last - first) // headway
            )

        # 3. 가장 늦은 차량부터 역순으로 탐색
        for k in range(
            first_candidate,
            max_candidate + 1
        ):

            if k == 0:

                departure = last

            else:

                departure = int(
                    last - k * headway
                )

            if departure < first:
                break

            if departure >= deadline:
                continue

            arrival = self.simulate_trip(
                segment,
                edges,
                departure
            )

            if arrival is None:
                continue

            if (
                arrival + profile.alighting_time
                > deadline
            ):
                continue

            return make_result(
                departure,
                arrival,
                "headway_travel_estimate"
            )

        return None


def print_result(result):

    if result is None:

        print("현재 데이터 및 추정 모델에서 후보 없음")
        return

    print(
        f"{result['route_name']}번 "
        f"({result['bus_type']})"
    )

    print(
        result["start"],
        "->",
        result["end"]
    )

    print(
        "정류장 도착 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "출발 예정/추정시각:",
        seconds_to_time(result["departure"])
    )

    print(
        "도착 예정/추정시각:",
        seconds_to_time(result["arrival"])
    )

    print(
        "이동시간:",
        round(result["travel_time"] / 60, 2),
        "분"
    )

    print("시간 산출 방식:", result["time_source"])
    print("데이터 기준일:", result["snapshot_date"])


if __name__ == "__main__":

    G = nx.MultiDiGraph()

    add_bus_graph(G)

    router = BusLastRouter(G)

    profile = MobilityProfile()

    # 753번 노선 기본 테스트
    tests = [
        (27, 38, None),
        (27, 50, None),
        (53, 79, None),

        # 숭실대입구역 23:30까지 도착
        (27, 50, 23 * 3600 + 30 * 60),

        # 숭실대입구역 23:00까지 도착
        (27, 50, 23 * 3600)
    ]

    for start, end, deadline in tests:

        print("\n=================================")

        print(
            "도착 제한시각:",
            seconds_to_time(deadline)
            if deadline is not None
            else "없음"
        )

        result = router.find_last_bus(
            route_id="100100118",
            start_order=start,
            end_order=end,
            profile=profile,
            arrival_deadline=deadline
        )

        print_result(result)

    # 심야버스 테스트
    night_tests = [
        ("N61", 7, 95),
        ("N75", 32, 77),
        ("N26", 32, 47)
    ]

    for name, start, end in night_tests:

        route_ids = [
            route_id
            for route_id, rows in router.routes.items()
            if next(iter(rows.values()))["route_name"]
            == name
        ]

        for route_id in route_ids:

            print("\n=================================")
            print("심야버스 테스트:", name)

            result = router.find_last_bus(
                route_id=route_id,
                start_order=start,
                end_order=end,
                profile=profile
            )

            print_result(result)
            print(
                "\n버스 이동시간 캐시 크기:",
                len(router.bus_router.duration_cache)
            )
