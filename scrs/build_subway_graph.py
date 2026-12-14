
import pandas as pd
import networkx as nx
import math

from pathlib import Path
from collections import Counter, defaultdict
from itertools import combinations
from shapely.geometry import Point, LineString

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

STATION_PATH = DATA_DIR / "subway_stations.csv"
LINK_PATH = DATA_DIR / "subway_links.csv"

# 임시 가중치 (초)
WAIT_TIME = 180
ALIGHT_TIME = 10
TRANSFER_TIME = 180


# 1. 역명 정규화
def normalize_name(line, name):

    name = str(name).strip()

    aliases = {
        (1, "서울"): "서울역",
        (4, "서울"): "서울역",
        (6, "신내역"): "신내",
        (7, "뚝섬유원지"): "자양",
        (4, "총신대입구"): "이수",
        (7, "총신대입구"): "이수"
    }

    return aliases.get((line, name), name)


# 2. 소요시간을 초 단위로 변환
def parse_time(value):

    minutes, seconds = map(
        int, str(value).strip().split(":")
    )

    return minutes * 60 + seconds


def add_subway_graph(G):

    # 3. 데이터 불러오기
    stations = pd.read_csv(
        STATION_PATH,
        encoding="cp949",
        dtype={"고유역번호(외부역코드)": str}
    )

    links = pd.read_csv(
        LINK_PATH,
        encoding="cp949"
    )

    stations["역명"] = [
        normalize_name(line, name)
        for line, name in zip(
            stations["호선"], stations["역명"]
        )
    ]

    links["역명"] = [
        normalize_name(line, name)
        for line, name in zip(
            links["호선"], links["역명"]
        )
    ]

    # 4. 암사역사공원 좌표 보완
    stations["coordinate_source"] = "official_csv"

    exists = (
        (stations["호선"] == 8)
        & (stations["역명"] == "암사역사공원")
    ).any()

    if not exists:

        extra_station = pd.DataFrame([{
            "호선": 8,
            "역명": "암사역사공원",
            "고유역번호(외부역코드)": "amsa_history_park",
            "위도": 37.55717,
            "경도": 127.13756,
            "coordinate_source": "external_approx"
        }])

        stations = pd.concat(
            [stations, extra_station],
            ignore_index=True
        )

    # 5. 물리적 역사 노드 생성
    station_lookup = {}
    station_groups = defaultdict(list)

    for _, row in stations.iterrows():

        line = int(row["호선"])
        name = row["역명"]

        code = str(row["고유역번호(외부역코드)"])

        x = float(row["경도"])
        y = float(row["위도"])

        node_id = f"subway_stop_{line}_{code}"

        if (line, name) in station_lookup:
            raise ValueError(
                f"동일 호선 내 역명 중복: {line} {name}"
            )

        station_lookup[(line, name)] = node_id
        station_groups[name].append(node_id)

        G.add_node(
            node_id,
            mode="subway",
            node_type="subway_stop",
            station_id=code,
            station_code=code,
            name=name,
            line=line,
            x=x,
            y=y,
            coordinate_source=row["coordinate_source"],
            geometry=Point(x, y)
        )

    # 좌표가 없는 역사 확인
    missing = [
        (line, name)
        for line, name in zip(
            links["호선"], links["역명"]
        )
        if (line, name) not in station_lookup
    ]

    if missing:
        raise ValueError(
            f"역사 좌표 미매칭: {missing}"
        )

    # 6. 분기 구간 예외 설정
    branch_previous = {
        (2, "용답"): "성수",
        (2, "도림천"): "신도림",
        (5, "둔촌동"): "강동"
    }

    segment_lookup = {}
    line_sequences = {}

    # 7. 역간 이동 데이터 구성
    for line, group in links.groupby("호선"):

        line = int(line)

        group = group.sort_values("연번")

        names = group["역명"].tolist()
        line_sequences[line] = names

        # 6호선 응암순환 종료 위치
        loop_end = None

        if line == 6:

            loop_end = [
                i for i, name in enumerate(names)
                if name == "응암"
            ][1]

        rows = group.to_dict("records")

        for i in range(1, len(rows)):

            row = rows[i]

            current = row["역명"]
            previous = names[i - 1]

            # 지선 시작역 연결 보정
            previous = branch_previous.get(
                (line, current),
                previous
            )

            length = float(
                row["역간거리(km)"]
            ) * 1000

            travel_time = parse_time(
                row["소요시간"]
            )

            if length <= 0 or travel_time <= 0:
                raise ValueError(
                    f"잘못된 역간 데이터: "
                    f"{line} {previous} -> {current}"
                )

            segment_lookup[
                (line, previous, current)
            ] = (length, travel_time)

            # 6호선 응암순환은 단방향
            one_way = (
                line == 6
                and i <= loop_end
            )

            # 나머지는 역방향 이동 허용
            if not one_way:

                segment_lookup[
                    (line, current, previous)
                ] = (length, travel_time)

    # 8. 운행 계통별 탑승 노드 및 간선 생성
    def add_service(
        line,
        service,
        names,
        circular=False
    ):

        ride_nodes = []

        route_id = f"subway_{line}_{service}"

        # 운행 순서별 탑승 노드
        for order, name in enumerate(names):

            stop_node = station_lookup[(line, name)]
            stop = G.nodes[stop_node]

            ride_node = (
                f"subway_{line}_{service}_{order}"
            )

            ride_nodes.append(ride_node)

            G.add_node(
                ride_node,
                mode="subway",
                node_type="subway_ride",
                station_id=stop["station_id"],
                station_code=stop["station_code"],
                route_id=route_id,
                line=line,
                service=service,
                station_order=order,
                name=name,
                x=stop["x"],
                y=stop["y"],
                geometry=stop["geometry"]
            )

            # 마지막 역에서는 승차 불가
            if circular or order < len(names) - 1:

                G.add_edge(
                    stop_node,
                    ride_node,
                    key=f"board_{ride_node}",
                    mode="subway",
                    edge_type="board",
                    line=line,
                    route_id=route_id,
                    length=0.0,
                    travel_time=WAIT_TIME,
                    time_source="temporary",
                    geometry=None
                )

            # 첫 역에서는 하차할 필요 없음
            if circular or order > 0:

                G.add_edge(
                    ride_node,
                    stop_node,
                    key=f"alight_{ride_node}",
                    mode="subway",
                    edge_type="alight",
                    line=line,
                    route_id=route_id,
                    length=0.0,
                    travel_time=ALIGHT_TIME,
                    time_source="temporary",
                    geometry=None
                )

        # 인접한 역사 연결
        pairs = list(zip(
            ride_nodes,
            ride_nodes[1:]
        ))

        # 2호선 순환선 마지막 역과 첫 역 연결
        if circular:

            pairs.append((
                ride_nodes[-1],
                ride_nodes[0]
            ))

        for u, v in pairs:

            start = G.nodes[u]
            end = G.nodes[v]

            segment_key = (
                line,
                start["name"],
                end["name"]
            )

            if segment_key not in segment_lookup:
                raise ValueError(
                    f"역간 이동 정보 없음: {segment_key}"
                )

            length, travel_time = (
                segment_lookup[segment_key]
            )

            G.add_edge(
                u,
                v,
                key=f"ride_{u}_{v}",
                mode="subway",
                edge_type="ride",
                line=line,
                route_id=route_id,
                route_name=f"{line}호선",
                service=service,
                length=length,
                travel_time=travel_time,
                distance_source="official_segment",
                time_source="official_segment",
                geometry=LineString([
                    (start["x"], start["y"]),
                    (end["x"], end["y"])
                ])
            )

    # 양방향 운행 계통 생성
    def add_bidirectional(
        line,
        service,
        names,
        circular=False
    ):

        add_service(
            line,
            f"{service}_forward",
            names,
            circular
        )

        add_service(
            line,
            f"{service}_reverse",
            names[::-1],
            circular
        )

    # 9. 호선별 운행 계통 생성
    for line, names in line_sequences.items():

        # 2호선
        if line == 2:

            # 시청역 두 번째 등장 위치
            ring_end = names.index("시청", 1)

            # 순환 본선
            main = names[:ring_end]

            # 성수지선
            seongsu = (
                ["성수"]
                + names[
                    names.index("용답"):
                    names.index("신설동") + 1
                ]
            )

            # 신정지선
            sinjeong = (
                ["신도림"]
                + names[names.index("도림천"):]
            )

            add_bidirectional(
                2, "main", main, circular=True
            )

            add_bidirectional(
                2, "seongsu", seongsu
            )

            add_bidirectional(
                2, "sinjeong", sinjeong
            )

        # 5호선
        elif line == 5:

            branch_index = names.index("둔촌동")
            gangdong_index = names.index("강동")

            # 하남검단산행 전체 경로
            hanam = names[:branch_index]

            # 마천행 전체 경로
            macheon = (
                names[:gangdong_index + 1]
                + names[branch_index:]
            )

            add_bidirectional(
                5, "hanam", hanam
            )

            add_bidirectional(
                5, "macheon", macheon
            )

        # 6호선
        elif line == 6:

            loop_end = [
                i for i, name in enumerate(names)
                if name == "응암"
            ][1]

            # 응암 -> 역촌 -> ... -> 응암
            loop = names[:loop_end + 1]

            # 응암 -> 새절 -> ... -> 신내
            trunk = names[loop_end:]

            # 신내 -> 응암 -> 순환 -> 응암 -> 신내
            full_service = (
                trunk[::-1]
                + loop[1:]
                + trunk[1:]
            )

            add_service(
                6,
                "eungam_loop",
                full_service
            )

        # 일반 양방향 노선
        else:

            add_bidirectional(
                line, "main", names
            )

    # 10. 호선 간 환승 간선 생성
    transfer_count = 0

    for name, nodes in station_groups.items():

        if len(nodes) < 2:
            continue

        for u, v in combinations(nodes, 2):

            if G.nodes[u]["line"] == G.nodes[v]["line"]:
                continue

            attributes = {
                "mode": "subway",
                "edge_type": "transfer",
                "length": 0.0,
                "travel_time": TRANSFER_TIME,
                "distance_source": "unknown",
                "time_source": "temporary",
                "geometry": None
            }

            G.add_edge(
                u,
                v,
                key=f"transfer_{u}_{v}",
                **attributes
            )

            G.add_edge(
                v,
                u,
                key=f"transfer_{v}_{u}",
                **attributes
            )

            transfer_count += 2

    print("\n===== 지하철 그래프 구성 완료 =====")

    print("물리적 역사:", len(station_lookup))
    print("역명 매칭 실패:", len(missing))
    print("호선 간 환승 간선:", transfer_count)

    return G


# 단독 실행 테스트
if __name__ == "__main__":

    G = nx.MultiDiGraph()

    add_subway_graph(G)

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

    print("\n잘못된 이동시간 간선:")

    print(sum(
        not math.isfinite(data["travel_time"])
        or data["travel_time"] <= 0
        for _, _, data in G.edges(data=True)
    ))

    # 실제 생성된 역간 연결 검증
    ride_pairs = {
        (
            data["line"],
            G.nodes[u]["name"],
            G.nodes[v]["name"]
        )
        for u, v, data in G.edges(data=True)
        if data["edge_type"] == "ride"
    }

    print("\n===== 특수 구간 검증 =====")

    checks = [
        (2, "충정로", "시청", True),
        (2, "시청", "충정로", True),
        (2, "성수", "용답", True),
        (2, "시청", "용답", False),
        (2, "신도림", "도림천", True),
        (2, "신설동", "도림천", False),
        (5, "강동", "둔촌동", True),
        (5, "하남검단산", "둔촌동", False),
        (6, "응암", "역촌", True),
        (6, "역촌", "응암", False),
        (6, "구산", "응암", True),
        (6, "응암", "구산", False),
        (8, "암사역사공원", "암사", True)
    ]

    for line, start, end, expected in checks:

        exists = (line, start, end) in ride_pairs

        status = "PASS" if exists == expected else "FAIL"

        print(
            f"{line}호선 {start} -> {end}: "
            f"{status}"
        )


    def find_station(line, name):

        return next(
            node
            for node, data in G.nodes(data=True)
            if data["node_type"] == "subway_stop"
            and data["line"] == line
            and data["name"] == name
        )


    tests = [
        (2, "건대입구", 2, "강남"),
        (2, "뚝섬", 2, "용답"),
        (6, "역촌", 6, "응암"),
        (2, "건대입구", 7, "건대입구")
    ]

    for start_line, start_name, end_line, end_name in tests:

        start = find_station(start_line, start_name)
        end = find_station(end_line, end_name)

        test_graph = G

        # 동일 호선 테스트는 해당 호선으로 제한
        if start_line == end_line:

            test_graph = nx.subgraph_view(
                G,
                filter_node=lambda n:
                    G.nodes[n]["line"] == start_line
            )

        distance, path = nx.single_source_dijkstra(
            test_graph,
            start,
            end,
            weight="travel_time"
        )

        print(
            f"\n===== {start_name}({start_line}호선)"
            f" -> {end_name}({end_line}호선) ====="
        )

        edge_counts = Counter()

        for u, v in zip(path, path[1:]):

            edge = min(
                test_graph[u][v].values(),
                key=lambda e: e["travel_time"]
            )

            edge_counts[edge["edge_type"]] += 1

            print(
                G.nodes[u]["name"],
                "->",
                G.nodes[v]["name"],
                edge["edge_type"],
                edge["travel_time"],
                "초"
            )

        print("승차 횟수:", edge_counts["board"])
        print("환승 간선:", edge_counts["transfer"])
        print("총 소요시간:", round(distance / 60, 2), "분")