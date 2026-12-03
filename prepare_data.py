"""전체 서울 도보 네트워크 CSV에서 종로구·중구만 뽑아 앱용 가벼운 파일을 만든다.

사용법 (내 컴퓨터에서 한 번만 실행):
    python prepare_data.py 서울시_자치구별_도보_네트워크_공간정보.csv

결과: data/nodes.csv, data/edges.csv  (이 두 파일만 깃허브에 올리면 돼요)
"""
import re
import sys

import networkx as nx
import pandas as pd

SRC = sys.argv[1] if len(sys.argv) > 1 else "서울시_자치구별_도보_네트워크_공간정보.csv"
AREAS = ["종로구", "중구"]

try:
    raw = pd.read_csv(SRC, encoding="cp949", low_memory=False)
except UnicodeDecodeError:
    raw = pd.read_csv(SRC, encoding="utf-8-sig", low_memory=False)

raw = raw[raw["시군구명"].isin(AREAS)]
nodes = raw[raw["노드링크 유형"] == "NODE"]
links = raw[raw["노드링크 유형"] == "LINK"]


def parse_point(wkt):
    m = re.match(r"POINT\(([\d.]+) ([\d.]+)\)", wkt)
    return float(m[1]), float(m[2])


# 노드: id -> (경도, 위도)
xy = {}
for nid, wkt in zip(nodes["노드 ID"], nodes["노드 WKT"]):
    xy[int(nid)] = parse_point(wkt)

# 링크: 시작노드와 종료노드가 모두 있는 것만
rows = []
for r in links.itertuples(index=False):
    u, v = r[7], r[8]
    if pd.isna(u) or pd.isna(v):
        continue
    u, v = int(u), int(v)
    if u in xy and v in xy:
        rows.append({
            "u": u, "v": v, "length": float(r[9]),
            "crosswalk": int(r[19] == 1),     # 횡단보도
            "overpass": int(r[18] == 1),      # 육교
            "bridge": int(r[16] == 1),        # 교량
            "tunnel": int(r[17] == 1),        # 터널
            "indoor": int(r[21] == 1),        # 건물 내
        })
edges = pd.DataFrame(rows)

# 서로 이어지지 않은 작은 조각은 버리고 가장 큰 덩어리만 사용
G = nx.Graph()
G.add_edges_from(zip(edges["u"], edges["v"]))
biggest = max(nx.connected_components(G), key=len)
edges = edges[edges["u"].isin(biggest) & edges["v"].isin(biggest)]
keep = set(edges["u"]) | set(edges["v"])

out_nodes = pd.DataFrame(
    [{"id": n, "lon": xy[n][0], "lat": xy[n][1]} for n in sorted(keep)]
)
out_nodes.to_csv("data/nodes.csv", index=False)
edges.to_csv("data/edges.csv", index=False)
print(f"노드 {len(out_nodes):,}개, 링크 {len(edges):,}개 저장 완료 (data/ 폴더)")
