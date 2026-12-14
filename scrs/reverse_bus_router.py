import time
import pandas as pd
import networkx as nx

from build_bus_graph import add_bus_graph
from bus_last_routing import BusLastRouter
from bus_transfer_routing import BusTransferRouter
from bus_schedule import seconds_to_time
from mobility_profile import MobilityProfile


def path_arrival(path):

    for leg in reversed(path):

        if leg["type"] in ("ride", "bus_ride"):

            arrival = leg["arrival"]

            if path[-1]["type"] == "egress_walk":

                arrival += (
                    path[-1]["duration"]
                    + path[-1]["alighting_seconds"]
                )

            return arrival

    return float("inf")


class ReverseBusRouter:

    def __init__(self, bus_router):

        self.bus_router = bus_router
        self.index = BusTransferRouter(bus_router)

    @staticmethod
    def update_label(labels, station_id, ready, path):

        previous = labels.get(station_id)

        if previous is None or ready > previous[0]:

            labels[station_id] = (ready, path)
            return True

        # 출발시각이 동일하면 도착시간 및 탑승 횟수 비교
        if ready == previous[0] and path and previous[1]:

            new_score = (
                -path_arrival(path),
                -len(path)
            )

            old_score = (
                -path_arrival(previous[1]),
                -len(previous[1])
            )

            if new_score > old_score:

                labels[station_id] = (ready, path)
                return True

        return False

    # 버스 탑승 1회에 해당하는 역방향 탐색
    def scan_round(
        self,
        previous_labels,
        profile,
        transfer_seconds=60,
        source_ids=None,
        carry_labels=True
    ):

        next_labels = (
            previous_labels.copy()
            if carry_labels
            else {}
        )

        search_count = 0
        update_count = 0
        skipped_count = 0

        boarding_time = (
            profile.boarding_buffer
            + profile.boarding_time
        )

        for end_id, (ready, path) in previous_labels.items():

            end_id = str(end_id)

            deadline = ready

            # 다음 교통수단도 버스라면 환승시간 차감
            is_transfer = (
                bool(path)
                and path[0]["type"] == "bus_ride"
            )

            if is_transfer:
                deadline -= transfer_seconds

            if deadline < 0:
                continue

            end_candidates = self.index.by_stop.get(
                end_id, []
            )

            for route_id, end_order in end_candidates:

                route = self.bus_router.routes[route_id]

                for start_order, start_id in (
                    self.index.by_route[route_id]
                ):

                    if start_order >= end_order:
                        continue

                    if start_id == end_id:
                        continue

                    if (
                        source_ids is not None
                        and start_id not in source_ids
                    ):
                        continue

                    row = route[start_order]

                    last = row["last_bus_sec"]

                    if pd.isna(last):
                        continue

                    # 해당 정류장의 이론상 최대 출발시각
                    upper_bound = min(last, deadline)

                    upper_bound -= boarding_time

                    previous = next_labels.get(start_id)

                    # 기존 결과보다 좋아질 수 없는 경우
                    if (
                        previous is not None
                        and previous[0] > upper_bound
                    ):

                        skipped_count += 1
                        continue

                    search_count += 1

                    bus = self.bus_router.find_last_bus(
                        route_id=route_id,
                        start_order=start_order,
                        end_order=end_order,
                        profile=profile,
                        arrival_deadline=deadline
                    )

                    if bus is None:
                        continue

                    ride = {
                        **bus,
                        "type": "bus_ride"
                    }

                    if is_transfer:

                        transfer = {
                            "type": "bus_transfer",
                            "station_id": end_id,
                            "station_name": bus["end"],
                            "duration": transfer_seconds
                        }

                        new_path = (
                            ride,
                            transfer
                        ) + path

                    else:

                        new_path = (ride,) + path

                    updated = self.update_label(
                        next_labels,
                        start_id,
                        bus["latest_ready"],
                        new_path
                    )

                    update_count += int(updated)

        print(
            "시간표 탐색:", search_count,
            "| 생략:", skipped_count,
            "| 라벨 갱신:", update_count,
            "| 도달 정류장:", len(next_labels)
        )

        return next_labels

    def search(
        self,
        start_id,
        end_id,
        profile,
        max_boardings=2,
        arrival_deadline=None,
        transfer_seconds=60
    ):

        start_id = str(start_id)
        end_id = str(end_id)

        if start_id == end_id:
            return None

        if max_boardings < 1:
            raise ValueError("최소 탑승 횟수는 1입니다.")

        # 도착 제한이 없으면 운행일 기준 다음 날 정오
        if arrival_deadline is None:
            arrival_deadline = 36 * 3600

        labels = {
            end_id: (arrival_deadline, ())
        }

        for round_no in range(1, max_boardings + 1):

            print(f"\n===== 라운드 {round_no} =====")

            started = time.perf_counter()

            # 마지막 라운드는 출발 정류장만 계산
            source_ids = (
                {start_id}
                if round_no == max_boardings
                else None
            )

            labels = self.scan_round(
                previous_labels=labels,
                profile=profile,
                transfer_seconds=transfer_seconds,
                source_ids=source_ids
            )

            print(
                "라운드 소요시간:",
                round(
                    time.perf_counter() - started,
                    3
                ),
                "초"
            )

        if start_id not in labels:
            return None

        ready, path = labels[start_id]

        rides = [
            leg for leg in path
            if leg["type"] == "bus_ride"
        ]

        if not rides:
            return None

        return {
            "start_id": start_id,
            "end_id": end_id,
            "latest_ready": ready,
            "departure": rides[0]["departure"],
            "arrival": rides[-1]["arrival"],
            "boardings": len(rides),
            "path": path
        }


def print_result(result):

    if result is None:

        print("현재 모델에서 경로 없음")
        return

    print("\n===== 버스 역방향 탐색 결과 =====")

    print(
        "최초 출발 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "최종 도착시각:",
        seconds_to_time(result["arrival"])
    )

    print("탑승 횟수:", result["boardings"])

    for leg in result["path"]:

        if leg["type"] == "bus_ride":

            print(f"\n[버스 {leg['route_name']}번]")

            print(leg["start"], "->", leg["end"])

            print(
                "출발:",
                seconds_to_time(leg["departure"])
            )

            print(
                "도착:",
                seconds_to_time(leg["arrival"])
            )

            print("시간 출처:", leg["time_source"])

        elif leg["type"] == "bus_transfer":

            print("\n[버스 환승]")

            print("정류장:", leg["station_name"])
            print("환승시간:", leg["duration"], "초")

    print(
        "\n전체 소요시간:",
        round(
            (
                result["arrival"]
                - result["latest_ready"]
            ) / 60,
            2
        ),
        "분"
    )


if __name__ == "__main__":

    G = nx.MultiDiGraph()

    add_bus_graph(G)

    bus_router = BusLastRouter(G)
    router = ReverseBusRouter(bus_router)

    profile = MobilityProfile()

    tests = [
        ("113000135", "118000070", None),
        ("113000135", "119000071", None),
        ("119000073", "112000064", None),
        ("113000135", "119000071", 23 * 3600 + 30 * 60),
        ("111000117", "119000071", None)
    ]

    for start_id, end_id, deadline in tests:

        print("\n===================================")
        print("출발:", start_id)
        print("목적지:", end_id)

        started = time.perf_counter()

        result = router.search(
            start_id=start_id,
            end_id=end_id,
            profile=profile,
            max_boardings=2,
            arrival_deadline=deadline
        )

        print_result(result)

        print(
            "\n전체 탐색시간:",
            round(
                time.perf_counter() - started,
                3
            ),
            "초"
        )