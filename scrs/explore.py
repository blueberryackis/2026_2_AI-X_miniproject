import pandas as pd

df = pd.read_csv("data/walking_network.csv", low_memory=False)

nodes = df[df["NODE_TYPE"] == "NODE"].copy()
links = df[df["NODE_TYPE"] == "LINK"].copy()

nodes = nodes.drop(columns=[
    "NODE_TYPE",
    "LNKG_WKT",
    "LNKG_ID",
    "LNKG_TYPE_CD",
    "BGNG_LNKG_ID",
    "END_LNKG_ID",
    "LNKG_LEN"
])

links = links.drop(columns=[
    "NODE_TYPE",
    "NODE_WKT",
    "NODE_ID",
    "NODE_TYPE_CD"
])


node_ids = set(nodes["NODE_ID"])

start_valid = links["BGNG_LNKG_ID"].isin(node_ids)
end_valid = links["END_LNKG_ID"].isin(node_ids)

valid_links = links[start_valid & end_valid].copy()
invalid_links = links[~(start_valid & end_valid)].copy()

from shapely import wkt

nodes["geometry"] = nodes["NODE_WKT"].apply(wkt.loads)
links["geometry"] = links["LNKG_WKT"].apply(wkt.loads)

import folium

m = folium.Map(
    location=[
        nodes["geometry"].apply(lambda p: p.y).mean(),
        nodes["geometry"].apply(lambda p: p.x).mean()
    ],
    zoom_start=14,
    #tiles="CartoDB positron",
    prefer_canvas=True
)

node_layer = folium.FeatureGroup(name="Nodes", show=False)
link_layer = folium.FeatureGroup(name="Links")

# 노드 시각화
for point in nodes["geometry"]:
    folium.CircleMarker(
        location=[point.y, point.x],
        radius=2,
        color="#2563eb",
        weight=1,
        fill=True,
        fill_opacity=0.8
    ).add_to(node_layer)

# 링크 시각화
for line in links["geometry"]:
    coords = [(y, x) for x, y in line.coords]

    folium.PolyLine(
        locations=coords,
        color="#16a34a",
        weight=2,
        opacity=0.8
    ).add_to(link_layer)

node_layer.add_to(m)
link_layer.add_to(m)

folium.LayerControl().add_to(m)

m.save("walking_map.html")

print("지도 생성 완료!")
