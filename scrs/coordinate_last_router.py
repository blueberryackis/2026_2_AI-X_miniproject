
import math
import time
import networkx as nx
from extend_walk_graph import extend_walk_graph
from unified_last_router import (
    UnifiedLastRouter,
    print_result
)

from build_graph import build_walk_graph
from build_bus_graph import add_bus_graph
from build_subway_graph import add_subway_graph

from connect_graph import (
    build_walk_tree,
    find_nearest_walk_node,
    connect_transport_nodes
)

from mobility_profile import (
    MobilityProfile,
    make_weight_function
)


class CoordinateLastRouter(UnifiedLastRouter):

    def __init__(self, G, tree, walk_nodes):

        super().__init__(G)

        self.tree = tree
        self.walk_nodes = walk_nodes


    # ========================================
    # 좌표 주변 대중교통 노드 탐색
    # ========================================

    def find_nearby_transport(
        self,
        coord,
        profile,
        max_walk_seconds=600,
        max_snap_distance=200,
        reverse=False
    ):

        x, y = coord

        # 가장 가까운 도보 노드 찾기
        walk_node, snap_distance = (
            find_nearest_walk_node(
                self.tree,
                self.walk_nodes,
                x,
                y
            )
        )

        # 도보 연결 상태 디버깅
        print("입력 좌표:", coord)
        print("가장 가까운 도보 노드:", walk_node)
        print("가장 가까운 도보 노드 거리:", snap_distance, "m")

        if walk_node is not None:

            print(
                "도보 노드 좌표:",
                self.G.nodes[walk_node]["x"],
                self.G.nodes[walk_node]["y"]
            )

        if walk_node is None:

            print("도보 노드 연결 실패: 노드 없음")
            return {}

        if snap_distance > max_snap_distance:

            print(
                "도보 노드 연결 실패: 최대 연결거리 초과",
                f"({max_snap_distance}m)"
            )

            return {}

        # 실제 좌표에서 도보 노드까지 이동시간
        snap_time = (
            snap_distance / profile.walk_speed
        )

        remaining = max_walk_seconds - snap_time

        if remaining < 0:

            print("도보 탐색 실패: 최대 도보시간 초과")
            return {}

        # 목적지 탐색은 역방향 그래프 사용
        graph = (
            self.walk_graph.reverse(copy=False)
            if reverse
            else self.walk_graph
        )

        distances = (
            nx.single_source_dijkstra_path_length(
                graph,
                source=walk_node,
                cutoff=remaining,
                weight=make_weight_function(profile)
            )
        )

        candidates = {}

        for node, duration in distances.items():

            # 지하철역
            if node in self.subway_nodes:

                key = (
                    "subway",
                    self.subway_nodes[node]
                )

            # 버스 정류장
            elif node.startswith("bus_stop_"):

                station_id = node.removeprefix(
                    "bus_stop_"
                )

                if station_id not in self.bus_index.by_stop:
                    continue

                key = ("bus", station_id)

            else:
                continue

            total_walk = snap_time + duration

            previous = candidates.get(key)

            if (
                previous is None
                or total_walk < previous
            ):

                candidates[key] = total_walk

        print(
            "도보 노드 연결거리:",
            round(snap_distance, 2),
            "m"
        )

        print("도달 가능 그래프 노드:", len(distances))

        return candidates


    # ========================================
    # 출발지 접근 경로 생성
    # ========================================

    def build_coordinate_start_options(
        self,
        coord,
        candidates,
        station_access_seconds=120
    ):

        options = {}

        for key, walk in candidates.items():

            station_time = (
                station_access_seconds
                if key[0] == "subway"
                else 0
            )

            duration = math.ceil(
                walk + station_time
            )

            leg = {
                "type": "access_walk",
                "from": coord,
                "to": key,
                "duration": duration,
                "walk_seconds": walk,
                "station_seconds": station_time
            }

            options[key] = (
                duration,
                (leg,)
            )

        return options


    # ========================================
    # 목적지 초기 시간 제약 생성
    # ========================================

    def build_coordinate_end_labels(
        self,
        coord,
        candidates,
        profile,
        arrival_deadline,
        station_exit_seconds=120
    ):

        labels = {}

        for key, walk in candidates.items():

            station_time = (
                station_exit_seconds
                if key[0] == "subway"
                else 0
            )

            duration = math.ceil(
                walk + station_time
            )

            # 하차 완료 한계시각
            ready = arrival_deadline - duration

            if ready < 0:
                continue

            leg = {
                "type": "egress_walk",
                "from": key,
                "to": coord,
                "duration": duration,
                "walk_seconds": walk,
                "station_seconds": station_time,
                "alighting_seconds":
                    profile.alighting_time
            }

            labels[key] = (
                ready,
                (leg,)
            )

        return labels


    # ========================================
    # 도보 연결 실패 지하철역 확인
    # ========================================

    def check_disconnected_subways(self):

        print("\n===== 도보 연결 실패 지하철역 =====")

        failed_count = 0

        for node, station in self.subway_nodes.items():

            connected = any(
                data.get("edge_type") == "access"
                for _, _, data in self.G.out_edges(
                    node,
                    data=True
                )
            )

            if connected:
                continue

            failed_count += 1

            x = float(self.G.nodes[node]["x"])
            y = float(self.G.nodes[node]["y"])

            walk_node, distance = (
                find_nearest_walk_node(
                    self.tree,
                    self.walk_nodes,
                    x,
                    y
                )
            )

            print(
                station,
                "| 좌표:", (x, y),
                "| 가장 가까운 도보 노드:", walk_node,
                "| 거리:", round(distance, 2)
                if distance is not None else None,
                "m"
            )

        print("\n전체 연결 실패 역사:", failed_count)


    # ========================================
    # 좌표 기반 통합 막차 탐색
    # ========================================

    def search_coordinates(
        self,
        start_coord,
        end_coord,
        profile,
        day_type=1,
        max_boardings=3,
        arrival_deadline=None,
        max_walk_seconds=600,
        bus_uncertainty_seconds=120
    ):

        if profile.walk_speed <= 0:
            raise ValueError("보행속도는 양수여야 합니다.")

        if arrival_deadline is None:

            arrival_deadline = 36 * 3600

        # ------------------------------------
        # 출발지 주변 교통수단
        # ------------------------------------

        print("\n===== 출발지 주변 교통수단 =====")

        start_candidates = (
            self.find_nearby_transport(
                coord=start_coord,
                profile=profile,
                max_walk_seconds=max_walk_seconds,
                reverse=False
            )
        )

        print(
            "버스 정류장:",
            sum(
                key[0] == "bus"
                for key in start_candidates
            )
        )

        print(
            "지하철역:",
            sum(
                key[0] == "subway"
                for key in start_candidates
            )
        )

        # ------------------------------------
        # 목적지 주변 교통수단
        # ------------------------------------

        print("\n===== 목적지 주변 교통수단 =====")

        end_candidates = (
            self.find_nearby_transport(
                coord=end_coord,
                profile=profile,
                max_walk_seconds=max_walk_seconds,
                reverse=True
            )
        )

        print(
            "버스 정류장:",
            sum(
                key[0] == "bus"
                for key in end_candidates
            )
        )

        print(
            "지하철역:",
            sum(
                key[0] == "subway"
                for key in end_candidates
            )
        )

        if not start_candidates:

            print("출발지 주변 교통수단 없음")
            return None

        if not end_candidates:

            print("목적지 주변 교통수단 없음")
            return None

        # ------------------------------------
        # 출발지 접근시간 계산
        # ------------------------------------

        start_options = (
            self.build_coordinate_start_options(
                coord=start_coord,
                candidates=start_candidates
            )
        )

        # ------------------------------------
        # 목적지 초기 라벨 생성
        # ------------------------------------

        initial_deadlines = (
            self.build_coordinate_end_labels(
                coord=end_coord,
                candidates=end_candidates,
                profile=profile,
                arrival_deadline=arrival_deadline
            )
        )

        # ------------------------------------
        # 기존 통합 탐색 알고리즘 사용
        # ------------------------------------

        result = self.search_unified(
            start_mode="coordinate",
            start=start_coord,

            end_mode="coordinate",
            end=end_coord,

            profile=profile,
            day_type=day_type,

            max_boardings=max_boardings,

            arrival_deadline=arrival_deadline,

            max_walk_seconds=max_walk_seconds,

            bus_uncertainty_seconds=
                bus_uncertainty_seconds,

            start_options=start_options,

            initial_deadlines=initial_deadlines
        )

        return result


# ============================================
# 실행 및 테스트
# ============================================

if __name__ == "__main__":

    started = time.perf_counter()

    # 전체 그래프 구축
    G = build_walk_graph()

    add_bus_graph(G)
    add_subway_graph(G)
    extend_walk_graph(G)
    tree, walk_nodes = build_walk_tree(G)

    connect_transport_nodes(
        G,
        tree,
        walk_nodes
    )

    router = CoordinateLastRouter(
        G,
        tree,
        walk_nodes
    )

    profile = MobilityProfile()

    # 연결 실패 지하철역 확인
    router.check_disconnected_subways()

    # 초기 데이터 사전 로딩
    router.build_cross_index(profile)
    router.train_router.load_trips(1)

    print(
        "\n초기 구성시간:",
        round(time.perf_counter() - started, 2),
        "초"
    )


    # ========================================
    # 그래프 노드의 좌표 추출
    # ========================================

    def get_coord(node):

        return (
            float(G.nodes[node]["x"]),
            float(G.nodes[node]["y"])
        )


    def get_subway_coord(line, name):

        for node, station in (
            router.subway_nodes.items()
        ):

            if station == (line, name):

                return get_coord(node)

        raise ValueError(
            f"지하철역을 찾을 수 없습니다: {line}, {name}"
        )


    # 테스트 좌표
    yeonnam = get_coord(
        "bus_stop_113000135"
    )

    soongsil = get_coord(
        "bus_stop_119000073"
    )

    hanam = get_subway_coord(
        5, "하남시청"
    )

    hanam_terminal = get_subway_coord(
        5, "하남검단산"
    )

    sinlim = get_subway_coord(
        2, "신림"
    )

    gwanghwamun = get_subway_coord(
        5, "광화문"
    )

    cheonho = get_subway_coord(
        5, "천호"
    )


    # ========================================
    # 테스트 목록
    # ========================================

    tests = [

        # 서울 내부 좌표 테스트
        (
            "연남동", yeonnam,
            "광화문", gwanghwamun
        ),

        (
            "신림", sinlim,
            "천호", cheonho
        ),

        # 기존 하남 방향 테스트
        (
            "연남동", yeonnam,
            "하남시청", hanam
        ),

        (
            "숭실대입구", soongsil,
            "하남검단산", hanam_terminal
        ),

        (
            "하남시청", hanam,
            "연남동", yeonnam
        ),

        (
            "신림", sinlim,
            "하남시청", hanam
        )
    ]

    success_count = 0

    for start_name, start, end_name, end in tests:

        print("\n====================================")

        print("출발지:", start_name, start)
        print("목적지:", end_name, end)

        started = time.perf_counter()

        result = router.search_coordinates(
            start_coord=start,
            end_coord=end,
            profile=profile,
            day_type=1,
            max_boardings=3,
            max_walk_seconds=600
        )

        print_result(result)

        if result is not None:
            success_count += 1

        print(
            "\n탐색 소요시간:",
            round(
                time.perf_counter() - started,
                3
            ),
            "초"
        )

    print("\n===== 전체 좌표 탐색 테스트 =====")
    print("경로 생성 성공:", success_count, "/", len(tests))
