"""공통 계산 및 UI 보조 함수 모음."""
from __future__ import annotations

from pathlib import Path
import hashlib
import math
import time
import pandas as pd
import streamlit as st


def read_csv_safely(path: Path) -> pd.DataFrame:
    """CSV 파일을 지원 인코딩 순서대로 읽어 DataFrame으로 반환합니다."""
    if not path.exists():
        raise FileNotFoundError(f"데이터 파일을 찾을 수 없습니다: {path}")
    last_error = None
    for encoding in ("utf-8-sig", "cp949", "euc-kr", "utf-8"):
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError(f"CSV 인코딩을 확인할 수 없습니다: {path}") from last_error

def calculate_distance(lat1, lon1, lat2, lon2) -> float:
    """두 좌표 사이의 직선거리(m)."""
    earth_radius = 6_371_000
    lat1, lon1, lat2, lon2 = map(math.radians, map(float, (lat1, lon1, lat2, lon2)))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return earth_radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def format_distance(distance) -> str:
    """거리(m)를 m 또는 km 문자열로 표시합니다."""
    if pd.isna(distance):
        return "거리 확인 불가"
    return f"{distance / 1000:.2f}km" if distance >= 1000 else f"{distance:.0f}m"

def get_stop_name(row) -> str:
    """정류장 행에서 사용 가능한 표시 이름을 반환합니다."""
    for column in ("정류소명_정류장", "정류소명_노선", "표시정류장명"):
        if column in row.index and pd.notna(row[column]) and str(row[column]).strip():
            return str(row[column]).strip()
    return "이름 없는 정류장"

def get_sample_congestion(route_name: str) -> dict:
    """노선명 기반의 반복 가능한 테스트 혼잡도 정보를 반환합니다."""
    levels = [
        {"name": "여유", "color": "#16A34A", "description": "좌석 또는 이동 공간에 여유가 있는 것으로 가정합니다."},
        {"name": "보통", "color": "#CA8A04", "description": "일반적인 이용 혼잡도로 가정합니다."},
        {"name": "혼잡", "color": "#EA580C", "description": "차량 내부가 혼잡할 수 있는 상황으로 가정합니다."},
        {"name": "매우 혼잡", "color": "#DC2626", "description": "탑승 공간이 부족할 수 있는 상황으로 가정합니다."},
    ]
    seed = int(hashlib.md5(route_name.encode("utf-8")).hexdigest()[:8], 16)
    return levels[seed % len(levels)]

def initialize_arrival(route_name: str, stop_id: str) -> str:
    """버스 노선·정류장 조합의 세션 도착 카운트다운 키를 생성합니다."""
    key = f"arrival_{route_name}_{stop_id}"
    if key not in st.session_state:
        seed = int(hashlib.md5(key.encode("utf-8")).hexdigest()[:8], 16)
        st.session_state[key] = time.time() + 180 + (seed % 720)
    return key

def initialize_subway_arrival(station_name: str, line_name: str, direction: str) -> str:
    """역·호선·방면별 테스트 열차 도착 카운트다운을 생성합니다."""
    key = f"subway_arrival_{station_name}_{line_name}_{direction}"
    if key not in st.session_state:
        seed_text = f"{station_name}_{line_name}_{direction}"
        seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
        st.session_state[key] = time.time() + 60 + (seed % 480)
    return key

def get_subway_congestion(station_name: str, line_name: str) -> dict:
    """역·호선 조합으로 고정된 객실 혼잡도 시뮬레이션 값을 만듭니다."""
    seed_text = f"{station_name}_{line_name}_congestion"
    seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    car_values = [((seed >> (i * 3)) % 71) + 20 for i in range(6)]

    def level(value):
        if value < 40:
            return {"name": "여유", "color": "#16A34A", "description": "비교적 여유로운 상태"}
        if value < 60:
            return {"name": "보통", "color": "#CA8A04", "description": "일반적인 이용 상태"}
        if value < 80:
            return {"name": "혼잡", "color": "#EA580C", "description": "승객이 많을 수 있는 상태"}
        return {"name": "매우 혼잡", "color": "#DC2626", "description": "객실 내 이동이 불편할 수 있는 상태"}

    average = round(sum(car_values) / len(car_values))
    return {"average": average, "overall": level(average), "cars": [(value, level(value)) for value in car_values]}

def estimate_walk_minutes(distance_m: float, speed_m_per_min: int = 60) -> int:
    """직선거리를 기준으로 단순 도보 예상 분을 계산합니다."""
    return max(1, math.ceil(float(distance_m) / speed_m_per_min))

def estimate_transport_minutes(distance_m: float, transport_mode: str) -> int:
    """직선거리를 교통수단별 가정 평균 속도로 나눈 예상 이동시간(분)을 반환합니다.

    버스는 시속 15km, 지하철은 시속 30km를 프로토타입 계산값으로 사용합니다.
    실제 노선 경로·정차·대기·환승 시간은 반영하지 않습니다.
    """
    speed_km_per_hour = {"버스": 15, "지하철": 30}
    if transport_mode not in speed_km_per_hour:
        raise ValueError(f"지원하지 않는 교통수단입니다: {transport_mode}")
    speed_m_per_min = speed_km_per_hour[transport_mode] * 1000 / 60
    return max(1, math.ceil(float(distance_m) / speed_m_per_min))

def format_remaining(seconds: int) -> str:
    """초 단위 시간을 분·초 문자열로 변환합니다."""
    return f"{seconds // 60}분 {seconds % 60}초"

def nearest_item(origin_lat, origin_lon, candidates, lat_col, lon_col):
    """기준 좌표에서 가장 가까운 후보 행과 거리를 반환합니다."""
    if candidates.empty:
        return None, None
    work = candidates.copy()
    work["거리(m)"] = work.apply(
        lambda row: calculate_distance(origin_lat, origin_lon, row[lat_col], row[lon_col]), axis=1
    )
    result = work.sort_values("거리(m)").iloc[0]
    return result, float(result["거리(m)"])
