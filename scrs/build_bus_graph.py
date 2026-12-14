
import pandas as pd
import numpy as np
import networkx as nx
import math

from pathlib import Path
from collections import Counter
from shapely.geometry import Point, LineString

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

MASTER_PATH = DATA_DIR / "서울시 노선 정류장마스터 정보.csv"
STATION_PATH = DATA_DIR / "bus_stations.xlsx"
ROUTE_PATH = DATA_DIR / "bus_routes.xlsx"
TIME_PATH = DATA_DIR / "bus_travel_time.csv"

# 임시 승하차 가중치 (초)
WAIT_TIME = 300
ALIGHT_TIME = 10

KEYS = [
    "노선_ID",
    "출발_정류장_ID",
    "도착_정류장_ID",
    "출발_정류장_순서",
    "도착_정류장_순서"
]

WEEKDAY_COLS = [
    f"weekday_{h:02d}" for h in range(24)
]

WEEKEND_COLS = [
    f"weekend_{h:02d}" for h in range(24)
]


# 경위도 사이의 직선거리(m)
def haversine(x1, y1, x2, y2):

    R = 6371000

    lat1 = math.radians(y1)
    lat2 = math.radians(y2)

    dlat = math.radians(y2 - y1)
    dlon = math.radians(x2 - x1)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 2 * R * math.asin(
        math.sqrt(min(1, max(0, a)))
    )


# 거리가 비슷한 실측 구간의 중앙값 사용
def estimate_travel_time(
    length,
    known_lengths,
    known_times
):

    k = min(101, len(known_lengths))

    differences = np.abs(
        known_lengths - length
    )

    indices = np.argpartition(
        differences, k - 1
    )[:k]

    return float(
        np.median(known_times[indices])
    )


def add_bus_graph(G):

    # 1. 데이터 불러오기
    stations = pd.read_excel(
        STATION_PATH,
        dtype={
            "NODE_ID": str,
            "ARS_ID": str
        }
    )

    routes = pd.read_excel(
        ROUTE_PATH,
        dtype={
            "ROUTE_ID": str,
            "NODE_ID": str,
            "ARS_ID": str,
            "노선명": str
        }
    )

    times = pd.read_csv(
        TIME_PATH,
        dtype={
            "노선_ID": str,
            "출발_정류장_ID": str,
            "도착_정류장_ID": str
        }
    )

    master = pd.read_csv(
        MASTER_PATH,
        encoding="cp949",
        dtype={
            "노선_ID": str,
            "정류장_ID": str
        }
)

    distance_keys = [
        "노선_ID",
        "정류장_ID",
        "정류장_순서"
    ]

    distance_lookup = master.set_index(
        distance_keys
    )["링크_구간거리(m)"].to_dict()

    routes["순번"] = routes["순번"].astype(int)

    # 2. 한강버스 노선 제외
    ferry_ids = set(
        stations.loc[
            stations["정류소타입"] == "한강선착장",
            "NODE_ID"
        ]
    )

    ferry_routes = set(
        routes.loc[
            routes["NODE_ID"].isin(ferry_ids),
            "ROUTE_ID"
        ]
    )

    routes = routes[
        ~routes["ROUTE_ID"].isin(ferry_routes)
    ].copy()

    # 3. 운행시간 검색용 딕셔너리 생성
    time_lookup = {}

    profile_cols = [
        "travel_time",
        "weekday_travel_time",
        "weekend_travel_time",
        "observed_days",
        "match_type"
    ] + WEEKDAY_COLS + WEEKEND_COLS

    for row in times[
        KEYS + profile_cols
    ].itertuples(index=False, name=None):

        key = tuple(row[:5])
        time_lookup[key] = tuple(row[5:])

    # 4. 정류장 검색용 딕셔너리 생성
    station_indexed = stations.set_index("NODE_ID")

    if not station_indexed.index.is_unique:
        raise ValueError("정류장 ID 중복 발생")

    station_lookup = station_indexed.to_dict("index")

    missing_stations = set()

    # 5. 물리적 정류장 노드 생성
    for _, row in routes.drop_duplicates(
        subset=["NODE_ID"]
    ).iterrows():

        station_id = row["NODE_ID"]
        stop_node = f"bus_stop_{station_id}"

        if station_id in station_lookup:

            info = station_lookup[station_id]
            station_type = info["정류소타입"]

        else:

            info = row
            station_type = "정보없음"

            missing_stations.add(station_id)

        x = float(info["X좌표"])
        y = float(info["Y좌표"])

        G.add_node(
            stop_node,
            mode="bus",
            node_type="bus_stop",
            station_id=station_id,
            ars_id=info["ARS_ID"],
            name=info["정류소명"],
            station_type=station_type,
            x=x,
            y=y,
            geometry=Point(x, y)
        )

    # 6. 노선별 탑승 노드 생성
    segments = []
    skipped_segments = 0

    for route_id, group in routes.groupby("ROUTE_ID"):

        group = group.sort_values("순번")

        previous_node = None
        previous_order = None
        previous_station = None

        for _, row in group.iterrows():

            order = int(row["순번"])
            station_id = row["NODE_ID"]
            route_name = row["노선명"]

            stop_node = f"bus_stop_{station_id}"
            ride_node = f"bus_{route_id}_{order}"

            stop = G.nodes[stop_node]

            x = stop["x"]
            y = stop["y"]

            G.add_node(
                ride_node,
                mode="bus",
                node_type="bus_ride",
                station_id=station_id,
                route_id=route_id,
                route_name=route_name,
                station_order=order,
                name=stop["name"],
                x=x,
                y=y,
                geometry=Point(x, y)
            )

            # 승차 간선
            G.add_edge(
                stop_node,
                ride_node,
                key=f"bus_board_{route_id}_{order}",
                mode="bus",
                edge_type="board",
                route_id=route_id,
                length=0.0,
                travel_time=WAIT_TIME,
                time_source="temporary",
                geometry=None
            )

            # 하차 간선
            G.add_edge(
                ride_node,
                stop_node,
                key=f"bus_alight_{route_id}_{order}",
                mode="bus",
                edge_type="alight",
                route_id=route_id,
                length=0.0,
                travel_time=ALIGHT_TIME,
                time_source="temporary",
                geometry=None
            )

            # 버스 이동 구간 정보 수집
            if previous_node is not None:

                if order == previous_order + 1:

                    prev = G.nodes[previous_node]

                    straight_length = haversine(
                        prev["x"],
                        prev["y"],
                        x,
                        y
                    )

                    actual_length = distance_lookup.get(
                        (route_id, station_id, order)
                    )

                    previous_exists = (
                        route_id,
                        previous_station,
                        previous_order
                    ) in distance_lookup

                    if (
                        previous_exists
                        and actual_length is not None
                        and pd.notna(actual_length)
                        and actual_length > 0
                    ):
                        length = float(actual_length)
                        distance_source = "official_segment"

                    else:
                        length = straight_length
                        distance_source = "straight_line"

                    lookup_key = (
                        route_id,
                        previous_station,
                        station_id,
                        previous_order,
                        order
                    )

                    profile = time_lookup.get(
                        lookup_key
                    )

                    segments.append({
                        "u": previous_node,
                        "v": ride_node,
                        "key": (
                            f"bus_{route_id}_"
                            f"{previous_order}_{order}"
                        ),
                        "route_id": route_id,
                        "route_name": route_name,
                        "length": length,
                        "straight_length": straight_length,
                        "distance_source": distance_source,
                        "profile": profile
                    })

                else:
                    skipped_segments += 1

            previous_node = ride_node
            previous_order = order
            previous_station = station_id

    # 7. 실측 운행시간이 있는 구간 수집
    known_lengths = []
    known_times = []

    for segment in segments:

        profile = segment["profile"]

        if (
            profile is not None
            and pd.notna(profile[0])
            and profile[0] > 0
        ):

            # known_lengths.append 부분 수정
            known_lengths.append(segment["straight_length"])

            known_times.append(
                float(profile[0])
            )

    known_lengths = np.asarray(known_lengths)
    known_times = np.asarray(known_times)

    if len(known_times) == 0:
        raise ValueError(
            "매칭된 운행시간 데이터가 없습니다."
        )

    # 8. 실제 버스 이동 간선 생성
    source_counts = Counter()

    for segment in segments:

        u = segment["u"]
        v = segment["v"]

        profile = segment["profile"]
        length = segment["length"]

        # 실측 운행시간이 존재하는 경우
        if (
            profile is not None
            and pd.notna(profile[0])
            and profile[0] > 0
        ):

            travel_time = float(profile[0])

            weekday_time = profile[1]
            weekend_time = profile[2]

            observed_days = int(profile[3])
            time_source = profile[4]

            weekday_times = tuple(
                float(t) if pd.notna(t) else None
                for t in profile[5:29]
            )

            weekend_times = tuple(
                float(t) if pd.notna(t) else None
                for t in profile[29:53]
            )

        # 실측 운행시간이 없는 경우
        else:

            # 운행시간 추정 부분 수정
            travel_time = estimate_travel_time(
                segment["straight_length"],
                known_lengths,
                known_times
            )

            weekday_time = None
            weekend_time = None

            weekday_times = (None,) * 24
            weekend_times = (None,) * 24

            observed_days = 0
            time_source = "estimated"

        source_counts[time_source] += 1

        start = G.nodes[u]
        end = G.nodes[v]

        G.add_edge(
            u,
            v,
            key=segment["key"],
            mode="bus",
            edge_type="ride",
            route_id=segment["route_id"],
            route_name=segment["route_name"],
            length=length,
            distance_source=segment["distance_source"],
            straight_length=segment["straight_length"],
            travel_time=travel_time,
            weekday_travel_time=(
                float(weekday_time)
                if pd.notna(weekday_time)
                else None
            ),
            weekend_travel_time=(
                float(weekend_time)
                if pd.notna(weekend_time)
                else None
            ),
            weekday_times=weekday_times,
            weekend_times=weekend_times,
            observed_days=observed_days,
            time_source=time_source,
            geometry=LineString([
                (start["x"], start["y"]),
                (end["x"], end["y"])
            ])
        )

    # 9. 결과 출력
    print("\n===== 버스 그래프 구성 완료 =====")

    print("버스 노선 수:",
          routes["ROUTE_ID"].nunique())

    print("물리적 정류장:",
          routes["NODE_ID"].nunique())

    print("노선별 탑승 노드:", len(routes))

    print("제외된 한강버스 노선:",
          len(ferry_routes))

    print("보완된 정류장:",
          len(missing_stations))

    print("순번 누락 구간:", skipped_segments)

    print("\n운행시간 데이터 출처:")

    for source, count in source_counts.items():
        print(f"{source}: {count}")

    return G


# 단독 실행 테스트
if __name__ == "__main__":

    G = nx.MultiDiGraph()

    add_bus_graph(G)

    print("\n전체 노드:", G.number_of_nodes())
    print("전체 간선:", G.number_of_edges())

    print("\n노드 유형별 개수:")

    print(Counter(
        data["node_type"]
        for _, data in G.nodes(data=True)
    ))

    print("\n간선 유형별 개수:")

    print(Counter(
        data["edge_type"]
        for _, _, data in G.edges(data=True)
    ))

    print("\n버스 이동 간선 예시:")

    for u, v, key, data in G.edges(
        keys=True,
        data=True
    ):

        if data["edge_type"] == "ride":

            print("출발:", u)
            print("도착:", v)
            print("Key:", key)
            print("속성:", data)

            break

    print("\n잘못된 이동시간 간선:")

    print(sum(
        not math.isfinite(data["travel_time"])
        or data["travel_time"] <= 0
        for _, _, data in G.edges(data=True)
    ))


    # 753번 버스 경로 탐색 테스트
    route_id = "100100118"

    # 753번 버스의 간선만 사용하는 그래프
    route_graph = nx.subgraph_view(
        G,
        filter_edge=lambda u, v, k:
            G[u][v][k].get("route_id") == route_id
    )

    start = "bus_stop_111000299"  # 구산동사거리
    end = "bus_stop_111000117"    # 구산역4번출구

    distance, path = nx.single_source_dijkstra(
        route_graph,
        start,
        end,
        weight="travel_time"
    )

    print("\n===== 753번 경로 탐색 =====")

    for node in path:
        print(node, G.nodes[node]["name"])

    print("\n예상 소요시간:", round(distance / 60, 2), "분")

    print("\n구간별 이동시간:")

    for u, v in zip(path, path[1:]):

        edge = min(
            route_graph[u][v].values(),
            key=lambda e: e["travel_time"]
        )

        print(
            G.nodes[u]["name"],
            "->",
            G.nodes[v]["name"],
            edge["edge_type"],
            edge["travel_time"],
            "초"
        )