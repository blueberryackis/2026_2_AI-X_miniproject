import networkx as nx
import random


# 테스트용 랜덤 노드 선택
def get_random_nodes(G):
    largest_component = max(
        nx.weakly_connected_components(G),
        key=len
    )

    start, end = random.sample(list(largest_component), 2)

    return start, end


# 최단 경로 탐색
def find_shortest_path(G, start, end, weight="length"):
    distance, path = nx.single_source_dijkstra(
        G,
        source=start,
        target=end,
        weight=weight
    )

    return path, distance


# 경로에 포함된 간선 추출
def get_path_edges(G, path, weight="length"):
    path_edges = []

    for u, v in zip(path[:-1], path[1:]):
        edges = G[u][v]

        key = min(edges, key=lambda k: edges[k][weight])

        path_edges.append((u, v, key))

    return path_edges



from mobility_profile import (
    calculate_edge_time,
    make_weight_function
)


def find_profile_route(G, start, end, profile):

    weight = make_weight_function(profile)

    total_time, path = nx.single_source_dijkstra(
        G,
        start,
        end,
        weight=weight
    )

    path_edges = []

    for u, v in zip(path, path[1:]):

        # 사용자별 가중치를 기준으로 간선 선택
        key = min(
            G[u][v],
            key=lambda k: calculate_edge_time(
                G[u][v][k],
                profile
            )
        )

        path_edges.append((u, v, key))

    return path, total_time, path_edges
