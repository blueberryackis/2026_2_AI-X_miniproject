
import folium
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def draw_route_map(G, path, path_edges, distance):

    start = path[0]
    end = path[-1]

    # 배경 지도 생성
    m = folium.Map(
        location=[
            G.nodes[start]["y"],
            G.nodes[start]["x"]
        ],
        zoom_start=15,
        tiles="OpenStreetMap",
        prefer_canvas=True
    )

    network_layer = folium.FeatureGroup(
        name="전체 보행 네트워크",
        show=False
    )

    route_layer = folium.FeatureGroup(
        name="최단 경로",
        show=True
    )

    # 전체 보행 네트워크
    drawn = set()

    for u, v, key, data in G.edges(keys=True, data=True):

        if key in drawn:
            continue

        drawn.add(key)

        coords = [
            (y, x)
            for x, y in data["geometry"].coords
        ]

        folium.PolyLine(
            locations=coords,
            color="gray",
            weight=2,
            opacity=0.4
        ).add_to(network_layer)

    # 최단 경로
    route_coords = []

    for u, v, key in path_edges:

        edge = G[u][v][key]

        coords = [
            (y, x)
            for x, y in edge["geometry"].coords
        ]

        route_coords.extend(coords)

        folium.PolyLine(
            locations=coords,
            color="#ef4444",
            weight=5,
            opacity=1,
            tooltip=f"거리: {edge['length']:.2f}m"
        ).add_to(route_layer)

    # 출발지 마커
    folium.Marker(
        location=[
            G.nodes[start]["y"],
            G.nodes[start]["x"]
        ],
        tooltip="출발지",
        popup=start,
        icon=folium.Icon(color="green")
    ).add_to(m)

    # 목적지 마커
    folium.Marker(
        location=[
            G.nodes[end]["y"],
            G.nodes[end]["x"]
        ],
        tooltip="목적지",
        popup=f"{end}<br>총 거리: {distance:.2f}m",
        icon=folium.Icon(color="red")
    ).add_to(m)

    network_layer.add_to(m)
    route_layer.add_to(m)

    folium.LayerControl().add_to(m)

    # 경로에 맞춰 지도 확대 범위 조절
    if route_coords:
        m.fit_bounds(route_coords)

    output = BASE_DIR / "route_map.html"

    m.save(str(output))

    print("지도 저장 완료:", output)



import folium

from pathlib import Path


SUBWAY_COLORS = {
    1: "#0052A4",
    2: "#00A84D",
    3: "#EF7C1C",
    4: "#00A5DE",
    5: "#996CAC",
    6: "#CD7C2F",
    7: "#747F00",
    8: "#E6186C"
}


def draw_integrated_route(
    G,
    path,
    path_edges,
    total_time
):

    start = G.nodes[path[0]]
    end = G.nodes[path[-1]]

    m = folium.Map(
        location=[start["y"], start["x"]],
        zoom_start=12,
        tiles="OpenStreetMap"
    )

    # 교통수단별 지도 레이어
    walk_layer = folium.FeatureGroup(name="도보")
    bus_layer = folium.FeatureGroup(name="버스")
    subway_layer = folium.FeatureGroup(name="지하철")
    marker_layer = folium.FeatureGroup(name="승하차 및 환승")

    for u, v, key in path_edges:

        data = G[u][v][key]

        mode = data.get("mode", "walk")
        edge_type = data.get("edge_type", "walk")

        u_data = G.nodes[u]
        v_data = G.nodes[v]

        # 승차, 하차, 환승 위치 표시
        if edge_type in ["board", "alight", "transfer"]:

            labels = {
                "board": "승차",
                "alight": "하차",
                "transfer": "환승"
            }

            name = u_data.get("name", u)

            route_name = (
                v_data.get("route_name")
                or u_data.get("route_name")
                or data.get("route_id", "")
            )

            folium.CircleMarker(
                location=[u_data["y"], u_data["x"]],
                radius=6,
                color="#333333",
                fill=True,
                fill_color="white",
                fill_opacity=1,
                tooltip=f"{name} - {labels[edge_type]}",
                popup=f"{name} / {labels[edge_type]} / {route_name}"
            ).add_to(marker_layer)

            continue

        # 교통수단별 색상
        if mode == "walk":

            color = "#16A34A"
            layer = walk_layer
            weight = 4

        elif mode == "bus":

            color = "#2563EB"
            layer = bus_layer
            weight = 5

        elif mode == "subway":

            color = SUBWAY_COLORS.get(
                data.get("line"),
                "#9333EA"
            )

            layer = subway_layer
            weight = 6

        else:
            continue

        # 간선 지오메트리
        geometry = data.get("geometry")

        if geometry is None or geometry.is_empty:

            continue

        if geometry.geom_type == "LineString":

            lines = [geometry]

        elif geometry.geom_type == "MultiLineString":

            lines = list(geometry.geoms)

        else:

            continue

        for line in lines:

            # Shapely: 경도, 위도
            # Folium: 위도, 경도
            coords = [
                (coord[1], coord[0])
                for coord in line.coords
            ]

            folium.PolyLine(
                locations=coords,
                color=color,
                weight=weight,
                opacity=0.85,
                dash_array=(
                    "5, 5"
                    if edge_type == "access"
                    else None
                ),
                tooltip=(
                    f"{mode} | "
                    f"{data.get('length', 0):.1f}m"
                )
            ).add_to(layer)

    # 출발지
    folium.Marker(
        location=[start["y"], start["x"]],
        tooltip="출발 노드",
        icon=folium.Icon(color="green")
    ).add_to(m)

    # 목적지
    folium.Marker(
        location=[end["y"], end["x"]],
        tooltip="도착 노드",
        icon=folium.Icon(color="red")
    ).add_to(m)

    walk_layer.add_to(m)
    bus_layer.add_to(m)
    subway_layer.add_to(m)
    marker_layer.add_to(m)

    folium.LayerControl().add_to(m)

    # 전체 경로가 화면에 표시되도록 설정
    bounds = [
        [G.nodes[node]["y"], G.nodes[node]["x"]]
        for node in path
    ]

    m.fit_bounds(bounds)

    output_path = (
        Path(__file__).resolve().parent
        / "integrated_route_map.html"
    )

    m.save(str(output_path))

    print("\n예상 소요시간:", round(total_time / 60, 2), "분")
    print("지도 저장 완료:", output_path)

    return m
