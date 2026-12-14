
import pandas as pd
import networkx as nx
from shapely import wkt
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = BASE_DIR /"scrs"/ "data" / "walking_network.csv"


def build_walk_graph():
    # 1. 데이터 불러오기
    id_columns = [
        "NODE_ID",
        "LNKG_ID",
        "BGNG_LNKG_ID",
        "END_LNKG_ID"
    ]

    df = pd.read_csv(
        DATA_PATH,
        dtype={col: "string" for col in id_columns},
        low_memory=False
    )

    # ID 뒤에 붙은 불필요한 .0 제거
    for col in id_columns:
        df[col] = df[col].str.strip().str.replace(
            r"\.0+$", "", regex=True
        )

    # 2. 노드와 링크 분리
    nodes = df[df["NODE_TYPE"] == "NODE"].copy()
    links = df[df["NODE_TYPE"] == "LINK"].copy()

    # 3. 그래프 생성
    G = nx.MultiDiGraph()

    # 4. 노드 추가
    for row in nodes.itertuples(index=False):
        point = wkt.loads(row.NODE_WKT)

        node_id = f"walk_{row.NODE_ID}"

        G.add_node(
            node_id,
            x=point.x,
            y=point.y,
            mode="walk",
            node_type=row.NODE_TYPE_CD,
            district=row.SGG_NM,
            geometry=point
        )

    # 5. 링크 추가
    skipped = 0

    for row in links.itertuples(index=False):
        start = f"walk_{row.BGNG_LNKG_ID}"
        end = f"walk_{row.END_LNKG_ID}"

        # 시작 또는 종료 노드가 없으면 제외
        if start not in G or end not in G:
            skipped += 1
            continue

        line = wkt.loads(row.LNKG_WKT)

        attributes = {
            "link_id": row.LNKG_ID,
            "mode": "walk",
            "length": float(row.LNKG_LEN),
            "geometry": line,
            "link_type": row.LNKG_TYPE_CD,
            "elevated_road": row.EXPN_CAR_RD,
            "subway_network": row.SBWY_NTW,
            "bridge": row.BRG,
            "tunnel": row.TNL,
            "overpass": row.OVRP,
            "crosswalk": row.CRSWK,
            "park": row.PARK,
            "building": row.BLDG,
            "travel_time": float(row.LNKG_LEN) / 1.3,
            "edge_type": "walk",
        }

        # 간선 key 생성
        edge_key = f"walk_{row.LNKG_ID}"

        # 정방향 간선
        G.add_edge(
            start, end,
            key=edge_key,
            **attributes
        )

        # 역방향 간선
        if start != end:
            G.add_edge(
                end, start,
                key=edge_key,
                **attributes
            )

    print("제외된 링크:", skipped)

    return G

if __name__ == "__main__":
    G = build_walk_graph()

    components = list(nx.weakly_connected_components(G))
    largest = max(components, key=len)

    print("전체 노드:", G.number_of_nodes())
    print("전체 간선:", G.number_of_edges())
    print("셀프루프:", nx.number_of_selfloops(G))
    print("독립 네트워크:", len(components))
    print("최대 네트워크:", len(largest))
    print("최대 연결 비율:",
          len(largest) / G.number_of_nodes() * 100)