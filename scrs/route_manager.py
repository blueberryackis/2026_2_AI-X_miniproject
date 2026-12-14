
import time
import networkx as nx

from routing import find_profile_route

from connect_graph import find_nearest_walk_node

from realtime_weights import evaluate_realtime_route


class RouteManager:

    def __init__(
        self,
        G,
        tree,
        walk_nodes,
        realtime_manager
    ):

        self.G = G
        self.tree = tree
        self.walk_nodes = walk_nodes
        self.realtime_manager = realtime_manager


    # 후보 경로 생성
    def generate_candidates(
        self,
        start,
        end,
        profile
    ):

        options = {
            "도보": {"walk"},
            "버스": {"walk", "bus"},
            "지하철": {"walk", "subway"},
            "복합": {"walk", "bus", "subway"}
        }

        candidates = []
        seen = set()

        for name, allowed_modes in options.items():

            subgraph = nx.subgraph_view(
                self.G,
                filter_node=lambda n, modes=allowed_modes:
                    self.G.nodes[n].get("mode") in modes
            )

            try:

                path, duration, edges = find_profile_route(
                    subgraph,
                    start,
                    end,
                    profile
                )

            except nx.NetworkXNoPath:

                print(name, ": 경로 없음")
                continue

            # 동일한 경로는 중복 저장하지 않음
            signature = tuple(edges)

            if signature in seen:
                continue

            seen.add(signature)

            candidates.append({
                "name": name,
                "path": path,
                "path_edges": edges,
                "static_time": duration
            })

        return candidates


    # 실시간 소요시간 재계산
    def evaluate_candidates(
        self,
        candidates,
        profile,
        start_distance,
        end_distance,
        departure_at
    ):

        results = []

        for candidate in candidates:

            print(
                "\n===== 후보 경로 평가:",
                candidate["name"],
                "====="
            )

            duration, details = evaluate_realtime_route(
                self.G,
                candidate["path_edges"],
                profile,
                self.realtime_manager,
                start_distance=start_distance,
                end_distance=end_distance,
                departure_at=departure_at
            )

            static_time = (
                candidate["static_time"]
                + (start_distance + end_distance)
                / profile.walk_speed
            )

            modes = set()
            board_count = 0
            realtime_count = 0
            fallback_count = 0

            for detail in details:

                if detail["edge_type"] == "ride":
                    modes.add(detail["mode"])

                if detail["edge_type"] == "board":

                    board_count += 1

                    if detail["time_source"] == "realtime":
                        realtime_count += 1

                    elif detail["time_source"] == "fallback":
                        fallback_count += 1

            results.append({
                **candidate,
                "static_time": static_time,
                "estimated_time": duration,
                "details": details,
                "transport_modes": sorted(modes),
                "board_count": board_count,
                "transfer_count": max(0, board_count - 1),
                "realtime_count": realtime_count,
                "fallback_count": fallback_count
            })

        # 예상 소요시간 기준 정렬
        results.sort(
            key=lambda route: route["estimated_time"]
        )

        return results


    # 전체 경로 탐색
    def search(
        self,
        start_coord,
        end_coord,
        profile,
        refresh=False,
        max_snap_distance=200
    ):

        search_start = time.perf_counter()

        start, start_distance = find_nearest_walk_node(
            self.tree,
            self.walk_nodes,
            *start_coord
        )

        end, end_distance = find_nearest_walk_node(
            self.tree,
            self.walk_nodes,
            *end_coord
        )

        if max(start_distance, end_distance) > max_snap_distance:

            raise ValueError(
                "출발지 또는 목적지가 도보 네트워크에서 너무 멉니다."
            )

        # 정적 경로 후보 확보
        candidates = self.generate_candidates(
            start,
            end,
            profile
        )

        # 새로고침 요청 시 실시간 캐시 초기화
        if refresh:
            self.realtime_manager.clear_cache()

        # 모든 후보를 동일한 출발시각 기준으로 평가
        departure_at = time.time()

        routes = self.evaluate_candidates(
            candidates,
            profile,
            start_distance,
            end_distance,
            departure_at
        )

        return {
            "start": start,
            "end": end,
            "start_coord": start_coord,
            "end_coord": end_coord,
            "start_distance": start_distance,
            "end_distance": end_distance,
            "departure_at": departure_at,
            "routes": routes,
            "best_route": routes[0] if routes else None,
            "search_time": (
                time.perf_counter() - search_start
            )
        }
