
import numpy as np
import networkx as nx

from scipy.spatial import cKDTree
from collections import Counter, defaultdict
from shapely.geometry import LineString


EARTH_RADIUS = 6371000

# 초기 연결 조건
WALK_SPEED = 1.3
BUS_MAX_DISTANCE = 100
SUBWAY_MAX_DISTANCE = 200


# 경위도 좌표를 3차원 구면 좌표로 변환
def to_xyz(coords):

    coords = np.asarray(coords, dtype=float)

    lon = np.radians(coords[:, 0])
    lat = np.radians(coords[:, 1])

    return np.column_stack([
        np.cos(lat) * np.cos(lon),
        np.cos(lat) * np.sin(lon),
        np.sin(lat)
    ])


# 도보 노드 공간 검색 자료구조 생성
def build_walk_tree(G):

    walk_nodes = [
        node
        for node, data in G.nodes(data=True)
        if data.get("mode") == "walk"
    ]

    if not walk_nodes:
        raise ValueError("도보 노드가 없습니다.")

    # 가장 큰 도보 연결 요소만 사용
    walk_graph = G.subgraph(walk_nodes)

    largest = max(
        nx.weakly_connected_components(walk_graph),
        key=len
    )

    walk_nodes = sorted(largest)

    coords = np.array([
        [
            G.nodes[node]["x"],
            G.nodes[node]["y"]
        ]
        for node in walk_nodes
    ])

    tree = cKDTree(to_xyz(coords))

    print("KDTree 대상 도보 노드:", len(walk_nodes))

    return tree, walk_nodes


# 특정 좌표에서 가장 가까운 도보 노드 검색
def find_nearest_walk_node(
    tree,
    walk_nodes,
    x,
    y
):

    xyz = to_xyz([[x, y]])[0]

    chord, index = tree.query(xyz, k=1)

    # 구면 거리(m)로 변환
    distance = (
        2 * EARTH_RADIUS
        * np.arcsin(np.clip(chord / 2, 0, 1))
    )

    return walk_nodes[index], float(distance)


# 교통수단과 도보 네트워크 연결
def connect_transport_nodes(
    G,
    tree,
    walk_nodes,
    bus_max_distance=BUS_MAX_DISTANCE,
    subway_max_distance=SUBWAY_MAX_DISTANCE,
    walk_speed=WALK_SPEED
):

    if walk_speed <= 0:
        raise ValueError("보행속도는 양수여야 합니다.")

    transport_nodes = [
        (node, data)
        for node, data in G.nodes(data=True)
        if data.get("node_type") in [
            "bus_stop",
            "subway_stop"
        ]
    ]

    connected = Counter()
    disconnected = Counter()

    connection_distances = defaultdict(list)

    for node, data in transport_nodes:

        mode = data["mode"]

        x = data["x"]
        y = data["y"]

        max_distance = (
            bus_max_distance
            if mode == "bus"
            else subway_max_distance
        )

        # 가장 가까운 도보 노드 검색
        walk_node, distance = find_nearest_walk_node(
            tree,
            walk_nodes,
            x,
            y
        )

        # 너무 멀리 있는 정류장은 연결하지 않음
        if distance > max_distance:

            disconnected[mode] += 1
            continue

        walk_data = G.nodes[walk_node]

        attributes = {
            "mode": "walk",
            "edge_type": "access",
            "access_mode": mode,
            "length": distance,
            "travel_time": distance / walk_speed,
            "distance_source": "straight_line",
            "time_source": "walk_speed"
        }

        # 도보 -> 정류장
        G.add_edge(
            walk_node,
            node,
            key=f"access_to_{node}",
            geometry=LineString([
                (walk_data["x"], walk_data["y"]),
                (x, y)
            ]),
            **attributes
        )

        # 정류장 -> 도보
        G.add_edge(
            node,
            walk_node,
            key=f"access_from_{node}",
            geometry=LineString([
                (x, y),
                (walk_data["x"], walk_data["y"])
            ]),
            **attributes
        )

        connected[mode] += 1

        connection_distances[mode].append(distance)

    # 연결 결과 출력
    print("\n===== 교통수단 연결 완료 =====")

    for mode in ["bus", "subway"]:

        total = connected[mode] + disconnected[mode]

        print(f"\n[{mode}]")
        print("전체 대상:", total)
        print("연결 성공:", connected[mode])
        print("연결 실패:", disconnected[mode])

        if total:
            print(
                "연결률:",
                round(connected[mode] / total * 100, 2),
                "%"
            )

        distances = connection_distances[mode]

        if distances:

            print(
                "평균 연결거리:",
                round(float(np.mean(distances)), 2),
                "m"
            )

            print(
                "중앙 연결거리:",
                round(float(np.median(distances)), 2),
                "m"
            )

            print(
                "최대 연결거리:",
                round(max(distances), 2),
                "m"
            )

    print(
        "\n추가된 접근 간선:",
        sum(connected.values()) * 2
    )

    return G


# 단독 실행 테스트
if __name__ == "__main__":

    from build_graph import build_walk_graph
    from build_bus_graph import add_bus_graph
    from build_subway_graph import add_subway_graph

    print("도보 그래프 생성 중...")
    G = build_walk_graph()

    print("\n버스 그래프 생성 중...")
    add_bus_graph(G)

    print("\n지하철 그래프 생성 중...")
    add_subway_graph(G)

    print("\n===== 연결 전 그래프 =====")
    print("전체 노드:", G.number_of_nodes())
    print("전체 간선:", G.number_of_edges())

    print("\nKDTree 생성 중...")
    tree, walk_nodes = build_walk_tree(G)

    connect_transport_nodes(
        G,
        tree,
        walk_nodes
    )

    print("\n===== 최종 통합 그래프 =====")
    print("전체 노드:", G.number_of_nodes())
    print("전체 간선:", G.number_of_edges())

    print("\n간선 유형별 개수:")
    print(Counter(
        data.get("edge_type", "walk")
        for _, _, data in G.edges(data=True)
    ))

    components = list(
        nx.weakly_connected_components(G)
    )

    largest = max(components, key=len)

    print("\n독립 네트워크:", len(components))
    print("최대 네트워크:", len(largest))

    print(
        "최대 연결 비율:",
        len(largest) / G.number_of_nodes() * 100
    )
