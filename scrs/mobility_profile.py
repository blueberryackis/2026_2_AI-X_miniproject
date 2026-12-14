from dataclasses import dataclass


@dataclass
class MobilityProfile:

    # 보행 속도 (m/s)
    walk_speed: float = 1.3

    # 교통수단별 대기시간 (초)
    bus_wait_time: float = 300
    subway_wait_time: float = 180

    # 승하차 소요시간 (초)
    boarding_time: float = 0
    alighting_time: float = 10

    # 기본 보행속도 기준 환승시간 (초)
    transfer_time: float = 180

    # 승차 준비 여유시간 (초)
    boarding_buffer: float = 20

    def __post_init__(self):

        if self.walk_speed <= 0:
            raise ValueError("보행속도는 양수여야 합니다.")

        if any(t < 0 for t in [
            self.bus_wait_time,
            self.subway_wait_time,
            self.boarding_time,
            self.alighting_time,
            self.transfer_time,
            self.boarding_buffer
        ]):
            raise ValueError("시간은 음수일 수 없습니다.")


REFERENCE_WALK_SPEED = 1.3


def calculate_edge_time(data, profile):

    mode = data.get("mode")
    edge_type = data.get("edge_type")

    # 승차
    if edge_type == "board":

        if mode == "bus":
            wait_time = profile.bus_wait_time

        elif mode == "subway":
            wait_time = profile.subway_wait_time

        else:
            wait_time = data["travel_time"]

        return wait_time + profile.boarding_time

    # 하차
    if edge_type == "alight":
        return profile.alighting_time

    # 지하철 내부 환승
    if edge_type == "transfer":

        # 실제 환승 보행거리가 확보된 경우
        walk_length = data.get("walk_length")

        if walk_length is not None:
            return walk_length / profile.walk_speed

        # 거리 정보가 없는 경우 기본 시간 보정
        return (
            profile.transfer_time
            * REFERENCE_WALK_SPEED
            / profile.walk_speed
        )

    # 도보 및 교통수단 연결 구간
    if mode == "walk" or edge_type == "access":
        return data["length"] / profile.walk_speed

    # 버스 및 지하철 이동
    return data["travel_time"]


# MultiDiGraph용 사용자별 가중치 함수
def make_weight_function(profile):

    def weight(u, v, edges):

        return min(
            calculate_edge_time(data, profile)
            for data in edges.values()
        )

    return weight