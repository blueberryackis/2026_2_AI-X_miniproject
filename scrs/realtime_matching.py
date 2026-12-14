
import re

from build_subway_graph import normalize_name


# API에서 사용하는 역명 정규화
def normalize_api_name(line, name):

    if name is None:
        return ""

    name = str(name).strip()

    # 부역명 제거
    name = re.sub(r"\([^)]*\)", "", name)

    name = name.strip()

    if name == "응암순환":
        name = "응암"

    return normalize_name(line, name)


# API 도착지방면에서 다음 역 추출
def extract_next_station(line, train_line_name):

    if not train_line_name:
        return None

    parts = str(train_line_name).rsplit("-", 1)

    if len(parts) != 2:
        return None

    name = parts[1].strip()

    name = re.sub(r"\([^)]*\)", "", name)

    if not name.endswith("방면"):
        return None

    name = name[:-2].strip()

    return normalize_api_name(line, name)


# 탑승 노드에서 다음 이동 역 또는 정류장 확인
def get_next_stop(G, ride_node):

    next_nodes = [
        v
        for _, v, data in G.out_edges(
            ride_node,
            data=True
        )
        if data.get("edge_type") == "ride"
    ]

    next_nodes = list(set(next_nodes))

    if len(next_nodes) != 1:
        return None

    return next_nodes[0]


# 그래프의 승차 간선과 실시간 데이터 매칭
def get_board_candidates(
    G,
    u,
    v,
    manager,
    force=False
):

    stop = G.nodes[u]
    ride = G.nodes[v]

    mode = ride["mode"]

    # 버스
    if (
        mode == "bus"
        and stop.get("node_type") == "bus_stop"
        and ride.get("node_type") == "bus_ride"
    ):

        return manager.get_bus(
            route_id=ride["route_id"],
            station_id=ride["station_id"],
            station_order=ride["station_order"],
            force=force
        )

    # 지하철
    elif (
        mode == "subway"
        and stop.get("node_type") == "subway_stop"
        and ride.get("node_type") == "subway_ride"
    ):

        line = ride["line"]
        station = stop["name"]

        next_node = get_next_stop(G, v)

        if next_node is None:
            return {
                "status": "unknown",
                "arrivals": []
            }

        next_station = normalize_api_name(
            line,
            G.nodes[next_node]["name"]
        )

        result = manager.get_subway(
            station=station,
            line=line,
            force=force
        )

        if result["status"] == "error":
            return result

        matched = []

        print(
            "\n[지하철 매칭]",
            station,
            "->",
            next_station
        )

        for arrival in result["arrivals"]:

            api_next = extract_next_station(
                line,
                arrival.get("train_line_name")
            )

            print(
                "API 방향:", arrival["direction"],
                "| 방면:", arrival["train_line_name"],
                "| 다음 역:", api_next,
                "| 종착역:", arrival["destination"]
            )

            if api_next == next_station:

                matched.append({
                    **arrival,
                    "match_type": "next_station",
                    "destination_verified": False
                })

        return {
            "status": (
                "direction_matched"
                if matched
                else "unknown"
            ),
            "arrivals": matched
        }

    return {
        "status": "unknown",
        "arrivals": []
    }
