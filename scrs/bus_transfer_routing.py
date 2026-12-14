
import time
import networkx as nx

from collections import defaultdict
from functools import lru_cache

from build_bus_graph import add_bus_graph

from bus_last_routing import (
    BusLastRouter,
    print_result
)

from bus_schedule import seconds_to_time
from mobility_profile import MobilityProfile


class BusTransferRouter:

    def __init__(self, bus_router):

        self.bus_router = bus_router

        self.by_stop = defaultdict(list)
        self.by_route = defaultdict(list)

        self.build_index()


    # 정류장별 이용 가능 노선 인덱스
    def build_index(self):

        for route_id, rows in self.bus_router.routes.items():

            for order, row in rows.items():

                if not row["valid"]:
                    continue

                if row["is_virtual"] == "True":
                    continue

                station_id = str(row["station_id"])

                node = f"bus_{route_id}_{order}"

                if node not in self.bus_router.G:
                    continue

                graph_station = str(
                    self.bus_router.G.nodes[node]["station_id"]
                )

                if graph_station != station_id:
                    continue

                self.by_stop[station_id].append(
                    (route_id, order)
                )

                self.by_route[route_id].append(
                    (order, station_id)
                )

        for rows in self.by_route.values():

            rows.sort()

        print("\n===== 버스 환승 인덱스 생성 =====")
        print("정류장 수:", len(self.by_stop))
        print("노선 수:", len(self.by_route))


    def search(
        self,
        start_id,
        end_id,
        profile,
        arrival_deadline=None,
        transfer_seconds=60,
        allow_direct=True
    ):

        start_id = str(start_id)
        end_id = str(end_id)

        if start_id == end_id:
            return None

        if transfer_seconds < 0:
            raise ValueError("환승시간은 음수일 수 없습니다.")

        starts = self.by_stop.get(start_id, [])
        ends = self.by_stop.get(end_id, [])

        if not starts or not ends:
            return None

        best = None

        # 동일한 구간의 반복 계산 방지
        @lru_cache(maxsize=None)
        def find_bus(route_id, start, end, deadline):

            return self.bus_router.find_last_bus(
                route_id=route_id,
                start_order=start,
                end_order=end,
                profile=profile,
                arrival_deadline=deadline
            )


        def update_best(legs, transfer_id=None):

            nonlocal best

            candidate = {
                "start_id": start_id,
                "end_id": end_id,

                "latest_ready":
                    legs[0]["latest_ready"],

                "departure":
                    legs[0]["departure"],

                "arrival":
                    legs[-1]["arrival"],

                "boardings": len(legs),

                "transfer_id": transfer_id,

                "transfer_seconds":
                    transfer_seconds if transfer_id else 0,

                "legs": legs
            }

            # 우선순위:
            # 1. 가장 늦은 출발 준비시각
            # 2. 가장 빠른 도착
            # 3. 가장 적은 탑승 횟수

            score = (
                candidate["latest_ready"],
                -candidate["arrival"],
                -candidate["boardings"]
            )

            if best is None:

                best = candidate
                return

            previous_score = (
                best["latest_ready"],
                -best["arrival"],
                -best["boardings"]
            )

            if score > previous_score:

                best = candidate


        # 1. 직통 버스 탐색
        if allow_direct:

            for first_route, start_order in starts:

                for last_route, end_order in ends:

                    if first_route != last_route:
                        continue

                    if start_order >= end_order:
                        continue

                    result = find_bus(
                        first_route,
                        start_order,
                        end_order,
                        arrival_deadline
                    )

                    if result is not None:

                        update_best([result])


        # 2. 출발지에서 접근 가능한 환승 정류장
        first_legs = defaultdict(list)

        for route_id, start_order in starts:

            for order, station_id in self.by_route[route_id]:

                if order <= start_order:
                    continue

                if station_id in (start_id, end_id):
                    continue

                first_legs[station_id].append(
                    (route_id, start_order, order)
                )


        # 3. 목적지로 이동 가능한 환승 정류장
        second_legs = defaultdict(list)

        for route_id, end_order in ends:

            for order, station_id in self.by_route[route_id]:

                if order >= end_order:
                    continue

                if station_id in (start_id, end_id):
                    continue

                second_legs[station_id].append(
                    (route_id, order, end_order)
                )


        # 양쪽에서 공통으로 이용 가능한 정류장
        transfer_stations = (
            first_legs.keys()
            & second_legs.keys()
        )

        print(
            "환승 후보 정류장:",
            len(transfer_stations)
        )


        # 4. 역방향 환승 탐색
        for transfer_id in sorted(transfer_stations):

            for route2, start2, end2 in second_legs[transfer_id]:

                # 두 번째 버스를 먼저 계산
                second = find_bus(
                    route2,
                    start2,
                    end2,
                    arrival_deadline
                )

                if second is None:
                    continue

                # 첫 번째 버스 하차 완료 제한시각
                first_deadline = (
                    second["latest_ready"]
                    - transfer_seconds
                )

                if first_deadline < 0:
                    continue

                for route1, start1, end1 in first_legs[transfer_id]:

                    # 동일 노선 재탑승은 기본형에서 제외
                    if route1 == route2:
                        continue

                    first = find_bus(
                        route1,
                        start1,
                        end1,
                        first_deadline
                    )

                    if first is None:
                        continue

                    # 환승 가능 여부 최종 검증
                    ready_at = (
                        first["arrival"]
                        + profile.alighting_time
                        + transfer_seconds
                    )

                    if ready_at > second["latest_ready"]:
                        continue

                    update_best(
                        [first, second],
                        transfer_id
                    )

        print("캐시 정보:", find_bus.cache_info())

        return best


def print_transfer_result(result, profile):

    if result is None:

        print("현재 모델에서 이용 가능한 경로 없음")
        return

    print("\n===== 버스 자동 막차 탐색 결과 =====")

    print(
        "정류장 도착 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "최종 도착시각:",
        seconds_to_time(result["arrival"])
    )

    print("버스 탑승 횟수:", result["boardings"])

    for i, leg in enumerate(result["legs"]):

        print(f"\n[버스 {i + 1}]")

        print_result(leg)

        if i < len(result["legs"]) - 1:

            following = result["legs"][i + 1]

            available = (
                following["departure"]
                - leg["arrival"]
            )

            required = (
                profile.alighting_time
                + result["transfer_seconds"]
                + profile.boarding_time
                + profile.boarding_buffer
            )

            print("\n[환승]")
            print("환승 정류장:", leg["end"])
            print("환승 가능시간:", available, "초")
            print("필요 환승시간:", required, "초")
            print("남는 여유시간:", available - required, "초")

    print(
        "\n전체 이동시간:",
        round(
            (result["arrival"] - result["departure"])
            / 60,
            2
        ),
        "분"
    )


if __name__ == "__main__":

    G = nx.MultiDiGraph()

    add_bus_graph(G)

    bus_router = BusLastRouter(G)
    router = BusTransferRouter(bus_router)

    profile = MobilityProfile()

    tests = [
        # 연남동 -> 여의도역6번출구
        ("113000135", "118000070", None),

        # 연남동 -> 숭실대입구역
        ("113000135", "119000071", None),

        # 숭실대입구역 -> 연희동대우아파트
        ("119000073", "112000064", None),

        # 숭실대입구역 23:30 도착 조건
        ("113000135", "119000071", 23 * 3600 + 30 * 60),

        # 구산역4번출구 -> 숭실대입구역
        ("111000117", "119000071", None)
    ]

    for start_id, end_id, deadline in tests:

        print("\n===================================")
        print("출발 정류장 ID:", start_id)
        print("도착 정류장 ID:", end_id)

        started = time.perf_counter()

        result = router.search(
            start_id=start_id,
            end_id=end_id,
            profile=profile,
            arrival_deadline=deadline
        )

        print_transfer_result(result, profile)

        print(
            "탐색 소요시간:",
            round(time.perf_counter() - started, 3),
            "초"
        )

    # 환승 경로만 탐색하는 추가 테스트
    print("\n===== 환승 경로 단독 테스트 =====")

    result = router.search(
        start_id="113000135",
        end_id="119000071",
        profile=profile,
        allow_direct=False
    )

    print_transfer_result(result, profile)
