
import time
from trip_manager import TripManager

from build_graph import build_walk_graph
from build_bus_graph import add_bus_graph
from build_subway_graph import add_subway_graph

from connect_graph import (
    build_walk_tree,
    connect_transport_nodes
)

from mobility_profile import MobilityProfile
from realtime_manager import RealtimeManager
from route_manager import RouteManager

from visualize import draw_integrated_route


def main():

    # 1. 정적 그래프 생성
    build_start = time.perf_counter()

    G = build_walk_graph()

    add_bus_graph(G)
    add_subway_graph(G)

    tree, walk_nodes = build_walk_tree(G)

    connect_transport_nodes(
        G,
        tree,
        walk_nodes
    )

    print(
        "\n그래프 구성 시간:",
        round(time.perf_counter() - build_start, 2),
        "초"
    )

    # 2. 관리자 초기화
    realtime_manager = RealtimeManager(
        cache_ttl=30
    )

    route_manager = RouteManager(
        G,
        tree,
        walk_nodes,
        realtime_manager
    )

    # 3. 사용자 설정
    profile = MobilityProfile(
        walk_speed=1.3,
        bus_wait_time=300,
        subway_wait_time=180,
        boarding_time=0,
        alighting_time=10,
        transfer_time=180,
        boarding_buffer=20
    )

    trip_manager = TripManager(
        G,
        profile,
        realtime_manager
    )

    try:
        trip_manager.load()

    except (ValueError, OSError, KeyError) as e:
        print("이동 세션 복원 실패:", e)

    # 4. 출발지 및 목적지
    start_coord = (126.912234, 37.614271)
    end_coord = (126.952800, 37.496923)

    while True:

        print("\n===== 경로 검색 =====")

        result = route_manager.search(
            start_coord,
            end_coord,
            profile,
            refresh=True
        )

        routes = result["routes"]

        print("\n===== 추천 경로 목록 =====")

        for i, route in enumerate(routes, 1):

            modes = ", ".join(
                route["transport_modes"]
            ) or "도보"

            print(f"\n[{i}번 경로]")
            print("탐색 유형:", route["name"])
            print("이용 교통수단:", modes)

            print(
                "정적 예상시간:",
                round(route["static_time"] / 60, 2),
                "분"
            )

            print(
                "보정 예상시간:",
                round(route["estimated_time"] / 60, 2),
                "분"
            )

            print("승차 횟수:", route["board_count"])
            print("환승 횟수:", route["transfer_count"])
            print("실시간 반영:", route["realtime_count"])
            print("기본 대기시간 적용:", route["fallback_count"])

        best = result["best_route"]

        if best is not None:

            print("\n===== 최종 추천 경로 =====")

            print("경로 유형:", best["name"])

            print(
                "예상 소요시간:",
                round(best["estimated_time"] / 60, 2),
                "분"
            )

            draw_integrated_route(
                G,
                best["path"],
                best["path_edges"],
                best["estimated_time"]
            )

        else:

            print("탐색 가능한 경로가 없습니다.")

        print(
            "\n전체 탐색 시간:",
            round(result["search_time"], 2),
            "초"
        )

        print(
            "API 사용 현황:",
            realtime_manager.get_stats()
        )

        
        while True:

            print("\n===== 이동 관리 메뉴 =====")
            print("Enter : 새로운 경로 검색")
            print("t : 추천 경로로 이동 시작")
            print("s : 현재 이동 상태 확인")
            print("n : 현재 이동 구간 완료")
            print("r : 남은 경로 실시간 갱신")
            print("c : 이동 세션 삭제")
            print("q : 프로그램 종료")
            print("p : 다음 승차 및 환승 확률 예측")
            print("j : 다음 승차 직전으로 이동 (테스트)")

            command = input("> ").strip().lower()

            if command == "q":
                return

            elif command == "":
                break

            elif command == "t":

                if not result["routes"]:
                    print("시작할 경로가 없습니다.")
                    continue

                if (
                    trip_manager.session is not None
                    and not trip_manager.is_completed()
                ):

                    print("이미 이동 중인 세션이 있습니다.")
                    print("기존 세션을 종료한 뒤 시작하세요.")
                    continue

                status = trip_manager.start(result)

                print(status)

            elif command == "c":

                trip_manager.clear()
                print("이동 세션 삭제 완료")

            elif command in ["s", "n", "r", "p", "j"]:

                if trip_manager.session is None:

                    print("먼저 이동을 시작하세요.")
                    continue

                if command == "s":

                    print(trip_manager.get_status())

                elif command == "n":

                    status = trip_manager.advance()

                    print(status)

                elif command == "r":

                    remaining = trip_manager.refresh(
                        force=True
                    )

                    print(
                        "남은 예상 소요시간:",
                        round(
                            remaining["remaining_time"] / 60,
                            2
                        ),
                        "분"
                    )

                    print(
                        "다음 승차:",
                        remaining["status"]["next_board"]
                    )
                

                elif command == "p":

                    prediction = trip_manager.predict_transfer(
                        force=True
                    )

                    print("\n===== 환승 가능성 예측 =====")

                    print(
                        "예측 유형:",
                        "환승"
                        if prediction["is_transfer"]
                        else "최초 승차"
                    )

                    print("상태:", prediction["status"])
                    print(prediction["message"])

                    if "station_name" in prediction:

                        print(
                            "다음 승차 위치:",
                            prediction["station_name"]
                        )

                        print(
                            "사용자 도착 예정:",
                            round(
                                prediction["ready_seconds"]
                            ),
                            "초 후"
                        )

                    for i, vehicle in enumerate(
                        prediction["vehicles"], 1
                    ):

                        print(f"\n[{i}번째 차량]")

                        print("도착정보:", vehicle["message"])

                        print(
                            "남은 도착시간:",
                            round(vehicle["remaining_seconds"]),
                            "초"
                        )

                        print(
                            "예상 여유시간:",
                            round(vehicle["margin"], 1),
                            "초"
                        )

                        print(
                            "모델상 성공 확률:",
                            round(
                                vehicle["probability_percent"],
                                1
                            ),
                            "%"
                        )

                        print(
                            "안내:",
                            vehicle["recommendation"]
                        )

                    print("\n※ 초기 가정 모델 기반 추정치")


                elif command == "j":

                    status = (
                        trip_manager
                        .simulate_to_next_boarding()
                    )

                    if status is None:
                        print("남은 승차 일정이 없습니다.")

                    else:
                        print("테스트 이동 완료")
                        print(status)




if __name__ == "__main__":
    main()
