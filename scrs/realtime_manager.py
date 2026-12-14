
import time
import re
import math
import pandas as pd

from datetime import timezone, timedelta

from collect_bus import get_bus_arrival
from collect_subway import get_subway_arrival


KST = timezone(timedelta(hours=9))
SUBWAY_API_NAMES = {
    "이수": "총신대입구(이수)",
    "총신대입구": "총신대입구(이수)"
}

# 버스 도착 메시지를 초 단위로 변환
def parse_bus_arrival(message):

    message = str(message).replace(" ", "")

    match = re.search(
        r"(?:(\d+)분)?(?:(\d+)초)?후",
        message
    )

    if match and any(match.groups()):

        minutes = int(match.group(1) or 0)
        seconds = int(match.group(2) or 0)

        return minutes * 60 + seconds

    # 출발대기, 곧 도착, 운행종료 등은
    # 정확한 시간을 알 수 없으므로 None
    return None


# 지하철 API 정보 생성시각 변환
def parse_timestamp(value):

    try:
        dt = pd.to_datetime(value)

        if pd.isna(dt):
            return None

        if dt.tzinfo is None:
            dt = dt.tz_localize(KST)

        return dt.timestamp()

    except (ValueError, TypeError, OverflowError):
        return None


# 숫자형 도착시간 검증
def parse_seconds(value):

    try:
        seconds = float(value)

        if math.isfinite(seconds) and seconds > 0:
            return seconds

    except (ValueError, TypeError):
        pass

    return None


class RealtimeManager:

    def __init__(
        self,
        cache_ttl=30,
        max_subway_age=180
    ):

        self.cache_ttl = cache_ttl
        self.max_subway_age = max_subway_age

        self.cache = {}

        self.api_calls = 0
        self.cache_hits = 0


    # 캐시 확인 및 API 호출
    def _load(self, key, fetch, force=False):

        now = time.monotonic()

        cached = self.cache.get(key)

        if not force and cached is not None:

            age = now - cached["cached_at"]

            if age < self.cache_ttl:

                self.cache_hits += 1
                print("[CACHE HIT]", key)

                return cached["result"]

        self.api_calls += 1

        print("[API CALL]", key)

        try:

            result = fetch()

        except Exception as e:

            # 오류 응답은 정상 데이터로 캐싱하지 않음
            return {
                "status": "error",
                "error": type(e).__name__,
                "arrivals": []
            }

        self.cache[key] = {
            "cached_at": time.monotonic(),
            "result": result
        }

        return result


    # 버스 실시간 도착정보 조회
    def get_bus(
        self,
        route_id,
        station_id,
        station_order,
        force=False
    ):

        route_id = str(route_id)
        station_id = str(station_id)
        station_order = int(station_order)

        key = (
            "bus",
            route_id,
            station_id,
            station_order
        )

        def fetch():

            df = get_bus_arrival(
                route_id,
                station_id,
                station_order
            )

            fetched_at = time.time()
            arrivals = []

            if df is None or df.empty:
                return {
                    "status": "unknown",
                    "arrivals": []
                }

            for row in df.to_dict("records"):

                message = row.get("arrival_message")

                seconds = parse_bus_arrival(message)

                arrival_at = (
                    fetched_at + seconds
                    if seconds is not None
                    else None
                )

                arrivals.append({
                    "mode": "bus",
                    "route_id": route_id,
                    "route_name": row.get("route_name"),
                    "station_id": station_id,
                    "station_order": station_order,
                    "station_name": row.get("station_name"),
                    "arrival_order": row.get("arrival_order"),
                    "arrival_at": arrival_at,
                    "message": message,
                    "crowd": row.get("crowd"),
                    "bus_type": row.get("bus_type"),
                    "updated_at": fetched_at,
                    "time_source": "realtime_message"
                })

            return {
                "status": "ok" if any(
                    a["arrival_at"] is not None
                    for a in arrivals
                ) else "unknown",
                "arrivals": arrivals
            }

        return self._load(key, fetch, force)


    # 지하철 실시간 도착정보 조회
    def get_subway(
        self,
        station,
        line=None,
        direction=None,
        force=False
    ):

        station = str(station).strip()
        station = SUBWAY_API_NAMES.get(station, station)

        # 한 역의 모든 호선을 캐싱
        key = ("subway", station)

        def fetch():

            df = get_subway_arrival(station)

            fetched_at = time.time()
            arrivals = []

            if df is None or df.empty:
                return {
                    "status": "unknown",
                    "arrivals": []
                }

            for row in df.to_dict("records"):

                seconds = parse_seconds(
                    row.get("barvlDt")
                )

                generated_at = parse_timestamp(
                    row.get("recptnDt")
                )

                arrival_at = None

                # 오래된 도착정보 및 불명확한 값 제외
                if (
                    generated_at is not None
                    and seconds is not None
                ):

                    age = fetched_at - generated_at

                    if (
                        -5 <= age <= self.max_subway_age
                        and generated_at + seconds > fetched_at
                    ):

                        arrival_at = generated_at + seconds

                arrivals.append({
                    "mode": "subway",
                    "subway_id": str(row.get("subwayId")),
                    "station_id": row.get("statnId"),
                    "station_name": row.get("statnNm"),
                    "direction": row.get("updnLine"),
                    "train_line_name": row.get("trainLineNm"),
                    "destination": row.get("bstatnNm"),
                    "train_type": row.get("btrainSttus"),
                    "arrival_at": arrival_at,
                    "message": row.get("arvlMsg2"),
                    "updated_at": generated_at,
                    "time_source": "realtime_api"
                })

            return {
                "status": "ok" if any(
                    a["arrival_at"] is not None
                    for a in arrivals
                ) else "unknown",
                "arrivals": arrivals
            }

        result = self._load(key, fetch, force)

        if result["status"] == "error":
            return result

        arrivals = result["arrivals"]

        # 1~8호선 호선별 필터링
        if line is not None:

            subway_id = str(1000 + int(line))

            arrivals = [
                a for a in arrivals
                if a["subway_id"] == subway_id
            ]

        # 상행, 하행, 내선, 외선 필터링
        if direction is not None:

            arrivals = [
                a for a in arrivals
                if a["direction"] == direction
            ]

        return {
            "status": "ok" if any(
                a["arrival_at"] is not None
                for a in arrivals
            ) else "unknown",
            "arrivals": arrivals
        }


    # 현재 시점 기준 남은 도착시간
    def remaining_seconds(self, arrival):

        arrival_at = arrival.get("arrival_at")

        if arrival_at is None:
            return None

        remaining = arrival_at - time.time()

        if remaining < 0:
            return None

        return remaining


    # 사용자가 탑승 가능한 첫 번째 차량 검색
    def find_next_vehicle(
        self,
        arrivals,
        ready_at,
        buffer_time=20
    ):

        candidates = [
            arrival
            for arrival in arrivals
            if arrival.get("arrival_at") is not None
            and arrival["arrival_at"] >= max(
                time.time(),
                ready_at + buffer_time
            )
        ]

        if not candidates:
            return None

        return min(
            candidates,
            key=lambda a: a["arrival_at"]
        )


    # 캐시 초기화
    def clear_cache(self):

        self.cache.clear()


    # 캐시 사용 현황
    def get_stats(self):

        return {
            "api_calls": self.api_calls,
            "cache_hits": self.cache_hits,
            "cached_items": len(self.cache)
        }



if __name__ == "__main__":

    manager = RealtimeManager(
        cache_ttl=30
    )

    print("\n===== 버스 실시간 조회 =====")

    bus_result = manager.get_bus(
        route_id="100100118",
        station_id="111000299",
        station_order=1
    )

    print("조회 상태:", bus_result["status"])

    for arrival in bus_result["arrivals"]:

        print(
            "버스:", arrival["route_name"],
            "| 정류장:", arrival["station_name"],
            "| 도착정보:", arrival["message"],
            "| 남은 시간:",
            manager.remaining_seconds(arrival)
        )


    print("\n===== 지하철 실시간 조회 =====")

    subway_result = manager.get_subway(
        station="구산",
        line=6
    )

    print("조회 상태:", subway_result["status"])

    for arrival in subway_result["arrivals"]:

        print(
            "역:", arrival["station_name"],
            "| 방향:", arrival["direction"],
            "| 종착역:", arrival["destination"],
            "| 도착정보:", arrival["message"],
            "| 남은 시간:",
            manager.remaining_seconds(arrival)
        )


    print("\n===== 캐싱 테스트 =====")

    # 동일 정류장 재조회
    manager.get_bus(
        "100100118",
        "111000299",
        1
    )

    manager.get_subway("구산", line=6)

    print(manager.get_stats())


    print("\n===== 강제 새로고침 테스트 =====")

    manager.get_subway(
        "구산",
        line=6,
        force=True
    )

    print(manager.get_stats())

    print("\n===== 버스 중간 정류장 조회 =====")

    result = manager.get_bus(
        route_id="100100118",
        station_id="111000081",
        station_order=17
    )

    print("조회 상태:", result["status"])

    for arrival in result["arrivals"]:
        print(
            arrival["message"],
            manager.remaining_seconds(arrival)
        )

    print("\n===== 이수역 역명 테스트 =====")

    for name in ["이수", "총신대입구", "총신대입구(이수)"]:

        result = manager.get_subway(
            station=name,
            line=7,
            force=True
        )

        print(
            "조회 역명:", name,
            "| 상태:", result["status"],
            "| 열차 수:", len(result["arrivals"])
        )

        for arrival in result["arrivals"]:
            print(
                arrival["train_line_name"],
                arrival["message"]
            )