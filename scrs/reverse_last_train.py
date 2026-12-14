
import heapq
import pandas as pd
import networkx as nx
import time

from collections import defaultdict

from build_subway_graph import add_subway_graph
from last_train_routing import load_schedule
from subway_schedule import seconds_to_time

from mobility_profile import (
    MobilityProfile,
    calculate_edge_time
)


class ReverseLastTrainRouter:

    def __init__(self, lines=(2, 5, 7, 8)):

        self.lines = set(lines)

        self.G = nx.MultiDiGraph()
        add_subway_graph(self.G)

        self.stations = set()
        self.reverse_transfers = defaultdict(list)
        self.trip_cache = {}

        self.build_transfer_network()

    # 물리적 역사 및 환승 관계 구성
    def build_transfer_network(self):

        for node, data in self.G.nodes(data=True):

            if data.get("node_type") != "subway_stop":
                continue

            line = int(data["line"])

            if line not in self.lines:
                continue

            station = (line, data["name"])

            self.stations.add(station)

        for u, v, data in self.G.edges(data=True):

            if data.get("edge_type") != "transfer":
                continue

            start = self.G.nodes[u]
            end = self.G.nodes[v]

            a = (int(start["line"]), start["name"])
            b = (int(end["line"]), end["name"])

            if a not in self.stations:
                continue

            if b not in self.stations:
                continue

            # 역방향 탐색을 위해 도착역 기준 저장
            self.reverse_transfers[b].append((a, data))

        print("탐색 대상 호선:", sorted(self.lines))
        print("탐색 대상 역사:", len(self.stations))

    # 요일별 열차 운행 일정 로딩
    def load_trips(self, day_type):

        if day_type in self.trip_cache:
            return self.trip_cache[day_type]

        trips = []

        for line in sorted(self.lines):

            df = load_schedule(line)

            df = df[
                df["request_day_type"] == str(day_type)
            ]

            for train_no, group in df.groupby("TRAIN_NO"):

                group = group.sort_values("event_seq")

                events = []

                for row in group.itertuples(index=False):

                    events.append({
                        "station": (
                            line,
                            row.graph_station_name
                        ),
                        "arrival": row.arrival_sec,
                        "departure": row.departure_sec
                    })

                trips.append({
                    "line": line,
                    "train_no": train_no,
                    "destination": group.iloc[0]["SUBWAYENAME"],
                    "events": events
                })

        self.trip_cache[day_type] = trips

        print("요일 유형:", day_type)
        print("탐색 대상 열차:", len(trips))

        return trips

    # 역별 최신 이용 가능시각 갱신
    @staticmethod
    def update_label(labels, station, ready, path):

        previous = labels.get(station)

        if previous is None or ready > previous[0]:

            labels[station] = (ready, path)

            return True

        return False

    # 환승 가능시각 역방향 전파
    def propagate_transfers(self, labels, profile):

        queue = [
            (-ready, station)
            for station, (ready, path) in labels.items()
        ]

        heapq.heapify(queue)

        while queue:

            negative_time, station = heapq.heappop(queue)
            ready = -negative_time

            if ready != labels[station][0]:
                continue

            current_path = labels[station][1]

            for previous, edge in self.reverse_transfers[station]:

                duration = calculate_edge_time(
                    edge,
                    profile
                )

                previous_ready = ready - duration

                transfer = {
                    "type": "transfer",
                    "from": previous,
                    "to": station,
                    "duration": duration
                }

                path = (transfer,) + current_path

                updated = self.update_label(
                    labels,
                    previous,
                    previous_ready,
                    path
                )

                if updated:

                    heapq.heappush(
                        queue,
                        (-previous_ready, previous)
                    )

        return labels


    def scan_labels(
        self,
        initial_labels,
        profile,
        day_type=1,
        max_boardings=4,
        require_ride=False
    ):

        trips = self.load_trips(day_type)

        labels = self.propagate_transfers(
            initial_labels.copy(),
            profile
        )

        ride_labels = {}

        boarding_time = (
            profile.boarding_buffer
            + profile.boarding_time
        )

        for round_no in range(1, max_boardings + 1):

            previous_labels = labels.copy()
            next_labels = labels.copy()

            update_count = 0

            for trip in trips:

                exit_choice = None

                for event in reversed(trip["events"]):

                    station = event["station"]
                    departure = event["departure"]
                    arrival = event["arrival"]

                    if (
                        exit_choice is not None
                        and pd.notna(departure)
                    ):

                        exit_event, exit_path = exit_choice

                        if departure < exit_event["arrival"]:

                            ready = departure - boarding_time

                            ride = {
                                "type": "ride",
                                "line": trip["line"],
                                "train_no": trip["train_no"],
                                "destination": trip["destination"],
                                "from": station,
                                "to": exit_event["station"],
                                "departure": departure,
                                "arrival": exit_event["arrival"]
                            }

                            path = (ride,) + exit_path

                            if self.update_label(
                                next_labels,
                                station,
                                ready,
                                path
                            ):

                                update_count += 1

                            if require_ride:

                                self.update_label(
                                    ride_labels,
                                    station,
                                    ready,
                                    path
                                )

                    target = previous_labels.get(station)

                    if (
                        target is not None
                        and pd.notna(arrival)
                        and arrival + profile.alighting_time
                        <= target[0]
                    ):

                        exit_choice = (
                            event,
                            target[1]
                        )

            labels = self.propagate_transfers(
                next_labels,
                profile
            )

            print(
                f"라운드 {round_no}",
                "| 갱신 횟수:", update_count,
                "| 도달 가능 역사:", len(labels)
            )

            if update_count == 0:
                break

        if require_ride:

            return self.propagate_transfers(
                ride_labels,
                profile
            )

        return labels


    # 출발역과 목적지역만 지정하는 막차 탐색
    def search(
        self,
        start,
        end,
        profile,
        day_type=1,
        max_boardings=4,
        arrival_deadline=None,
        return_labels=False
    ):

        if start == end:
            raise ValueError("출발역과 목적지역이 같습니다.")

        start_stations = [
            station for station in self.stations
            if station[1] == start
        ]

        end_stations = [
            station for station in self.stations
            if station[1] == end
        ]

        if not end_stations:
            return None

        if not start_stations and not return_labels:
            return None

        trips = self.load_trips(day_type)

        # 도착 제한시간을 따로 지정하지 않으면
        # 해당 운행일의 마지막 도착시간까지 허용
        if arrival_deadline is None:

            arrival_deadline = max(
                event["arrival"]
                for trip in trips
                for event in trip["events"]
                if pd.notna(event["arrival"])
            ) + profile.alighting_time

        # station: (최종 승강장 이용 가능시각, 경로)
        initial_labels = {
            station: (arrival_deadline, ())
            for station in end_stations
        }

        labels = self.scan_labels(
            initial_labels=initial_labels,
            profile=profile,
            day_type=day_type,
            max_boardings=max_boardings
        )

        boarding_time = (
            profile.boarding_buffer
            + profile.boarding_time
        )

        # 라운드마다 열차 탑승을 1회씩 추가 허용
        for round_no in range(1, max_boardings + 1):

            previous_labels = labels.copy()
            next_labels = labels.copy()

            update_count = 0

            for trip in trips:

                exit_choice = None

                # 한 열차의 운행 순서를 역방향으로 확인
                for event in reversed(trip["events"]):

                    station = event["station"]
                    departure = event["departure"]
                    arrival = event["arrival"]

                    # 이후 역사에서 하차할 수 있다면
                    # 현재 역사에서 승차하는 경로 생성
                    if (
                        exit_choice is not None
                        and pd.notna(departure)
                    ):

                        exit_event, exit_path = exit_choice

                        if departure < exit_event["arrival"]:

                            ready = departure - boarding_time

                            ride = {
                                "type": "ride",
                                "line": trip["line"],
                                "train_no": trip["train_no"],
                                "destination": trip["destination"],
                                "from": station,
                                "to": exit_event["station"],
                                "departure": departure,
                                "arrival": exit_event["arrival"]
                            }

                            path = (ride,) + exit_path

                            updated = self.update_label(
                                next_labels,
                                station,
                                ready,
                                path
                            )

                            if updated:
                                update_count += 1

                    # 이전 라운드의 결과를 이용해
                    # 현재 역사에서 하차 가능한지 확인
                    target = previous_labels.get(station)

                    if target is not None and pd.notna(arrival):

                        if (
                            arrival + profile.alighting_time
                            <= target[0]
                        ):

                            exit_choice = (
                                event,
                                target[1]
                            )

            labels = self.propagate_transfers(
                next_labels,
                profile
            )

            print(
                f"라운드 {round_no}",
                "| 갱신 횟수:", update_count,
                "| 도달 가능 역사:", len(labels)
            )

            if update_count == 0:
                break

        if return_labels:
            return labels
        
        # 출발역의 모든 호선 중 가장 늦은 출발 선택
        candidates = [
            labels[station]
            for station in start_stations
            if station in labels
            and any(
                leg["type"] == "ride"
                for leg in labels[station][1]
            )
        ]

        if not candidates:

            print("이용 가능한 막차 경로가 없습니다.")

            return None

        latest_ready, path = max(
            candidates,
            key=lambda candidate: candidate[0]
        )

        rides = [
            leg for leg in path
            if leg["type"] == "ride"
        ]

        return {
            "start": start,
            "end": end,
            "latest_ready": latest_ready,
            "departure": rides[0]["departure"],
            "arrival": rides[-1]["arrival"],
            "boardings": len(rides),
            "path": path
        }


def print_result(result):

    if result is None:
        return

    print("\n===== 자동 막차 탐색 결과 =====")
    print(result["start"], "->", result["end"])

    print(
        "최초 승강장 도착 기준시각:",
        seconds_to_time(result["latest_ready"])
    )

    print("열차 탑승 횟수:", result["boardings"])

    for leg in result["path"]:

        if leg["type"] == "ride":

            print(
                f"\n[{leg['line']}호선]"
            )

            print("열차번호:", leg["train_no"])
            print("종착역:", leg["destination"])

            print(
                leg["from"][1],
                "출발:",
                seconds_to_time(leg["departure"])
            )

            print(
                leg["to"][1],
                "도착:",
                seconds_to_time(leg["arrival"])
            )

        elif leg["type"] == "transfer":

            print("\n[환승]")

            print(
                f"{leg['from'][0]}호선",
                leg["from"][1],
                "->",
                f"{leg['to'][0]}호선",
                leg["to"][1]
            )

            print(
                "환승 이동시간:",
                round(leg["duration"], 1),
                "초"
            )

    print(
        "\n전체 소요시간:",
        round(
            (result["arrival"] - result["departure"]) / 60,
            2
        ),
        "분"
    )


if __name__ == "__main__":

    profile = MobilityProfile(
        walk_speed=1.3,
        alighting_time=10,
        transfer_time=180,
        boarding_buffer=20
    )

    router = ReverseLastTrainRouter(
    lines=range(1, 9)
    )

    tests = [
    ("광화문", "하남시청"),
    ("강동", "하남검단산"),
    ("건대입구", "하남시청"),
    ("잠실", "하남시청"),
    ("신림", "하남시청"),

    # 신규 호선 검증
    ("종각", "하남시청"),     # 1호선
    ("양재", "하남시청"),     # 3호선
    ("혜화", "하남시청"),     # 4호선
    ("구산", "하남시청"),     # 6호선 순환

    # 반대 방향 검증
    ("하남시청", "신림"),
    ("마천", "하남검단산")
    ]

    for start, end in tests:
        print(f"\n{'=' * 45}")
        print(f"{start} -> {end}")

        started = time.perf_counter()

        result = router.search(
            start=start,
            end=end,
            profile=profile,
            day_type=1,
            max_boardings=4
        )

        elapsed = time.perf_counter() - started

        print_result(result)

        print(
            "탐색 소요시간:",
            round(elapsed, 4),
            "초"
        )