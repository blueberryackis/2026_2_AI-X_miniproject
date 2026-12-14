
import time

from mobility_profile import calculate_edge_time

from realtime_matching import (
    get_board_candidates,
    get_next_stop,
    normalize_api_name
)

from bus_time import calculate_bus_time

# 그래프 외부 종착역과 해당 방향의 그래프 끝 역
EXTERNAL_DESTINATIONS = {
    (4, "오이도"): "남태령",
    (7, "석남"): "온수"
}


def verify_subway_destination(
    G,
    board_node,
    exit_node,
    arrival
):

    if exit_node is None:
        return False

    line = int(G.nodes[board_node]["line"])

    destination = normalize_api_name(
        line,
        arrival.get("destination")
    )

    train_type = str(
        arrival.get("train_type", "")
    )

    # 급행 및 특급은 정차역 검증 전까지 제외
    if "급행" in train_type or "특급" in train_type:
        return False

    if not destination:
        return False

    external_boundary = EXTERNAL_DESTINATIONS.get(
        (line, destination)
    )

    current = board_node
    visited = set()
    exit_reached = False

    while current is not None:

        if current in visited:
            break

        visited.add(current)

        if current == exit_node:
            exit_reached = True

        station_name = normalize_api_name(
            line,
            G.nodes[current]["name"]
        )

        # 일반적인 종착역 검증
        if station_name == destination:
            return exit_reached

        next_node = get_next_stop(G, current)

        # 확인된 외부 종착역 검증
        if next_node is None:

            if (
                external_boundary is not None
                and station_name == external_boundary
                and exit_reached
            ):
                return True

            return False

        current = next_node

    return False



# 승차 이후 실제 하차할 탑승 노드 확인
def find_exit_node(G, path_edges, index):

    for u, v, key in path_edges[index + 1:]:

        data = G[u][v][key]

        if data.get("edge_type") == "alight":
            return u

    return None


# 기존 경로의 실시간 소요시간 재계산
def evaluate_realtime_route(
    G,
    path_edges,
    profile,
    manager,
    start_distance=0,
    end_distance=0,
    departure_at=None,
    force=False
):

    if departure_at is None:
        departure_at = time.time()

    elapsed = start_distance / profile.walk_speed

    details = []

    for index, (u, v, key) in enumerate(path_edges):

        data = G[u][v][key]

        mode = data.get("mode", "walk")
        edge_type = data.get("edge_type", "walk")

        # 기존 사용자별 가중치
        static_duration = calculate_edge_time(
            data,
            profile
        )

        duration = static_duration

        source = data.get(
            "time_source",
            "static"
        )

        message = None
        ready_at = departure_at + elapsed

        # 버스 이동 간선의 시간대별 가중치 적용
        if mode == "bus" and edge_type == "ride":

            duration, source = calculate_bus_time(
                data,
                ready_at
            )

        # 승차 간선에 실시간 가중치 적용
        if edge_type == "board":

            result = get_board_candidates(
                G,
                u,
                v,
                manager,
                force=force
            )

            arrivals = result["arrivals"]
            print("방향 매칭 차량 수:", len(arrivals))

            for arrival in arrivals:

                arrival_at = arrival.get("arrival_at")

                print(
                    "종착역:", arrival.get("destination"),
                    "| 도착정보:", arrival.get("message"),
                    "| 사용자 도착 대비:",
                    round(arrival_at - ready_at, 1)
                    if arrival_at is not None
                    else "미확정"
                )

            # 지하철은 종착역까지 검증
            if mode == "subway":

                exit_node = find_exit_node(
                    G,
                    path_edges,
                    index
                )

                arrivals = [
                    arrival
                    for arrival in arrivals
                    if verify_subway_destination(
                        G,
                        v,
                        exit_node,
                        arrival
                    )
                ]

            print("최종 검증 통과 차량 수:", len(arrivals))

            vehicle = manager.find_next_vehicle(
                arrivals,
                ready_at=ready_at,
                buffer_time=profile.boarding_buffer
            )

            if vehicle is not None:

                wait_time = (
                    vehicle["arrival_at"] - ready_at
                )

                duration = (
                    wait_time
                    + profile.boarding_time
                )

                source = "realtime"

                message = vehicle.get("message")

            else:

                # 확인 가능한 차량이 없으면
                # 기존 기본 가중치 사용
                source = "fallback"

            print(
                "\n탑승 위치:",
                G.nodes[u].get("name", u)
            )

            print("교통수단:", mode)

            print(
                "사용자 도착 예정:",
                round(elapsed / 60, 2),
                "분 후"
            )

            print(
                "기존 가중치:",
                round(static_duration, 1),
                "초"
            )

            print(
                "적용 가중치:",
                round(duration, 1),
                "초"
            )

            print("가중치 출처:", source)

            if message:
                print("도착정보:", message)

        details.append({
            "u": u,
            "v": v,
            "key": key,
            "mode": mode,
            "edge_type": edge_type,
            "static_duration": static_duration,
            "duration": duration,
            "time_source": source,
            "enter_at": ready_at,
            "exit_at": ready_at + duration,
            "message": message
        })

        # 변경된 가중치를 누적시간에 반영
        elapsed += duration

    elapsed += end_distance / profile.walk_speed

    return elapsed, details
