
import time
import networkx as nx

from collections import defaultdict

from build_graph import build_walk_graph
from build_bus_graph import add_bus_graph
from build_subway_graph import add_subway_graph

from connect_graph import (
    build_walk_tree,
    connect_transport_nodes
)

from mobility_profile import (
    MobilityProfile,
    make_weight_function
)

from bus_last_routing import BusLastRouter
from bus_transfer_routing import BusTransferRouter
from reverse_last_train import ReverseLastTrainRouter

from bus_schedule import seconds_to_time


class MultimodalLastRouter:

    def __init__(self, G):

        self.G = G

        self.bus_router = BusLastRouter(G)

        self.bus_index = BusTransferRouter(
            self.bus_router
        )

        self.train_router = ReverseLastTrainRouter(
            lines=range(1, 9)
        )

        # 도보 및 대중교통 접근 간선만 허용
        self.walk_graph = nx.subgraph_view(
            G,
            filter_edge=lambda u, v, k: (
                G[u][v][k].get("mode") == "walk"
                or G[u][v][k].get("edge_type") == "access"
            )
        )

        self.subway_nodes = {}
        self.walk_transfer_cache = {}

        for node, data in G.nodes(data=True):

            if data.get("node_type") == "subway_stop":

                self.subway_nodes[node] = (
                    int(data["line"]),
                    data["name"]
                )

        print("\n===== 통합 막차 탐색 준비 완료 =====")

        print(
            "지하철 역사:",
            len(self.subway_nodes)
        )

        print(
            "버스 정류장:",
            len(self.bus_index.by_stop)
        )



    def find_subway_transfers(
        self,
        station_id,
        profile,
        max_walk_seconds=600,
        reverse=False
    ):

        cache_key = (
            str(station_id),
            profile.walk_speed,
            max_walk_seconds,
            reverse
        )

        if cache_key in self.walk_transfer_cache:

            return self.walk_transfer_cache[cache_key]

        bus_node = f"bus_stop_{station_id}"

        graph = (
            self.walk_graph.reverse(copy=False)
            if reverse
            else self.walk_graph
        )

        if bus_node not in graph:
            return []

        distances = nx.single_source_dijkstra_path_length(
            graph,
            source=bus_node,
            cutoff=max_walk_seconds,
            weight=make_weight_function(profile)
        )

        transfers = []

        for node, duration in distances.items():

            if node not in self.subway_nodes:
                continue

            transfers.append({
                "subway_station":
                    self.subway_nodes[node],

                "subway_node": node,

                "walk_seconds": duration
            })

        self.walk_transfer_cache[cache_key] = transfers

        return transfers


    def search_subway_to_bus(
        self,
        start_subway,
        end_bus_id,
        profile,
        day_type=1,
        max_walk_seconds=600,
        station_exit_seconds=120,
        bus_uncertainty_seconds=120,
        arrival_deadline=None
    ):

        end_bus_id = str(end_bus_id)

        ends = self.bus_index.by_stop.get(
            end_bus_id, []
        )

        if not ends:
            return None

        # 1. 목적지로 이동할 수 있는 버스 후보 탐색
        best_buses = {}

        bus_search_count = 0

        for route_id, end_order in ends:

            for start_order, station_id in (
                self.bus_index.by_route[route_id]
            ):

                if start_order >= end_order:
                    continue

                if station_id == end_bus_id:
                    continue

                bus_search_count += 1

                result = self.bus_router.find_last_bus(
                    route_id=route_id,
                    start_order=start_order,
                    end_order=end_order,
                    profile=profile,
                    arrival_deadline=arrival_deadline
                )

                if result is None:
                    continue

                previous = best_buses.get(station_id)

                score = (
                    result["latest_ready"],
                    -result["arrival"]
                )

                if previous is None or score > (
                    previous["latest_ready"],
                    -previous["arrival"]
                ):

                    best_buses[station_id] = result

        print("버스 시간표 탐색 횟수:", bus_search_count)

        print(
            "버스 탑승 후보 정류장:",
            len(best_buses)
        )

        # 2. 버스 탑승 정류장 주변 지하철역 탐색
        initial_labels = {}

        transfer_count = 0

        for station_id, bus in best_buses.items():

            transfers = self.find_subway_transfers(
                station_id=station_id,
                profile=profile,
                max_walk_seconds=max_walk_seconds,
                reverse=True
            )

            for transfer in transfers:

                station = transfer["subway_station"]

                if station not in self.train_router.stations:
                    continue

                walk_seconds = transfer["walk_seconds"]

                transfer_duration = (
                    station_exit_seconds
                    + walk_seconds
                    + bus_uncertainty_seconds
                )

                # 지하철 하차 완료 한계시각
                subway_ready = (
                    bus["latest_ready"]
                    - transfer_duration
                )

                if subway_ready < 0:
                    continue

                transfer_count += 1

                walk_leg = {
                    "type": "subway_bus_walk",

                    "from": station,
                    "to": station_id,

                    "station_name": bus["start"],

                    "walk_seconds": walk_seconds,

                    "station_exit_seconds":
                        station_exit_seconds,

                    "uncertainty_seconds":
                        bus_uncertainty_seconds
                }

                bus_leg = {
                    **bus,
                    "type": "bus_ride"
                }

                path = (
                    walk_leg,
                    bus_leg
                )

                self.train_router.update_label(
                    initial_labels,
                    station,
                    subway_ready,
                    path
                )

        print("환승 후보 수:", transfer_count)

        print(
            "지하철 초기 라벨 수:",
            len(initial_labels)
        )

        if not initial_labels:
            return None

        # 3. 여러 지하철역을 동시에 역방향 탐색
        labels = self.train_router.scan_labels(
            initial_labels=initial_labels,
            profile=profile,
            day_type=day_type,
            max_boardings=4,
            require_ride=True
        )

        # 4. 출발 지하철역 경로 선택
        candidates = []

        for station, (ready, path) in labels.items():

            if station[1] != start_subway:
                continue

            trains = [
                leg for leg in path
                if leg["type"] == "ride"
            ]

            if not trains:
                continue

            buses = [
                leg for leg in path
                if leg["type"] == "bus_ride"
            ]

            if not buses:
                continue

            bus = buses[-1]

            candidates.append({
                "mode": "subway_bus",

                "start": start_subway,
                "end": bus["end"],

                "latest_ready": ready,

                "departure":
                    trains[0]["departure"],

                "arrival": bus["arrival"],

                "boardings":
                    len(trains) + len(buses),

                "path": path
            })

        if not candidates:
            return None

        return max(
            candidates,
            key=lambda r: (
                r["latest_ready"],
                -r["arrival"],
                -r["boardings"]
            )
        )


    def search_bus_to_subway(
        self,
        start_bus_id,
        end_subway,
        profile,
        day_type=1,
        max_walk_seconds=600,
        station_access_seconds=120,
        arrival_deadline=None,
        bus_uncertainty_seconds=120,
        labels=None
    ):

        start_bus_id = str(start_bus_id)

        # 1. 목적지 기준 전체 지하철 막차 탐색
        labels = self.train_router.search(
            start=None,
            end=end_subway,
            profile=profile,
            day_type=day_type,
            max_boardings=4,
            arrival_deadline=arrival_deadline,
            return_labels=True
        )

        if labels is None:

            labels = self.train_router.search(
                start=None,
                end=end_subway,
                profile=profile,
                day_type=day_type,
                max_boardings=4,
                arrival_deadline=arrival_deadline,
                return_labels=True
            )

        # 2. 출발 정류장에서 탑승 가능한 버스
        starts = self.bus_index.by_stop.get(
            start_bus_id,
            []
        )

        if not starts:
            return None

        bus_candidates = defaultdict(list)

        # 3. 버스로 접근 가능한 하차 정류장
        for route_id, start_order in starts:

            for end_order, station_id in (
                self.bus_index.by_route[route_id]
            ):

                if end_order <= start_order:
                    continue

                bus_candidates[station_id].append(
                    (
                        route_id,
                        start_order,
                        end_order
                    )
                )

        print(
            "탑승 후보 노선:",
            len(starts)
        )

        print(
            "버스 하차 후보 정류장:",
            len(bus_candidates)
        )

        best = None

        transfer_count = 0
        bus_search_count = 0

        # 4. 각 하차 정류장에서 지하철 환승 검증
        for station_id, candidates in (
            bus_candidates.items()
        ):

            transfers = self.find_subway_transfers(
                station_id,
                profile,
                max_walk_seconds
            )

            for transfer in transfers:

                station = transfer["subway_station"]

                if station not in labels:
                    continue

                subway_ready, subway_path = labels[station]

                rides = [
                    leg for leg in subway_path
                    if leg["type"] == "ride"
                ]

                # 실제 지하철 탑승이 있는 경로만 선택
                if not rides:
                    continue

                transfer_count += 1

                walk_seconds = transfer["walk_seconds"]

                total_transfer = (
                    walk_seconds
                    + station_access_seconds
                )

                # 버스 하차 완료 제한시각
                bus_deadline = (
                    subway_ready
                    - total_transfer
                    - bus_uncertainty_seconds
                )

                if bus_deadline < 0:
                    continue

                # 5. 지하철을 탈 수 있는 가장 늦은 버스
                for route_id, start_order, end_order in candidates:

                    bus_search_count += 1

                    bus = self.bus_router.find_last_bus(
                        route_id=route_id,
                        start_order=start_order,
                        end_order=end_order,
                        profile=profile,
                        arrival_deadline=bus_deadline
                    )

                    if bus is None:
                        continue

                    actual_ready = (
                        bus["arrival"]
                        + profile.alighting_time
                        + total_transfer
                    )

                    if (
                        actual_ready
                        + bus_uncertainty_seconds
                        > subway_ready
                    ):
                        continue

                    candidate = {
                        "start_bus_id": start_bus_id,
                        "end_subway": end_subway,

                        "latest_ready":
                            bus["latest_ready"],

                        "departure":
                            bus["departure"],

                        "arrival":
                            rides[-1]["arrival"],

                        "bus": bus,

                        "transfer_station": station,

                        "walk_seconds": walk_seconds,

                        "station_access_seconds":
                            station_access_seconds,

                        "transfer_margin":
                            subway_ready - actual_ready,

                        "subway_path": subway_path,

                        "boardings": 1 + len(rides)
                    }

                    score = (
                        candidate["latest_ready"],
                        -candidate["arrival"],
                        -candidate["boardings"]
                    )

                    if best is None:

                        best = candidate

                    else:

                        previous_score = (
                            best["latest_ready"],
                            -best["arrival"],
                            -best["boardings"]
                        )

                        if score > previous_score:

                            best = candidate

        print(
            "버스-지하철 환승 후보:",
            transfer_count
        )

        print(
            "버스 시간표 탐색 횟수:",
            bus_search_count
        )

        return best


    def search_walk_to_subway(
        self,
        start_bus_id,
        labels,
        profile,
        max_walk_seconds=600,
        station_access_seconds=120
    ):

        transfers = self.find_subway_transfers(
            start_bus_id,
            profile,
            max_walk_seconds
        )

        best = None

        for transfer in transfers:

            station = transfer["subway_station"]

            if station not in labels:
                continue

            subway_ready, subway_path = labels[station]

            rides = [
                leg for leg in subway_path
                if leg["type"] == "ride"
            ]

            if not rides:
                continue

            walk_seconds = transfer["walk_seconds"]

            latest_ready = (
                subway_ready
                - walk_seconds
                - station_access_seconds
            )

            if latest_ready < 0:
                continue

            candidate = {
                "mode": "walk_subway",

                "latest_ready": latest_ready,

                "departure": latest_ready,

                "arrival": rides[-1]["arrival"],

                "bus": None,

                "transfer_station": station,

                "walk_seconds": walk_seconds,

                "station_access_seconds":
                    station_access_seconds,

                "subway_path": subway_path,

                "boardings": len(rides)
            }

            score = (
                candidate["latest_ready"],
                -candidate["arrival"],
                -candidate["boardings"]
            )

            if best is None:

                best = candidate

            elif score > (
                best["latest_ready"],
                -best["arrival"],
                -best["boardings"]
            ):

                best = candidate

        return best


    def search(
        self,
        start_bus_id,
        end_subway,
        profile,
        day_type=1,
        arrival_deadline=None,
        bus_uncertainty_seconds=120
    ):

        # 목적지 기준 지하철 역방향 탐색
        labels = self.train_router.search(
            start=None,
            end=end_subway,
            profile=profile,
            day_type=day_type,
            max_boardings=4,
            arrival_deadline=arrival_deadline,
            return_labels=True
        )

        if not labels:
            return None

        # 도보 -> 지하철
        walk_result = self.search_walk_to_subway(
            start_bus_id=start_bus_id,
            labels=labels,
            profile=profile
        )

        # 버스 -> 지하철
        bus_result = self.search_bus_to_subway(
            start_bus_id=start_bus_id,
            end_subway=end_subway,
            profile=profile,
            day_type=day_type,
            arrival_deadline=arrival_deadline,
            bus_uncertainty_seconds=bus_uncertainty_seconds,
            labels=labels
        )

        if bus_result is not None:
            bus_result["mode"] = "bus_subway"

        print("\n===== 교통수단별 탐색 결과 =====")

        results = []

        for name, result in [
            ("도보 + 지하철", walk_result),
            ("버스 + 지하철", bus_result)
        ]:

            print(f"\n[{name}]")

            if result is None:

                print("경로 없음")
                continue

            print(
                "출발 기준시각:",
                seconds_to_time(result["latest_ready"])
            )

            print(
                "최종 도착시각:",
                seconds_to_time(result["arrival"])
            )

            print("탑승 횟수:", result["boardings"])

            results.append(result)

        if not results:
            return None

        best = max(
            results,
            key=lambda r: (
                r["latest_ready"],
                -r["arrival"],
                -r["boardings"]
            )
        )

        print("\n선택 경로:", best["mode"])

        return best



def print_subway_to_bus_result(result):

    if result is None:

        print("현재 모델에서 이용 가능한 경로 없음")
        return

    print("\n===== 지하철 -> 버스 막차 탐색 =====")

    print(
        result["start"],
        "->",
        result["end"]
    )

    print(
        "최초 승강장 도착 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "최종 도착시각:",
        seconds_to_time(result["arrival"])
    )

    print("탑승 횟수:", result["boardings"])

    for leg in result["path"]:

        if leg["type"] == "ride":

            print(f"\n[{leg['line']}호선]")

            print("열차번호:", leg["train_no"])
            print("종착역:", leg["destination"])

            print(
                leg["from"][1],
                "출발:",
                seconds_to_time(leg["departure"])
            )

            print(
                leg["to"][1],
                "도착:",
                seconds_to_time(leg["arrival"])
            )

        elif leg["type"] == "transfer":

            print("\n[지하철 환승]")

            print(
                leg["from"],
                "->",
                leg["to"]
            )

            print("환승시간:", leg["duration"], "초")

        elif leg["type"] == "subway_bus_walk":

            print("\n[지하철 -> 버스 환승]")

            print("하차역:", leg["from"])
            print("탑승 정류장:", leg["station_name"])

            print(
                "역 내부 이동시간:",
                leg["station_exit_seconds"],
                "초"
            )

            print(
                "도보 이동시간:",
                round(leg["walk_seconds"], 1),
                "초"
            )

            print(
                "추가 확보 여유시간:",
                leg["uncertainty_seconds"],
                "초"
            )

        elif leg["type"] == "bus_ride":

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
            print("데이터 기준일:", leg["snapshot_date"])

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


def print_result(result):

    if result is None:
        print("현재 모델에서 통합 경로 없음")
        return

    print("\n===== 통합 막차 탐색 결과 =====")

    mode = result.get("mode", "bus_subway")

    mode_names = {
        "walk_subway": "도보 + 지하철",
        "bus_subway": "버스 + 지하철"
    }

    print("선택 경로:", mode_names.get(mode, mode))

    print(
        "최초 출발 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "최종 도착시각:",
        seconds_to_time(result["arrival"])
    )

    print("전체 탑승 횟수:", result["boardings"])

    line, station = result["transfer_station"]

    # 버스 -> 지하철 경로
    if result["bus"] is not None:

        bus = result["bus"]

        print(f"\n[버스 {bus['route_name']}번]")

        print(
            bus["start"],
            "->",
            bus["end"]
        )

        print(
            "출발:",
            seconds_to_time(bus["departure"])
        )

        print(
            "도착:",
            seconds_to_time(bus["arrival"])
        )

        print("시간 출처:", bus["time_source"])
        print("데이터 기준일:", bus["snapshot_date"])

        print("\n[버스 -> 지하철 환승]")

        print("환승역:", line, "호선", station)

        print(
            "도보 이동시간:",
            round(result["walk_seconds"], 1),
            "초"
        )

        print(
            "역 내부 이동시간:",
            result["station_access_seconds"],
            "초"
        )

        print(
            "추가 여유시간:",
            round(result["transfer_margin"], 1),
            "초"
        )

    # 도보 -> 지하철 경로
    else:

        print("\n[출발지 -> 지하철 도보 이동]")

        print("탑승역:", line, "호선", station)

        print(
            "도보 이동시간:",
            round(result["walk_seconds"], 1),
            "초"
        )

        print(
            "역 내부 이동시간:",
            result["station_access_seconds"],
            "초"
        )

    # 지하철 탑승 및 환승 정보
    for leg in result["subway_path"]:

        if leg["type"] == "ride":

            print(f"\n[{leg['line']}호선]")

            print("열차번호:", leg["train_no"])
            print("종착역:", leg["destination"])

            print(
                leg["from"][1],
                "출발:",
                seconds_to_time(leg["departure"])
            )

            print(
                leg["to"][1],
                "도착:",
                seconds_to_time(leg["arrival"])
            )

        elif leg["type"] == "transfer":

            print("\n[지하철 환승]")

            print(
                leg["from"],
                "->",
                leg["to"]
            )

            print(
                "환승시간:",
                leg["duration"],
                "초"
            )

    # 전체 소요시간
    total_time = (
        result["arrival"]
        - result["latest_ready"]
    )

    print(
        "\n전체 소요시간:",
        round(total_time / 60, 2),
        "분"
    )


if __name__ == "__main__":

    started = time.perf_counter()

    # 전체 통합 그래프 생성
    G = build_walk_graph()

    add_bus_graph(G)
    add_subway_graph(G)

    tree, walk_nodes = build_walk_tree(G)

    connect_transport_nodes(
        G,
        tree,
        walk_nodes
    )

    router = MultimodalLastRouter(G)

    profile = MobilityProfile()

    print(
        "\n초기 그래프 구성시간:",
        round(time.perf_counter() - started, 2),
        "초"
    )

    tests = [
        # 연남동 -> 하남시청
        ("113000135", "하남시청"),

        # 숭실대입구역 인근 -> 하남검단산
        ("119000073", "하남검단산"),

        # 구산역4번출구 -> 하남시청
        ("111000117", "하남시청")
    ]

    tests = [
        ("하남시청", "113000135"),
        ("하남검단산", "119000071"),
        ("광화문", "111000117")
    ]

    for start, end_id in tests:

        print("\n===================================")
        print("출발역:", start)
        print("목적지 정류장:", end_id)

        started = time.perf_counter()

        result = router.search_subway_to_bus(
            start_subway=start,
            end_bus_id=end_id,
            profile=profile,
            day_type=1
        )

        print_subway_to_bus_result(result)

        print(
            "\n탐색 소요시간:",
            round(time.perf_counter() - started, 3),
            "초"
        )
