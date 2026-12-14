
import math
import time

from realtime_matching import get_board_candidates

from realtime_weights import (
    evaluate_realtime_route,
    verify_subway_destination,
    find_exit_node
)


# 환승 성공 확률 계산
def calculate_probability(
    user_arrival_at,
    vehicle_arrival_at,
    boarding_buffer=20,
    user_time_std=45,
    vehicle_time_std=60
):

    if (
        user_time_std < 0
        or vehicle_time_std < 0
        or boarding_buffer < 0
    ):
        raise ValueError("설정값은 음수일 수 없습니다.")

    # 사용자가 도착한 후 차량이 도착하기까지의 시간
    raw_margin = vehicle_arrival_at - user_arrival_at

    # 승차 준비시간까지 고려한 실제 예상 여유시간
    margin = raw_margin - boarding_buffer

    # 두 예측 오차의 표준편차 결합
    std = math.hypot(
        user_time_std,
        vehicle_time_std
    )

    if std == 0:

        probability = 1.0 if margin >= 0 else 0.0

    else:

        z = margin / std

        probability = 0.5 * (
            1 + math.erf(z / math.sqrt(2))
        )

    return {
        "probability": probability,
        "probability_percent": probability * 100,
        "raw_margin": raw_margin,
        "margin": margin,
        "combined_std": std
    }


# 환승 가능성에 따른 안내 문구
def get_recommendation(probability):

    if probability >= 0.8:
        return "현재 예상 속도로 환승할 가능성이 높습니다."

    elif probability >= 0.5:
        return "환승 여유가 부족할 수 있습니다."

    else:
        return "다음 차량 이용을 권장합니다."


# 다음 승차 또는 환승 가능성 예측
def predict_next_boarding(
    G,
    path_edges,
    profile,
    manager,
    start_distance=0,
    user_time_std=45,
    vehicle_time_std=60,
    max_ready_seconds=900,
    force=False
):

    now = time.time()

    # 다음 승차 간선 찾기
    board_index = next(
        (
            i
            for i, (u, v, key) in enumerate(path_edges)
            if G[u][v][key].get("edge_type") == "board"
        ),
        None
    )

    if board_index is None:

        return {
            "status": "no_boarding",
            "message": "남은 승차 일정이 없습니다.",
            "vehicles": []
        }

    u, v, key = path_edges[board_index]

    # 승차 위치까지의 남은 이동 구간
    before_board = path_edges[:board_index]

    # 승차 대기시간을 제외한 도착 예정시간 계산
    ready_seconds, _ = evaluate_realtime_route(
        G,
        before_board,
        profile,
        manager,
        start_distance=start_distance,
        departure_at=now
    )

    ready_at = now + ready_seconds

    result = {
        "station_name": G.nodes[u].get("name", u),
        "mode": G.nodes[v]["mode"],
        "route_id": G.nodes[v]["route_id"],
        "route_name": G.nodes[v].get("route_name"),
        "line": G.nodes[v].get("line"),
        "ready_seconds": ready_seconds,
        "ready_at": ready_at,
        "boarding_buffer": profile.boarding_buffer,
        "probability_source": "assumed_normal_model",
        "vehicles": []
    }

    # 너무 먼 미래의 환승은 확률 계산 보류
    if ready_seconds > max_ready_seconds:

        result["status"] = "too_early"
        result["message"] = "환승 위치에 가까워지면 다시 예측합니다."

        return result

    # 실시간 차량 도착정보 조회
    realtime = get_board_candidates(
        G,
        u,
        v,
        manager,
        force=force
    )

    arrivals = realtime["arrivals"]
    print("API 조회 상태:", realtime["status"])
    print("방향 매칭 차량 수:", len(arrivals))

    for arrival in arrivals:
        print(
            "종착역:", arrival.get("destination"),
            "| 도착정보:", arrival.get("message"),
            "| 남은 시간:",
            manager.remaining_seconds(arrival)
        )

    # 지하철은 실제 하차역까지 운행하는지 검증
    if result["mode"] == "subway":

        exit_node = find_exit_node(
            G,
            path_edges,
            board_index
        )

        arrivals = [
            arrival
            for arrival in arrivals
            if verify_subway_destination(
                G,
                v,
                exit_node,
                arrival
            )
        ]

    print("종착역 검증 통과 차량 수:", len(arrivals))
    checked_at = time.time()

    for arrival in arrivals:

        arrival_at = arrival.get("arrival_at")

        if arrival_at is None:
            continue

        # 이미 도착 예정시각이 지난 차량 제외
        if arrival_at < checked_at:
            continue

        prediction = calculate_probability(
            user_arrival_at=ready_at,
            vehicle_arrival_at=arrival_at,
            boarding_buffer=profile.boarding_buffer,
            user_time_std=user_time_std,
            vehicle_time_std=vehicle_time_std
        )

        result["vehicles"].append({
            **prediction,
            "arrival_at": arrival_at,
            "remaining_seconds": arrival_at - checked_at,
            "destination": arrival.get("destination"),
            "message": arrival.get("message"),
            "recommendation": get_recommendation(
                prediction["probability"]
            )
        })

    # 도착 예정시각 기준 정렬
    result["vehicles"].sort(
        key=lambda vehicle: vehicle["arrival_at"]
    )

    if result["vehicles"]:

        result["status"] = "ok"
        result["message"] = "환승 가능성 계산 완료"

    else:

        result["status"] = "unknown"
        result["message"] = "검증 가능한 차량 도착정보가 부족합니다."

    return result



if __name__ == "__main__":

    tests = [
        ("충분한 여유", 180, 360),
        ("적당한 여유", 180, 260),
        ("최소 여유", 180, 200),
        ("매우 촉박", 180, 187),
        ("도착시간 부족", 180, 150),
        ("크게 늦음", 180, 30)
    ]

    for name, user, vehicle in tests:

        result = calculate_probability(
            user_arrival_at=user,
            vehicle_arrival_at=vehicle
        )

        print(
            name,
            "| 여유시간:", result["margin"],
            "| 확률:",
            round(result["probability_percent"], 2),
            "%"
        )

    # 정규분포 계산 검증
    for margin, expected in [
        (0, 50),
        (75, 84.1345),
        (-75, 15.8655)
    ]:

        result = calculate_probability(
            user_arrival_at=180,
            vehicle_arrival_at=180 + 20 + margin
        )

        assert abs(
            result["probability_percent"] - expected
        ) < 0.01

    print("확률 계산 검증: True")
