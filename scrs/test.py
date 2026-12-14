
import time
import networkx as nx

from collections import Counter, defaultdict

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
    calculate_edge_time
)

from routing import find_profile_route


# 1. 전체 그래프 생성
build_start = time.perf_counter()

G = build_walk_graph()

add_bus_graph(G)
add_subway_graph(G)

tree, walk_nodes = build_walk_tree(G)

connect_transport_nodes(
    G,
    tree,
    walk_nodes
)

print(
    "\n그래프 구성 시간:",
    round(time.perf_counter() - build_start, 2),
    "초"
)


# 2. 출발지 및 목적지 설정
# 좌표 순서: 경도, 위도

start_coord = (126.912234, 37.614271)
end_coord = (126.952800, 37.496923)

start, start_distance = find_nearest_walk_node(
    tree,
    walk_nodes,
    *start_coord
)

end, end_distance = find_nearest_walk_node(
    tree,
    walk_nodes,
    *end_coord
)

# 3. 사용자별 이동 특성 설정
profile = MobilityProfile(
    walk_speed=1.3,
    bus_wait_time=300,
    subway_wait_time=180,
    boarding_time=0,
    alighting_time=10,
    transfer_time=180
)


# 4. 통합 경로 탐색
search_start = time.perf_counter()

path, total_time, path_edges = find_profile_route(
    G,
    start,
    end,
    profile
)

search_time = time.perf_counter() - search_start


# 5. 이동수단별 경로 분석
mode_times = defaultdict(float)
mode_distances = defaultdict(float)

edge_counts = Counter()

calculated_time = 0




from realtime_manager import RealtimeManager
from realtime_matching import get_board_candidates

manager = RealtimeManager(cache_ttl=30)

departure_at = time.time()
elapsed_time = start_distance / profile.walk_speed

from realtime_manager import RealtimeManager
from realtime_weights import evaluate_realtime_route

manager = RealtimeManager(cache_ttl=30)

print("\n===== 실시간 경로 소요시간 계산 =====")

realtime_time, details = evaluate_realtime_route(
    G,
    path_edges,
    profile,
    manager,
    start_distance=start_distance,
    end_distance=end_distance
)

static_time = (
    total_time
    + (start_distance + end_distance)
    / profile.walk_speed
)

print("\n===== 최종 소요시간 비교 =====")

print(
    "정적 예상시간:",
    round(static_time / 60, 2),
    "분"
)

print(
    "실시간 보정 예상시간:",
    round(realtime_time / 60, 2),
    "분"
)

print(
    "시간 차이:",
    round((realtime_time - static_time) / 60, 2),
    "분"
)

print("\n승차 가중치 출처:")

print(Counter(
    detail["time_source"]
    for detail in details
    if detail["edge_type"] == "board"
))

print("\nAPI 사용 현황:")
print(manager.get_stats())

# 첫 번째 승차 간선의 위치
first_board = next(
    i
    for i, (u, v, key) in enumerate(path_edges)
    if G[u][v][key].get("edge_type") == "board"
)

# 첫 번째 하차 간선의 위치
first_alight = next(
    i
    for i in range(first_board + 1, len(path_edges))
    if G[path_edges[i][0]][path_edges[i][1]][path_edges[i][2]]
    .get("edge_type") == "alight"
)

# 첫 번째 지하철 탑승 구간만 추출
short_edges = path_edges[
    first_board:first_alight + 1
]

print("\n===== 역에서 바로 출발하는 테스트 =====")

short_time, short_details = evaluate_realtime_route(
    G,
    short_edges,
    profile,
    manager,
    force=True
)

print("총 소요시간:", round(short_time / 60, 2), "분")


from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

print("\n===== 버스 실시간 통합 테스트 =====")

route_id = "100100118"

start_order = 4
end_order = 10

# 노선별 탑승 노드
start_ride = f"bus_{route_id}_{start_order}"
end_ride = f"bus_{route_id}_{end_order}"

# 물리적 정류장 노드
bus_start = (
    "bus_stop_"
    + str(G.nodes[start_ride]["station_id"])
)

bus_end = (
    "bus_stop_"
    + str(G.nodes[end_ride]["station_id"])
)

print("출발 정류장:", G.nodes[bus_start]["name"])
print("도착 정류장:", G.nodes[bus_end]["name"])

# 753번 노선의 간선만 사용
bus_graph = nx.subgraph_view(
    G,
    filter_edge=lambda u, v, k: (
        G[u][v][k].get("route_id") == route_id
        and G[u][v][k].get("edge_type")
        in ["board", "ride", "alight"]
    )
)

# 기존 정적 경로 탐색
bus_path, bus_static_time, bus_edges = find_profile_route(
    bus_graph,
    bus_start,
    bus_end,
    profile
)

# 실시간 및 시간대별 가중치 적용
bus_realtime_time, bus_details = evaluate_realtime_route(
    G,
    bus_edges,
    profile,
    manager,
    force=True
)

print("\n===== 버스 구간별 가중치 비교 =====")

for detail in bus_details:

    u = detail["u"]
    v = detail["v"]

    enter_time = datetime.fromtimestamp(
        detail["enter_at"],
        tz=KST
    )

    print(
        G.nodes[u].get("name", u),
        "->",
        G.nodes[v].get("name", v),
        "| 유형:", detail["edge_type"],
        "| 진입시각:", enter_time.strftime("%H:%M:%S"),
        "| 기존:", round(detail["static_duration"], 1),
        "| 적용:", round(detail["duration"], 1),
        "| 출처:", detail["time_source"]
    )

print("\n===== 버스 최종 소요시간 =====")

print(
    "정적 예상시간:",
    round(bus_static_time / 60, 2),
    "분"
)

print(
    "동적 가중치 적용:",
    round(bus_realtime_time / 60, 2),
    "분"
)

print(
    "시간 차이:",
    round(
        (bus_realtime_time - bus_static_time) / 60,
        2
    ),
    "분"
)

print("\n가중치 출처:")

print(Counter(
    detail["time_source"]
    for detail in bus_details
))

print(
    "소요시간 검산:",
    abs(
        bus_realtime_time
        - sum(d["duration"] for d in bus_details)
    ) < 0.000001
)


from unittest.mock import patch

now = time.time()

fake_bus_result = {
    "status": "ok",
    "arrivals": [
        {
            "arrival_at": now + 120,
            "message": "2분 후 도착 (테스트)"
        },
        {
            "arrival_at": now + 420,
            "message": "7분 후 도착 (테스트)"
        }
    ]
}

print("\n===== 버스 실시간 가중치 검증 =====")

with patch.object(
    manager,
    "get_bus",
    return_value=fake_bus_result
):

    mock_bus_time, mock_bus_details = evaluate_realtime_route(
        G,
        bus_edges,
        profile,
        manager,
        departure_at=now
    )

board = mock_bus_details[0]

print("승차 가중치:", board["duration"])
print("가중치 출처:", board["time_source"])

print(
    "검증:",
    board["time_source"] == "realtime"
    and abs(
        board["duration"] - (120 + profile.boarding_time)
    ) < 0.001
)