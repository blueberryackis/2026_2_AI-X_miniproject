
from pathlib import Path

import math
import networkx as nx


DATA_DIR = Path(__file__).resolve().parent / "data"

OSM_FILE = DATA_DIR / "hanam_walk.graphml"

# 서쪽 경도, 남쪽 위도, 동쪽 경도, 북쪽 위도
# 서울 강동구 일부와 하남 지역을 포함하는 테스트 범위
HANAM_BBOX = (
    127.150,
    37.515,
    127.245,
    37.585
)


# ========================================
# 1. OSM 도보 네트워크 수집
# ========================================

def collect_osm_walk():

    import osmnx as ox

    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    if OSM_FILE.exists():

        print("이미 수집된 파일:", OSM_FILE)
        return

    ox.settings.use_cache = True
    ox.settings.log_console = True

    ox.settings.useful_tags_way = list(
        dict.fromkeys(
            ox.settings.useful_tags_way
            + ["bridge", "tunnel", "layer"]
        )
    )

    print("\n===== 하남 도보 데이터 수집 =====")

    G = ox.graph.graph_from_bbox(
        bbox=HANAM_BBOX,
        network_type="walk",
        simplify=False,
        retain_all=True
    )

    print("OSM 도보 노드:", G.number_of_nodes())
    print("OSM 도보 간선:", G.number_of_edges())

    ox.io.save_graphml(
        G,
        filepath=OSM_FILE
    )

    print("저장 완료:", OSM_FILE)


# ========================================
# 2. 입체 교차로 연결 방지용 검사
# ========================================

def is_ground_level(data):

    for key in ("bridge", "tunnel"):

        value = str(
            data.get(key, "no")
        ).lower()

        if value not in ("no", "", "false", "0", "none"):
            return False

    layer = str(
        data.get("layer", "0")
    )

    return layer in ("0", "", "0.0")


# ========================================
# 3. 기존 도보 그래프 확장
# ========================================

def extend_walk_graph(
    G,
    max_connect_distance=10
):

    from connect_graph import (
        build_walk_tree,
        find_nearest_walk_node
    )

    if not OSM_FILE.exists():

        raise FileNotFoundError(
            f"OSM 데이터 없음: {OSM_FILE}"
        )

    print("\n===== 기존 도보 그래프 확장 =====")

    original_nodes = G.number_of_nodes()
    original_edges = G.number_of_edges()

    # 기존 서울시 도보 노드만 대상으로 KDTree 구성
    old_tree, old_walk_nodes = build_walk_tree(G)

    # OSMnx 없이 NetworkX만으로 파일 읽기
    osm_graph = nx.read_graphml(
        OSM_FILE,
        force_multigraph=True
    )

    # ------------------------------------
    # OSM 노드 추가
    # ------------------------------------

    for node, data in osm_graph.nodes(data=True):

        node_id = f"walk_osm_{node}"

        G.add_node(
            node_id,

            x=float(data["x"]),
            y=float(data["y"]),

            mode="walk",
            node_type="walk",

            district="OSM 하남권",
            source="osm",

            geometry=None
        )

    # ------------------------------------
    # OSM 도보 간선 추가
    # ------------------------------------

    added_edges = 0

    for u, v, key, data in osm_graph.edges(
        keys=True,
        data=True
    ):

        length = float(
            data.get("length", 0)
        )

        if not math.isfinite(length):
            continue

        if length <= 0:
            continue

        G.add_edge(
            f"walk_osm_{u}",
            f"walk_osm_{v}",

            key=f"osm_{key}",

            mode="walk",
            edge_type="walk",

            length=length,
            travel_time=length / 1.3,

            source="osm",

            geometry=None
        )

        added_edges += 1

    # ------------------------------------
    # 서울시 그래프와 OSM 그래프 연결
    # ------------------------------------

    bridge_candidates = {}

    for node, data in osm_graph.nodes(data=True):

        # 교량, 터널, 입체교차 간선 주변은
        # 자동 연결 대상에서 제외
        incident_edges = list(
            osm_graph.out_edges(
                node,
                data=True
            )
        ) + list(
            osm_graph.in_edges(
                node,
                data=True
            )
        )

        if not incident_edges:
            continue

        if not all(
            is_ground_level(edge_data)
            for _, _, edge_data in incident_edges
        ):
            continue

        x = float(data["x"])
        y = float(data["y"])

        old_node, distance = (
            find_nearest_walk_node(
                old_tree,
                old_walk_nodes,
                x,
                y
            )
        )

        if old_node is None:
            continue

        if distance > max_connect_distance:
            continue

        # 기존 노드마다 가장 가까운 OSM 노드 하나만 연결
        previous = bridge_candidates.get(old_node)

        if previous is None or distance < previous[1]:

            bridge_candidates[old_node] = (
                f"walk_osm_{node}",
                distance
            )

    bridge_count = 0

    for old_node, (osm_node, distance) in (
        bridge_candidates.items()
    ):

        if G.degree(osm_node) == 0:
            continue

        length = max(float(distance), 0.1)

        attributes = {
            "mode": "walk",
            "edge_type": "walk",
            "length": length,
            "travel_time": length / 1.3,
            "source": "osm_bridge_estimate",
            "geometry": None
        }

        G.add_edge(
            old_node,
            osm_node,
            key="osm_bridge",
            **attributes
        )

        G.add_edge(
            osm_node,
            old_node,
            key="osm_bridge",
            **attributes
        )

        bridge_count += 1

    print("\n===== 도보 그래프 확장 결과 =====")

    print("기존 노드:", original_nodes)
    print("기존 간선:", original_edges)

    print("추가 OSM 노드:", osm_graph.number_of_nodes())
    print("추가 OSM 간선:", added_edges)

    print("서울-OSM 연결 지점:", bridge_count)

    print("최종 노드:", G.number_of_nodes())
    print("최종 간선:", G.number_of_edges())

    if bridge_count == 0:

        print(
            "경고: 기존 도보 그래프와 "
            "OSM 그래프가 연결되지 않았습니다."
        )

    return G


# ========================================
# 직접 실행 시 데이터만 수집
# ========================================

if __name__ == "__main__":

    collect_osm_walk()
