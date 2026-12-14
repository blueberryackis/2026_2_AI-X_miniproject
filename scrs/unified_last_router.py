
import time
import pandas as pd
import networkx as nx
import cProfile
import pstats

from collections import defaultdict

from multimodal_last_routing import MultimodalLastRouter
from reverse_bus_router import (
    ReverseBusRouter,
    path_arrival
)

from build_graph import build_walk_graph
from build_bus_graph import add_bus_graph
from build_subway_graph import add_subway_graph

from connect_graph import (
    build_walk_tree,
    connect_transport_nodes
)

from mobility_profile import (
    MobilityProfile,
    calculate_edge_time,
    make_weight_function
)

from bus_schedule import seconds_to_time


class UnifiedLastRouter(MultimodalLastRouter):

    def __init__(self, G):

        super().__init__(G)

        self.reverse_bus = ReverseBusRouter(
            self.bus_router
        )

        self.cross_cache = {}


    # ----------------------------------
    # 공통 라벨 갱신
    # ----------------------------------

    @staticmethod
    def update_label(labels, station, ready, path):

        if ready < 0:
            return False

        previous = labels.get(station)

        if previous is None or ready > previous[0]:

            labels[station] = (ready, path)
            return True

        if (
            ready == previous[0]
            and path
            and previous[1]
        ):

            if (
                path_arrival(path)
                < path_arrival(previous[1])
            ):

                labels[station] = (ready, path)
                return True

        return False


    # ----------------------------------
    # 버스-지하철 도보 환승 인덱스
    # ----------------------------------

    def build_cross_index(
        self,
        profile,
        max_walk_seconds=600
    ):

        cache_key = (
            profile.walk_speed,
            max_walk_seconds
        )

        if cache_key in self.cross_cache:

            return self.cross_cache[cache_key]

        started = time.perf_counter()

        incoming = defaultdict(list)
        outgoing = defaultdict(list)

        weight = make_weight_function(profile)

        forward_graph = self.walk_graph

        reverse_graph = self.walk_graph.reverse(
            copy=False
        )

        valid_bus_stops = set(
            self.bus_index.by_stop
        )

        def add_link(source, target, duration):

            incoming[target].append(
                (source, duration)
            )

            outgoing[source].append(
                (target, duration)
            )

        total = len(self.subway_nodes)

        for i, (node, station) in enumerate(
            self.subway_nodes.items(),
            start=1
        ):

            train_key = ("subway", station)

            for reverse, graph in [
                (False, forward_graph),
                (True, reverse_graph)
            ]:

                distances = (
                    nx.single_source_dijkstra_path_length(
                        graph,
                        source=node,
                        cutoff=max_walk_seconds,
                        weight=weight
                    )
                )

                for target, duration in distances.items():

                    if not target.startswith("bus_stop_"):
                        continue

                    station_id = target.removeprefix(
                        "bus_stop_"
                    )

                    if station_id not in valid_bus_stops:
                        continue

                    bus_key = ("bus", station_id)

                    if reverse:

                        # 버스 -> 지하철
                        add_link(
                            bus_key,
                            train_key,
                            duration
                        )

                    else:

                        # 지하철 -> 버스
                        add_link(
                            train_key,
                            bus_key,
                            duration
                        )

            if i % 50 == 0 or i == total:

                print(
                    "도보 환승 인덱스:",
                    i, "/", total
                )

        result = (incoming, outgoing)

        self.cross_cache[cache_key] = result

        print("\n===== 도보 환승 인덱스 완료 =====")

        print(
            "방향별 환승 연결 수:",
            sum(len(v) for v in incoming.values())
        )

        print(
            "구성시간:",
            round(time.perf_counter() - started, 3),
            "초"
        )

        return result


    # ----------------------------------
    # 지하철 탑승 1회 역방향 탐색
    # ----------------------------------

    def scan_train_round(
        self,
        previous_labels,
        profile,
        day_type=1,
        source_ids=None
    ):

        trips = self.train_router.load_trips(
            day_type
        )

        next_labels = {}

        boarding_time = (
            profile.boarding_buffer
            + profile.boarding_time
        )

        for trip in trips:

            exit_choice = None

            for event in reversed(trip["events"]):

                station = event["station"]
                departure = event["departure"]
                arrival = event["arrival"]

                can_board = (
                    source_ids is None
                    or station in source_ids
                )

                if (
                    can_board
                    and exit_choice is not None
                    and pd.notna(departure)
                ):

                    exit_event, exit_path = exit_choice

                    if departure < exit_event["arrival"]:

                        ready = departure - boarding_time

                        ride = {
                            "type": "ride",
                            "line": trip["line"],
                            "train_no": trip["train_no"],
                            "destination": trip["destination"],
                            "from": station,
                            "to": exit_event["station"],
                            "departure": departure,
                            "arrival": exit_event["arrival"]
                        }

                        path = (ride,) + exit_path

                        self.update_label(
                            next_labels,
                            station,
                            ready,
                            path
                        )

                target = previous_labels.get(station)

                if (
                    target is not None
                    and pd.notna(arrival)
                    and arrival + profile.alighting_time
                    <= target[0]
                ):

                    exit_choice = (
                        event,
                        target[1]
                    )

        return next_labels


    # ----------------------------------
    # 이전 라운드 결과에서 환승 제약 생성
    # ----------------------------------

    def build_transfer_deadlines(
        self,
        bus_labels,
        train_labels,
        incoming,
        profile,
        station_access_seconds=120,
        station_exit_seconds=120,
        bus_transfer_seconds=60,
        bus_uncertainty_seconds=120
    ):

        deadlines = {}

        def add_transfer(
            source,
            target,
            ready,
            path,
            duration,
            walk_seconds=0,
            station_seconds=0,
            uncertainty_seconds=0
        ):

            transfer = {
                "type": "change",
                "from": source,
                "to": target,
                "duration": duration,
                "walk_seconds": walk_seconds,
                "station_seconds": station_seconds,
                "uncertainty_seconds": uncertainty_seconds
            }

            self.update_label(
                deadlines,
                source,
                ready - duration,
                (transfer,) + path
            )

        # 다음 교통수단이 버스인 경우
        for station_id, (ready, path) in bus_labels.items():

            target = ("bus", station_id)

            # 버스 -> 버스
            add_transfer(
                source=target,
                target=target,
                ready=ready,
                path=path,
                duration=(
                    bus_transfer_seconds
                    + bus_uncertainty_seconds
                ),
                uncertainty_seconds=bus_uncertainty_seconds
            )

            # 지하철 -> 버스
            for source, walk in incoming.get(target, []):

                if source[0] != "subway":
                    continue

                add_transfer(
                    source=source,
                    target=target,
                    ready=ready,
                    path=path,
                    duration=(
                        station_exit_seconds
                        + walk
                        + bus_uncertainty_seconds
                    ),
                    walk_seconds=walk,
                    station_seconds=station_exit_seconds,
                    uncertainty_seconds=bus_uncertainty_seconds
                )

        # 다음 교통수단이 지하철인 경우
        for station, (ready, path) in train_labels.items():

            target = ("subway", station)

            # 동일 호선 재탑승
            # 방향 변경 등을 고려한 임시 환승시간
            add_transfer(
                source=target,
                target=target,
                ready=ready,
                path=path,
                duration=profile.transfer_time
            )

            # 지하철 -> 지하철 (호선 간 환승)
            for previous, edge in (
                self.train_router.reverse_transfers[station]
            ):

                duration = calculate_edge_time(
                    edge,
                    profile
                )

                add_transfer(
                    source=("subway", previous),
                    target=target,
                    ready=ready,
                    path=path,
                    duration=duration
                )

            # 버스 -> 지하철
            for source, walk in incoming.get(target, []):

                if source[0] != "bus":
                    continue

                add_transfer(
                    source=source,
                    target=target,
                    ready=ready,
                    path=path,
                    duration=(
                        walk
                        + station_access_seconds
                        + bus_uncertainty_seconds
                    ),
                    walk_seconds=walk,
                    station_seconds=station_access_seconds,
                    uncertainty_seconds=bus_uncertainty_seconds
                )

        return deadlines


    # ----------------------------------
    # 출발지 및 목적지 노드 확인
    # ----------------------------------

    def resolve_endpoint(self, mode, value):

        if mode == "bus":

            return {
                ("bus", str(value))
            }

        if mode == "subway":

            return {
                ("subway", station)
                for station in self.train_router.stations
                if station[1] == value
            }

        raise ValueError("지원하지 않는 교통수단")


    # ----------------------------------
    # 출발지에서 다른 교통수단으로
    # 직접 걸어가는 경우도 탐색
    # ----------------------------------

    def build_start_options(
        self,
        start_keys,
        outgoing,
        station_access_seconds=120,
        station_exit_seconds=120
    ):

        options = {}

        for key in start_keys:

            options[key] = (0, ())

            for target, walk in outgoing.get(key, []):

                station_time = (
                    station_access_seconds
                    if target[0] == "subway"
                    else station_exit_seconds
                )

                duration = walk + station_time

                leg = {
                    "type": "access_walk",
                    "from": key,
                    "to": target,
                    "duration": duration,
                    "walk_seconds": walk,
                    "station_seconds": station_time
                }

                previous = options.get(target)

                if (
                    previous is None
                    or duration < previous[0]
                ):

                    options[target] = (
                        duration,
                        (leg,)
                    )

        return options


    def build_forward_reachable(
        self,
        start_options,
        outgoing,
        day_type=1,
        max_boardings=3
    ):

        started = time.perf_counter()

        # 탑승 횟수별 접근 가능한 정류장
        reachable = [
            set(start_options.keys())
        ]

        trips = self.train_router.load_trips(
            day_type
        )

        # 지하철 환승 방향 변환
        train_transfers = defaultdict(set)

        for target, sources in (
            self.train_router.reverse_transfers.items()
        ):

            for source, edge in sources:

                train_transfers[source].add(target)

        for round_no in range(
            1, max_boardings
        ):

            previous = reachable[-1]

            arrived = set()

            # --------------------------
            # 1. 버스 탑승 가능 범위
            # --------------------------

            route_starts = {}

            for mode, station in previous:

                if mode != "bus":
                    continue

                for route_id, order in (
                    self.bus_index.by_stop.get(
                        station, []
                    )
                ):

                    old_order = route_starts.get(
                        route_id
                    )

                    if (
                        old_order is None
                        or order < old_order
                    ):

                        route_starts[route_id] = order

            # 시간표와 운행시간은 계산하지 않고
            # 노선의 연결 가능성만 확인
            for route_id, start_order in (
                route_starts.items()
            ):

                for order, station_id in (
                    self.bus_index.by_route[route_id]
                ):

                    if order > start_order:

                        arrived.add(
                            ("bus", station_id)
                        )

            # --------------------------
            # 2. 지하철 탑승 가능 범위
            # --------------------------

            train_starts = {
                station
                for mode, station in previous
                if mode == "subway"
            }

            if train_starts:

                for trip in trips:

                    boarded = False

                    for event in trip["events"]:

                        station = event["station"]

                        if boarded:

                            arrived.add(
                                ("subway", station)
                            )

                        if station in train_starts:

                            boarded = True

            # --------------------------
            # 3. 환승 가능 범위 확장
            # --------------------------

            current = previous | arrived

            for key in arrived:

                mode, station = key

                # 버스 <-> 지하철
                for target, duration in (
                    outgoing.get(key, [])
                ):

                    current.add(target)

                # 지하철 호선 간 환승
                if mode == "subway":

                    for target in (
                        train_transfers.get(
                            station, set()
                        )
                    ):

                        current.add(
                            ("subway", target)
                        )

            reachable.append(current)

        print("\n===== 출발지 기준 도달 범위 =====")

        for i, stations in enumerate(reachable):

            bus_count = sum(
                key[0] == "bus"
                for key in stations
            )

            train_count = sum(
                key[0] == "subway"
                for key in stations
            )

            print(
                f"최대 {i}회 탑승",
                "| 버스:", bus_count,
                "| 지하철:", train_count
            )

        print(
            "도달 범위 구성시간:",
            round(
                time.perf_counter() - started,
                3
            ),
            "초"
        )

        return reachable


    # ----------------------------------
    # 통합 역방향 탐색
    # ----------------------------------

    def search_unified(
        self,
        start_mode,
        start,
        end_mode,
        end,
        profile,
        day_type=1,
        max_boardings=4,
        arrival_deadline=None,
        max_walk_seconds=600,
        bus_uncertainty_seconds=120,
        start_options=None,
        initial_deadlines=None
    ):

        if max_boardings < 1:
            raise ValueError("탑승 횟수는 1 이상이어야 합니다.")

        if arrival_deadline is None:

            arrival_deadline = 36 * 3600

        incoming, outgoing = self.build_cross_index(
            profile,
            max_walk_seconds
        )

        # 기존 정류장 및 역사 기반 출발지
        if start_options is None:

            start_keys = self.resolve_endpoint(
                start_mode, start
            )

            start_options = self.build_start_options(
                start_keys,
                outgoing
            )

        # 기존 정류장 및 역사 기반 목적지
        if initial_deadlines is None:

            end_keys = self.resolve_endpoint(
                end_mode, end
            )

            initial_deadlines = {
                key: (arrival_deadline, ())
                for key in end_keys
            }

        if not start_options or not initial_deadlines:
            return None

        reachable = self.build_forward_reachable(
            start_options=start_options,
            outgoing=outgoing,
            day_type=day_type,
            max_boardings=max_boardings
        )

        deadlines = initial_deadlines.copy()

        best = None

        for round_no in range(
            1, max_boardings + 1
        ):

            print(f"\n===== 통합 라운드 {round_no} =====")

            started = time.perf_counter()

            # 공통 시간 제약을 교통수단별로 분리
            bus_deadlines = {
                key[1]: label
                for key, label in deadlines.items()
                if key[0] == "bus"
            }

            train_deadlines = {
                key[1]: label
                for key, label in deadlines.items()
                if key[0] == "subway"
            }

            # 마지막 라운드는 출발 가능한 노드만 탐색
            remaining = max_boardings - round_no

            allowed_sources = reachable[remaining]

            bus_sources = {
                key[1]
                for key in allowed_sources
                if key[0] == "bus"
            }

            train_sources = {
                key[1]
                for key in allowed_sources
                if key[0] == "subway"
            }

            print(
                "허용 버스 출발 후보:",
                len(bus_sources)
            )

            print(
                "허용 지하철 출발 후보:",
                len(train_sources)
            )

            # 버스 탑승 1회
            bus_labels = {}

            if bus_deadlines:

                bus_labels = self.reverse_bus.scan_round(
                    previous_labels=bus_deadlines,
                    profile=profile,
                    source_ids=bus_sources,
                    carry_labels=False
                )

            # 지하철 탑승 1회
            train_labels = {}

            if train_deadlines:

                train_labels = self.scan_train_round(
                    previous_labels=train_deadlines,
                    profile=profile,
                    day_type=day_type,
                    source_ids=train_sources
                )

            print("버스 라벨:", len(bus_labels))
            print("지하철 라벨:", len(train_labels))

            combined = {
                ("bus", key): value
                for key, value in bus_labels.items()
            }

            combined.update({
                ("subway", key): value
                for key, value in train_labels.items()
            })

            # 이번 라운드에서 출발 가능한 경로 확인
            for key, (access_time, access_path) in (
                start_options.items()
            ):

                if key not in combined:
                    continue

                ready, path = combined[key]

                latest_ready = ready - access_time

                if latest_ready < 0:
                    continue

                full_path = access_path + path

                rides = [
                    leg
                    for leg in full_path
                    if leg["type"] in (
                        "ride",
                        "bus_ride"
                    )
                ]

                if not rides:
                    continue

                candidate = {
                    "start": start,
                    "end": end,

                    "latest_ready": latest_ready,

                    "departure":
                        rides[0]["departure"],

                    "arrival": path_arrival(full_path),

                    "boardings": len(rides),

                    "path": full_path
                }

                score = (
                    candidate["latest_ready"],
                    -candidate["arrival"],
                    -candidate["boardings"]
                )

                if best is None or score > (
                    best["latest_ready"],
                    -best["arrival"],
                    -best["boardings"]
                ):

                    best = candidate

            # 다음 라운드의 환승 가능 시간 제약 생성
            if round_no < max_boardings:

                deadlines = self.build_transfer_deadlines(
                    bus_labels=bus_labels,
                    train_labels=train_labels,
                    incoming=incoming,
                    profile=profile,
                    bus_uncertainty_seconds=bus_uncertainty_seconds
                )

                print(
                    "다음 라운드 환승 라벨:",
                    len(deadlines)
                )

            print(
                "라운드 소요시간:",
                round(
                    time.perf_counter() - started,
                    3
                ),
                "초"
            )

            if not combined:
                break

        return best


def print_result(result):

    if result is None:
        print("현재 모델에서 경로 없음")
        return

    print("\n===== 통합 역방향 막차 탐색 결과 =====")

    print(result["start"], "->", result["end"])

    print(
        "최초 출발 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print(
        "최종 도착시각:",
        seconds_to_time(result["arrival"])
    )

    print("전체 탑승 횟수:", result["boardings"])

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

        elif leg["type"] in ("change", "access_walk","egress_walk"):

            print("\n[이동 및 환승]")

            print(leg["from"], "->", leg["to"])

            print(
                "전체 반영시간:",
                round(leg["duration"], 1),
                "초"
            )

            print(
                "도보 이동시간:",
                round(leg.get("walk_seconds", 0), 1),
                "초"
            )

            print(
                "역 내부 이동시간:",
                leg.get("station_seconds", 0),
                "초"
            )

            print(
                "추가 여유시간:",
                leg.get("uncertainty_seconds", 0),
                "초"
            )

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

    started = time.perf_counter()

    G = build_walk_graph()

    add_bus_graph(G)
    add_subway_graph(G)

    tree, walk_nodes = build_walk_tree(G)

    connect_transport_nodes(
        G,
        tree,
        walk_nodes
    )

    router = UnifiedLastRouter(G)

    profile = MobilityProfile()

    print(
        "\n초기 그래프 구성시간:",
        round(time.perf_counter() - started, 2),
        "초"
    )

    tests = [
        (
            "bus", "113000135",
            "subway", "하남시청",
            "23:30:40", "24:45:30", 3
        ),
        (
            "bus", "119000073",
            "subway", "하남검단산",
            "23:38:27", "24:48:30", 2
        ),
        (
            "subway", "하남시청",
            "bus", "113000135",
            "23:25:40", "26:16:56", 3
        ),
        (
            "bus", "113000135",
            "bus", "119000071",
            "24:47:40", "26:18:13", 3
        ),
        (
            "subway", "신림",
            "subway", "하남시청",
            "23:25:10", "24:45:30", 3
        )
    ]

    passed = 0
    total_time = 0

    for sm, start, em, end, exp_ready, exp_arrival, exp_boardings in tests:

        print("\n====================================")
        print("출발:", sm, start)
        print("목적지:", em, end)

        started = time.perf_counter()

        result = router.search_unified(
            start_mode=sm,
            start=start,
            end_mode=em,
            end=end,
            profile=profile,
            day_type=1,
            max_boardings=3,
            bus_uncertainty_seconds=120
        )

        elapsed = time.perf_counter() - started
        total_time += elapsed

        print_result(result)

        if result is None:
            success = False

        else:
            actual_ready = seconds_to_time(
                result["latest_ready"]
            )

            actual_arrival = seconds_to_time(
                result["arrival"]
            )

            success = (
                actual_ready == exp_ready
                and actual_arrival == exp_arrival
                and result["boardings"] == exp_boardings
            )

        if success:
            passed += 1

        print("\n검증 결과:", "PASS" if success else "FAIL")
        print("탐색시간:", round(elapsed, 3), "초")
        print(
            "캐시 크기:",
            len(router.bus_router.duration_cache)
        )

    print("\n===== 전체 회귀 테스트 결과 =====")

    print("성공:", passed, "/", len(tests))
    print("전체 탐색시간:", round(total_time, 3), "초")
    print(
        "평균 탐색시간:",
        round(total_time / len(tests), 3),
        "초"
    )