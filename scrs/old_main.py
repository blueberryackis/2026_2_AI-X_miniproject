from build_graph import build_walk_graph
from routing import (
    get_random_nodes,
    find_shortest_path,
    get_path_edges
)
from visualize import draw_route_map


def main():

    # 그래프 생성
    G = build_walk_graph()

    # 출발지 및 목적지 선택
    start, end = get_random_nodes(G)

    # 최단 경로 탐색
    path, distance = find_shortest_path(G, start, end)

    # 경로에 포함된 간선 추출
    path_edges = get_path_edges(G, path)

    print("출발 노드:", start)
    print("도착 노드:", end)
    print("경로상 노드 개수:", len(path))
    print(f"총 이동 거리: {distance:.2f}m")

    # 지도 시각화
    draw_route_map(G, path, path_edges, distance)


if __name__ == "__main__":
    main()
