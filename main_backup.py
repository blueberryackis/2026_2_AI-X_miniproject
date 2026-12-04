from pathlib import Path
import hashlib
import math
import time
import html

import pandas as pd
import streamlit as st
import folium
from streamlit_folium import st_folium
from streamlit_geolocation import streamlit_geolocation
from streamlit_autorefresh import st_autorefresh


# ============================================================
# 1. 앱 설정 및 데이터 경로
# ============================================================
BASE_DIR = Path(__file__).resolve().parent
BUS_DATA_FILE = BASE_DIR / "data" / "prototype" / "prototype_bus_data.csv"
SUBWAY_DATA_FILE = BASE_DIR / "data" / "prototype" / "prototype_subway_data.csv"

st.set_page_config(
    page_title="나도좀타자! | 스마트 대중교통 안내",
    page_icon="🚌",
    layout="wide",
)

st.title("🚌 나도좀타자!")
st.subheader("GPS 기반 스마트 대중교통 안내 앱")
st.write("버스와 지하철 정보를 한곳에서 확인하고, 주변 정류장·역 및 환승 연계 정보를 살펴보세요.")


# ============================================================
# 2. 공통 함수
# ============================================================
def read_csv_safely(path: Path) -> pd.DataFrame:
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
    if pd.isna(distance):
        return "거리 확인 불가"
    return f"{distance / 1000:.2f}km" if distance >= 1000 else f"{distance:.0f}m"


def get_stop_name(row) -> str:
    for column in ("정류소명_정류장", "정류소명_노선", "표시정류장명"):
        if column in row.index and pd.notna(row[column]) and str(row[column]).strip():
            return str(row[column]).strip()
    return "이름 없는 정류장"


def get_sample_congestion(route_name: str) -> dict:
    levels = [
        {"name": "여유", "color": "#16A34A", "description": "좌석 또는 이동 공간에 여유가 있는 것으로 가정합니다."},
        {"name": "보통", "color": "#CA8A04", "description": "일반적인 이용 혼잡도로 가정합니다."},
        {"name": "혼잡", "color": "#EA580C", "description": "차량 내부가 혼잡할 수 있는 상황으로 가정합니다."},
        {"name": "매우 혼잡", "color": "#DC2626", "description": "탑승 공간이 부족할 수 있는 상황으로 가정합니다."},
    ]
    seed = int(hashlib.md5(route_name.encode("utf-8")).hexdigest()[:8], 16)
    return levels[seed % len(levels)]


def initialize_arrival(route_name: str, stop_id: str) -> str:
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
    return max(1, math.ceil(float(distance_m) / speed_m_per_min))


def format_remaining(seconds: int) -> str:
    return f"{seconds // 60}분 {seconds % 60}초"


def nearest_item(origin_lat, origin_lon, candidates, lat_col, lon_col):
    if candidates.empty:
        return None, None
    work = candidates.copy()
    work["거리(m)"] = work.apply(
        lambda row: calculate_distance(origin_lat, origin_lon, row[lat_col], row[lon_col]), axis=1
    )
    result = work.sort_values("거리(m)").iloc[0]
    return result, float(result["거리(m)"])


def add_bus_markers(map_obj, data):
    for _, row in data.iterrows():
        name = html.escape(str(row["표시정류장명"]))
        ars = html.escape(str(row.get("ARS_ID", "")))
        folium.Marker(
            [row["Y좌표"], row["X좌표"]],
            tooltip=f"버스 | {name}",
            popup=f"<b>{name}</b><br>정류장 번호: {ars}",
            icon=folium.Icon(color="blue", icon="bus", prefix="fa"),
        ).add_to(map_obj)


def add_subway_markers(map_obj, data):
    for _, row in data.iterrows():
        name = html.escape(str(row["역명"]))
        line = html.escape(str(row["노선명"]))
        folium.Marker(
            [row["위도"], row["경도"]],
            tooltip=f"지하철 | {name} ({line})",
            popup=f"<b>{name}</b><br>노선: {line}",
            icon=folium.Icon(color="purple", icon="subway", prefix="fa"),
        ).add_to(map_obj)


# ============================================================
# 3. 데이터 불러오기 및 정리
# ============================================================
@st.cache_data

def load_bus_data():
    data = read_csv_safely(BUS_DATA_FILE)
    required = ["노선명", "순번", "ARS_ID", "X좌표", "Y좌표"]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"버스 CSV에 필요한 컬럼이 없습니다: {missing}")

    data["노선명"] = data["노선명"].fillna("").astype(str).str.strip()
    data["ARS_ID"] = data["ARS_ID"].fillna("").astype(str).str.strip()
    for column in ("순번", "X좌표", "Y좌표"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["순번", "X좌표", "Y좌표"]).copy()
    data = data[(data["Y좌표"].between(33, 39)) & (data["X좌표"].between(124, 132))]
    return data


@st.cache_data

def load_subway_data():
    data = read_csv_safely(SUBWAY_DATA_FILE)
    required = ["노선명", "역명", "위도", "경도"]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"지하철 CSV에 필요한 컬럼이 없습니다: {missing}")

    data["노선명"] = data["노선명"].fillna("").astype(str).str.strip()
    data["역명"] = data["역명"].fillna("").astype(str).str.strip()
    for column in ("위도", "경도"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["위도", "경도"]).copy()
    data = data[data["위도"].between(33, 39) & data["경도"].between(124, 132)]
    return data


try:
    bus_df = load_bus_data()
    subway_df = load_subway_data()
except Exception as error:
    st.error(f"데이터를 불러오지 못했습니다.\n\n{error}")
    st.info("data/prototype 폴더에 버스·지하철 CSV가 있는지 확인해 주세요.")
    st.stop()

# 정류장 목록: ARS_ID를 기준으로 중복 정리
bus_stops = bus_df[bus_df["ARS_ID"].ne("") & bus_df["ARS_ID"].ne("nan")].copy()
bus_stops = bus_stops.sort_values("순번").groupby("ARS_ID", as_index=False).first()
bus_stops["표시정류장명"] = bus_stops.apply(get_stop_name, axis=1)

# 지하철역 데이터는 같은 역명이라도 노선별 행을 유지
subway_stations = subway_df.drop_duplicates(subset=["노선명", "역명", "위도", "경도"]).copy()


# ============================================================
# 4. 시작 화면: 이동수단 선택
# ============================================================
st.divider()
st.header("🚦 어떤 교통수단을 이용하시나요?")
transport_mode = st.radio(
    "이동수단 선택",
    ["버스", "지하철", "통합 보기"],
    horizontal=True,
    index=2,
    help="선택한 교통수단에 맞춰 검색·주변 정보·지도·환승 안내를 보여줍니다.",
)

mode_bus = transport_mode in ("버스", "통합 보기")
mode_subway = transport_mode in ("지하철", "통합 보기")

# 현황 요약
metric_columns = st.columns(4)
metric_columns[0].metric("버스 노선", f"{bus_df['노선명'].nunique():,}개")
metric_columns[1].metric("버스 정류장", f"{len(bus_stops):,}개")
metric_columns[2].metric("지하철 노선", f"{subway_stations['노선명'].nunique():,}개")
metric_columns[3].metric("지하철 역 데이터", f"{len(subway_stations):,}개")


# ============================================================
# 5. GPS 위치 확인
# ============================================================
st.divider()
st.header("📡 현재 위치 확인")
st.caption("주변 정류장·역과 환승 후보를 찾기 위해 브라우저 위치 권한이 필요합니다.")
try:
    location = streamlit_geolocation()
except Exception as error:
    location = None
    st.warning(f"GPS 기능을 불러오지 못했습니다: {error}")

if isinstance(location, dict):
    user_lat = location.get("latitude")
    user_lon = location.get("longitude")
    gps_accuracy = location.get("accuracy")
else:
    user_lat = user_lon = gps_accuracy = None

has_gps = user_lat is not None and user_lon is not None
if has_gps:
    user_lat, user_lon = float(user_lat), float(user_lon)
    st.success("현재 위치를 확인했습니다.")
    if gps_accuracy is not None:
        st.caption(f"GPS 정확도: 약 {float(gps_accuracy):.0f}m")
else:
    st.info("아직 GPS 위치가 확인되지 않았습니다. 위치 확인 버튼을 누르고 브라우저 권한을 허용해 주세요. 노선·역 검색은 GPS 없이도 사용할 수 있습니다.")


# ============================================================
# 6. 주변 정보 계산
# ============================================================
nearby_bus = bus_stops.copy()
nearby_subway = subway_stations.copy()
if has_gps:
    nearby_bus["거리(m)"] = nearby_bus.apply(
        lambda row: calculate_distance(user_lat, user_lon, row["Y좌표"], row["X좌표"]), axis=1
    )
    nearby_subway["거리(m)"] = nearby_subway.apply(
        lambda row: calculate_distance(user_lat, user_lon, row["위도"], row["경도"]), axis=1
    )
    nearby_bus = nearby_bus.sort_values("거리(m)").reset_index(drop=True)
    nearby_subway = nearby_subway.sort_values("거리(m)").reset_index(drop=True)


# ============================================================
# 7. 버스 화면
# ============================================================
selected_bus_stop = None
if mode_bus:
    st.divider()
    st.header("🚌 버스 안내")

    route_names = sorted(bus_df["노선명"].dropna().unique().tolist())
    search_col, select_col = st.columns([1, 2])
    with search_col:
        route_keyword = st.text_input("버스 번호 검색", placeholder="예: 202, 2212, 서초22", key="bus_route_keyword")
    filtered_routes = [name for name in route_names if route_keyword.strip().lower() in name.lower()] if route_keyword.strip() else route_names
    with select_col:
        if filtered_routes:
            selected_route = st.selectbox("버스 노선을 선택하세요", filtered_routes, key="bus_route_select")
        else:
            selected_route = None
            st.warning("검색 조건에 맞는 버스 노선이 없습니다.")

    if selected_route:
        route_data = bus_df[bus_df["노선명"] == selected_route].sort_values("순번").reset_index(drop=True)
        first_stop, last_stop = route_data.iloc[0], route_data.iloc[-1]
        route_cols = st.columns(3)
        route_cols[0].metric("기점", get_stop_name(first_stop))
        route_cols[1].metric("종점", get_stop_name(last_stop))
        route_cols[2].metric("경유 정류장", f"{len(route_data)}개")

        with st.expander("노선의 전체 경유 정류장 보기", expanded=False):
            display = pd.DataFrame({
                "순서": route_data["순번"].astype(int),
                "정류장명": route_data.apply(get_stop_name, axis=1),
                "정류장 번호": route_data["ARS_ID"],
            })
            st.dataframe(display, width="stretch", hide_index=True)

        congestion = get_sample_congestion(selected_route)
        st.subheader("👥 버스 내부 혼잡도")
        st.markdown(
            f"<span style='color:{congestion['color']};font-size:24px'>●</span> "
            f"<span style='font-size:22px;font-weight:600'>{congestion['name']}</span>",
            unsafe_allow_html=True,
        )
        st.write(congestion["description"])
        st.caption("현재 혼잡도는 노선명으로 생성한 테스트용 예시이며 실시간 차량 혼잡도 정보가 아닙니다.")

        st.subheader("⏱️ 정류장 도착 정보")
        arrival_options = list(range(len(route_data)))
        selected_arrival_index = st.selectbox(
            "도착시간을 확인할 정류장",
            arrival_options,
            format_func=lambda index: f"{int(route_data.iloc[index]['순번'])}. {get_stop_name(route_data.iloc[index])}",
            key="bus_arrival_stop",
        )
        arrival_row = route_data.iloc[selected_arrival_index]
        arrival_key = initialize_arrival(selected_route, str(arrival_row["ARS_ID"]))
        st_autorefresh(interval=1000, key="bus_arrival_refresh")
        remaining = max(0, int(st.session_state[arrival_key] - time.time()))
        if remaining:
            st.metric("테스트 도착 예상", format_remaining(remaining))
        else:
            st.success("시뮬레이션상 버스가 정류장에 도착했습니다.")
        st.caption("실제 버스 도착정보 API와 연결되지 않은 시뮬레이션입니다.")

    st.subheader("📍 내 주변 버스 정류장")
    if has_gps:
        bus_top = nearby_bus.head(10).copy()
        bus_top["거리"] = bus_top["거리(m)"].apply(format_distance)
        show_cols = ["표시정류장명", "ARS_ID", "거리"]
        if "자치구" in bus_top.columns:
            show_cols.append("자치구")
        st.dataframe(bus_top[show_cols], width="stretch", hide_index=True)
        if not bus_top.empty:
            bus_options = bus_top.index.tolist()
            selected_bus_index = st.selectbox(
                "환승 정보를 확인할 버스 정류장",
                bus_options,
                format_func=lambda idx: f"{bus_top.loc[idx, '표시정류장명']} ({format_distance(bus_top.loc[idx, '거리(m)'])})",
                key="selected_bus_transfer_stop",
            )
            selected_bus_stop = bus_top.loc[selected_bus_index]
            stop_routes = sorted(bus_df.loc[bus_df["ARS_ID"] == selected_bus_stop["ARS_ID"], "노선명"].dropna().unique().tolist())
            st.caption("정차 노선: " + (", ".join(stop_routes) if stop_routes else "노선 정보 없음"))
        else:
            st.info("주변 버스 정류장 데이터가 없습니다.")
    else:
        st.info("GPS를 확인하면 주변 정류장과 거리를 표시합니다.")


# ============================================================
# 8. 지하철 화면
# ============================================================
selected_subway_station = None
selected_nearby_subway_station = None
if mode_subway:
    st.divider()
    st.header("🚇 지하철 안내")

    subway_lines = sorted(subway_stations["노선명"].dropna().unique().tolist())
    line_filter_col, station_search_col = st.columns(2)
    with line_filter_col:
        selected_line = st.selectbox("지하철 노선 선택", ["전체 노선"] + subway_lines, key="subway_line_filter")
    line_stations = subway_stations if selected_line == "전체 노선" else subway_stations[subway_stations["노선명"] == selected_line]
    with station_search_col:
        station_keyword = st.text_input("역 이름 검색", placeholder="예: 강남, 시청, 잠실", key="subway_station_keyword")
    station_candidates = line_stations
    if station_keyword.strip():
        station_candidates = station_candidates[station_candidates["역명"].str.contains(station_keyword.strip(), case=False, na=False)]

    if station_candidates.empty:
        st.warning("검색 조건에 맞는 지하철역이 없습니다.")
    else:
        station_labels = [f"{row['역명']} | {row['노선명']}" for _, row in station_candidates.iterrows()]
        chosen_label = st.selectbox("역을 선택하세요", station_labels, key="subway_station_select")
        selected_subway_station = station_candidates.iloc[station_labels.index(chosen_label)].copy()

    st.subheader("📍 내 주변 지하철역")
    if has_gps:
        subway_top = nearby_subway.head(10).copy()
        subway_top["거리"] = subway_top["거리(m)"].apply(format_distance)
        if not subway_top.empty:
            st.dataframe(subway_top[["노선명", "역명", "거리"]], width="stretch", hide_index=True)
            subway_options = subway_top.index.tolist()
            selected_subway_index = st.selectbox(
                "주변 역 중 선택",
                subway_options,
                format_func=lambda idx: f"{subway_top.loc[idx, '역명']} ({subway_top.loc[idx, '노선명']}) - {format_distance(subway_top.loc[idx, '거리(m)'])}",
                key="selected_subway_transfer_station",
            )
            selected_nearby_subway_station = subway_top.loc[selected_subway_index].copy()
        else:
            st.info("주변 지하철역 데이터가 없습니다.")
    else:
        st.info("GPS를 확인하면 주변 지하철역과 거리를 표시합니다.")

    # 검색한 역과 GPS 주변 역 중 상세정보를 확인할 역을 명확히 선택합니다.
    active_station = selected_subway_station
    if selected_subway_station is not None and selected_nearby_subway_station is not None:
        detail_source = st.radio(
            "도착·혼잡도·환승 정보를 확인할 역",
            ["검색한 역", "주변 역"],
            horizontal=True,
            key="subway_detail_source",
        )
        active_station = selected_subway_station if detail_source == "검색한 역" else selected_nearby_subway_station
    elif selected_nearby_subway_station is not None:
        active_station = selected_nearby_subway_station
    selected_subway_station = active_station

    if selected_subway_station is not None:
        station_name = str(selected_subway_station["역명"])
        line_name = str(selected_subway_station["노선명"])
        station_cols = st.columns(3)
        station_cols[0].metric("선택 역", station_name)
        station_cols[1].metric("노선", line_name)
        station_cols[2].metric("좌표", f"{float(selected_subway_station['위도']):.5f}, {float(selected_subway_station['경도']):.5f}")

        # 열차 도착 시뮬레이션
        st.subheader("🚆 열차 도착 예상")
        st.caption("상행·하행은 화면 시연용 방면 구분입니다. 실제 종착역·운행 방향과 다를 수 있습니다.")
        st_autorefresh(interval=1000, key="subway_arrival_refresh")
        arrival_cols = st.columns(2)
        for col, direction in zip(arrival_cols, ("상행 방면", "하행 방면")):
            arrival_key = initialize_subway_arrival(station_name, line_name, direction)
            remain = max(0, int(st.session_state[arrival_key] - time.time()))
            with col:
                st.metric(direction, format_remaining(remain) + " 후 도착" if remain > 0 else "도착 예정")
                if remain == 0:
                    st.success("시뮬레이션 열차가 도착한 것으로 표시됩니다.")
                    # 도착 표시 후 다음 열차 카운트다운을 다시 시작합니다.
                    seed_text = f"{station_name}_{line_name}_{direction}_next"
                    seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
                    st.session_state[arrival_key] = time.time() + 90 + (seed % 420)
        st.caption("참고용 시뮬레이션입니다. 실제 열차 운행·도착정보 API와 연결되지 않았습니다.")

        # 객실별 혼잡도 시뮬레이션
        st.subheader("👥 열차 객실 혼잡도")
        congestion = get_subway_congestion(station_name, line_name)
        st.markdown(
            f"<span style='color:{congestion['overall']['color']};font-size:24px'>●</span> "
            f"<span style='font-size:22px;font-weight:600'>{congestion['overall']['name']} · {congestion['average']}점</span>",
            unsafe_allow_html=True,
        )
        st.caption("혼잡도 수치는 시연용 임의 지수(0~100)이며 실제 승차 인원 비율이나 측정값이 아닙니다.")
        car_cols = st.columns(len(congestion["cars"]))
        for idx, (value, level_info) in enumerate(congestion["cars"], start=1):
            with car_cols[idx - 1]:
                st.markdown(
                    f"<div style='border:1px solid #d1d5db;border-radius:10px;padding:10px;text-align:center'>"
                    f"<div style='font-weight:600'>{idx}호차</div>"
                    f"<div style='font-size:22px;color:{level_info['color']}'>●</div>"
                    f"<div>{level_info['name']}</div><div>{value}점</div></div>",
                    unsafe_allow_html=True,
                )
        st.caption("초록: 여유 / 노랑: 보통 / 주황: 혼잡 / 빨강: 매우 혼잡")

        # 동일 역명 다른 호선 또는 가까운 다른 호선의 환승 후보
        st.subheader("🔄 지하철 노선 간 환승 예상")
        other_lines = subway_stations[
            (subway_stations["노선명"] != line_name)
            & (subway_stations["역명"].str.replace(" ", "", regex=False) == station_name.replace(" ", ""))
        ].copy()
        if other_lines.empty:
            other_lines = subway_stations[subway_stations["노선명"] != line_name].copy()
            other_lines["거리(m)"] = other_lines.apply(
                lambda row: calculate_distance(
                    float(selected_subway_station["위도"]), float(selected_subway_station["경도"]),
                    float(row["위도"]), float(row["경도"])
                ), axis=1
            )
            other_lines = other_lines[other_lines["거리(m)"] <= 1000].sort_values("거리(m)").head(5)
        else:
            other_lines["거리(m)"] = 0.0
        if not other_lines.empty:
            transfer_rows = []
            for _, row in other_lines.iterrows():
                dist = float(row["거리(m)"])
                # 같은 역명 다른 호선은 역내 환승 통로를 가정한 시뮬레이션 시간
                minutes = 4 + (int(hashlib.md5(f"{station_name}_{row['노선명']}".encode("utf-8")).hexdigest()[:2], 16) % 7)
                transfer_rows.append({"환승 노선": row["노선명"], "연결 역": row["역명"], "좌표 직선거리": format_distance(dist), "예상 이동시간": f"약 {minutes}분"})
            st.dataframe(pd.DataFrame(transfer_rows), width="stretch", hide_index=True)
            st.caption("동일 역명 환승은 역내 이동시간을 4~10분으로 가정했습니다. 인접역 환승은 좌표상 1km 이내 후보만 표시하며 실제 환승통로·개찰구 정보는 반영하지 않습니다.")
        else:
            st.info("현재 테스트 데이터에서 다른 호선 환승 후보를 찾지 못했습니다.")

        # 선택 역과 가장 가까운 버스 정류장
        st.subheader("🚌 인근 버스 정류장 환승 예상")
        nearest_bus, bus_distance = nearest_item(
            float(selected_subway_station["위도"]), float(selected_subway_station["경도"]),
            bus_stops, "Y좌표", "X좌표"
        )
        if nearest_bus is not None:
            bus_walk = estimate_walk_minutes(bus_distance)
            transfer_cols = st.columns(3)
            transfer_cols[0].metric("가까운 버스 정류장", str(nearest_bus["표시정류장명"]))
            transfer_cols[1].metric("직선거리", format_distance(bus_distance))
            transfer_cols[2].metric("도보 예상", f"약 {bus_walk}분")
            bus_routes = sorted(bus_df.loc[bus_df["ARS_ID"] == nearest_bus["ARS_ID"], "노선명"].dropna().unique().tolist())
            st.caption("정차 노선: " + (", ".join(bus_routes) if bus_routes else "노선 정보 없음"))
            st.caption("도보 분당 60m 기준의 단순 추정치입니다. 출입구 위치, 지하 연결통로, 횡단보도 및 실제 보행 경로는 반영하지 않았습니다.")
        else:
            st.info("인근 버스 정류장 데이터가 없습니다.")

    else:
        st.info("역을 검색하거나 GPS 주변 역을 선택하면 도착·혼잡도·환승 정보를 확인할 수 있습니다.")

# ============================================================
# 9. 출발지·도착지 직접 검색형 환승 경로 안내
# ============================================================
st.divider()
st.header("🧭 출발지·도착지 검색형 환승 안내")
st.write("출발지와 도착지를 직접 선택하면 반대 교통수단의 가까운 환승 지점을 찾아 이동 흐름으로 보여줍니다.")
st.caption("현재는 보유 CSV의 좌표를 활용한 프로토타입입니다. 실제 노선 경로·운행 순서·환승통로를 계산하는 길찾기 API는 연결되지 않았습니다.")

# 선택 화면에서 사용할 통합 장소 목록을 구성합니다.
bus_place_rows = []
for _, row in bus_stops.iterrows():
    routes = sorted(bus_df.loc[bus_df["ARS_ID"] == row["ARS_ID"], "노선명"].dropna().astype(str).unique().tolist())
    bus_place_rows.append({
        "교통수단": "버스", "장소명": str(row["표시정류장명"]),
        "상세": f"정류장 번호 {row['ARS_ID']} · 노선 {', '.join(routes[:5]) if routes else '정보 없음'}",
        "위도": float(row["Y좌표"]), "경도": float(row["X좌표"]),
        "원본": row,
    })
subway_place_rows = []
for _, row in subway_stations.iterrows():
    subway_place_rows.append({
        "교통수단": "지하철", "장소명": str(row["역명"]),
        "상세": str(row["노선명"]), "위도": float(row["위도"]),
        "경도": float(row["경도"]), "원본": row,
    })


def choose_trip_place(prefix: str, title: str):
    """교통수단을 고른 뒤 장소명으로 검색해 출발/도착 장소를 반환합니다."""
    st.markdown(f"#### {title}")
    mode = st.radio(
        f"{title} 교통수단", ["버스", "지하철"], horizontal=True,
        key=f"{prefix}_transport_mode",
    )
    keyword = st.text_input(
        f"{title} 검색", placeholder="정류장명 또는 역명을 입력하세요",
        key=f"{prefix}_place_keyword",
    )
    source = bus_place_rows if mode == "버스" else subway_place_rows
    filtered = [item for item in source if keyword.strip().lower() in (item["장소명"] + " " + item["상세"]).lower()]
    if not filtered:
        st.warning(f"검색한 {mode} 장소가 없습니다. 다른 이름으로 검색해 주세요.")
        return None
    # 중복된 장소명도 구별할 수 있도록 교통수단·상세정보를 함께 표시합니다.
    labels = [f"{item['장소명']} | {item['상세']}" for item in filtered]
    selected_index = st.selectbox(
        f"{title} 선택", list(range(len(filtered))),
        format_func=lambda idx: labels[idx], key=f"{prefix}_place_select",
    )
    return filtered[selected_index]


origin_col, destination_col = st.columns(2)
with origin_col:
    trip_origin = choose_trip_place("trip_origin", "🟢 출발지")
with destination_col:
    trip_destination = choose_trip_place("trip_destination", "🏁 도착지")

if trip_origin is not None and trip_destination is not None:
    st.divider()
    origin_mode = trip_origin["교통수단"]
    destination_mode = trip_destination["교통수단"]
    origin_to_destination_distance = calculate_distance(
        trip_origin["위도"], trip_origin["경도"],
        trip_destination["위도"], trip_destination["경도"],
    )

    st.subheader("🗺️ 선택한 이동 구간")
    if origin_mode == destination_mode:
        st.info(
            f"출발지와 도착지가 모두 {origin_mode}입니다. 현재 데이터에는 실제 노선 연결·운행 순서가 없어 "
            "환승역을 임의로 지정하지 않습니다. 우선 두 장소의 위치와 직선거리 참고값을 표시합니다."
        )
        step_cols = st.columns(3)
        step_cols[0].metric("출발지", trip_origin["장소명"])
        step_cols[1].metric("이동수단", origin_mode)
        step_cols[2].metric("도착지", trip_destination["장소명"])
        st.metric("출발지 ↔ 도착지 직선거리", format_distance(origin_to_destination_distance))
        st.caption("직선거리는 실제 대중교통 이동거리나 소요시간이 아닙니다. 동일 교통수단 내 경로 계산은 노선 데이터 연결 후 구현할 수 있습니다.")
    else:
        # 출발지와 반대 교통수단의 가장 가까운 장소를 환승 후보로 선택합니다.
        if origin_mode == "버스":
            opposite_candidates = subway_stations.copy()
            opposite_candidates["거리(m)"] = opposite_candidates.apply(
                lambda row: calculate_distance(
                    trip_origin["위도"], trip_origin["경도"], row["위도"], row["경도"]
                ), axis=1
            )
            opposite_candidates = opposite_candidates.sort_values("거리(m)")
            transfer_row = opposite_candidates.iloc[0]
            transfer_place = {
                "교통수단": "지하철", "장소명": str(transfer_row["역명"]),
                "상세": str(transfer_row["노선명"]),
                "위도": float(transfer_row["위도"]), "경도": float(transfer_row["경도"]),
            }
        else:
            opposite_candidates = bus_stops.copy()
            opposite_candidates["거리(m)"] = opposite_candidates.apply(
                lambda row: calculate_distance(
                    trip_origin["위도"], trip_origin["경도"], row["Y좌표"], row["X좌표"]
                ), axis=1
            )
            opposite_candidates = opposite_candidates.sort_values("거리(m)")
            transfer_row = opposite_candidates.iloc[0]
            transfer_place = {
                "교통수단": "버스", "장소명": str(transfer_row["표시정류장명"]),
                "상세": f"정류장 번호 {transfer_row['ARS_ID']}",
                "위도": float(transfer_row["Y좌표"]), "경도": float(transfer_row["X좌표"]),
            }

        walk_distance = calculate_distance(
            trip_origin["위도"], trip_origin["경도"],
            transfer_place["위도"], transfer_place["경도"],
        )
        walk_minutes = estimate_walk_minutes(walk_distance)
        remaining_distance = calculate_distance(
            transfer_place["위도"], transfer_place["경도"],
            trip_destination["위도"], trip_destination["경도"],
        )
        remaining_walk_estimate = estimate_walk_minutes(remaining_distance)

        st.markdown("##### 이동 순서")
        route_cols = st.columns([1, 0.18, 1, 0.18, 1])
        with route_cols[0]:
            st.markdown("**🟢 출발지**")
            st.write(trip_origin["장소명"])
            st.caption(f"{origin_mode} · {trip_origin['상세']}")
        with route_cols[1]:
            st.markdown("### →")
        with route_cols[2]:
            st.markdown("**🟣 환승 지점**")
            st.write(transfer_place["장소명"])
            st.caption(f"{transfer_place['교통수단']} · {transfer_place['상세']}")
        with route_cols[3]:
            st.markdown("### →")
        with route_cols[4]:
            st.markdown("**🏁 도착지**")
            st.write(trip_destination["장소명"])
            st.caption(f"{destination_mode} · {trip_destination['상세']}")

        detail_cols = st.columns(3)
        detail_cols[0].metric("출발지 → 환승 지점", format_distance(walk_distance))
        detail_cols[1].metric("도보 예상시간", f"약 {walk_minutes}분")
        detail_cols[2].metric("환승 지점 → 도착지", format_distance(remaining_distance))
        st.caption("두 구간의 거리는 좌표상 직선거리입니다. 첫 구간 도보시간은 분당 60m 가정이며, 두 번째 구간은 실제 버스·지하철 노선 경로가 아닌 위치 간 참고거리입니다.")

        # 환승 도착 가능성: 테스트용 다음 차량 도착시간과 도보시간을 조합한 시뮬레이션.
        seed_text = f"{trip_origin['장소명']}_{trip_destination['장소명']}_{transfer_place['장소명']}_transfer"
        seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
        simulated_wait_minutes = 4 + (seed % 9)  # 4~12분
        safety_buffer = 2
        margin = simulated_wait_minutes - walk_minutes - safety_buffer
        probability = 90 if margin >= 4 else 82 if margin >= 2 else 70 if margin >= 1 else 52 if margin >= 0 else 30

        # 환승 교통수단의 혼잡도 시뮬레이션을 반영해 소폭 보정합니다.
        congestion_penalty = 0
        if transfer_place["교통수단"] == "지하철":
            congestion_info = get_subway_congestion(transfer_place["장소명"], transfer_place["상세"])
            if congestion_info["average"] >= 80:
                congestion_penalty = 5
            elif congestion_info["average"] >= 60:
                congestion_penalty = 2
        else:
            route_match = bus_df[bus_df["ARS_ID"].astype(str) == str(transfer_row["ARS_ID"])]
            if not route_match.empty:
                bus_congestion = get_sample_congestion(str(route_match.iloc[0]["노선명"]))
                if bus_congestion["name"] == "매우 혼잡":
                    congestion_penalty = 5
                elif bus_congestion["name"] == "혼잡":
                    congestion_penalty = 2
        probability = max(5, min(98, probability - congestion_penalty))

        if probability >= 80:
            status, color, message = "🟢 여유", "success", "천천히 이동하셔도 충분합니다."
        elif probability >= 60:
            status, color, message = "🟡 가능", "정상 속도로 이동하시면 탈 수 있어요."
        elif probability >= 40:
            status, color, message = "🟠 못 탈지도 몰라요", "만차 변수를 주의하고 다음 차까지 고려해 주세요."
        else:
            status, color, message = "🔴 천천히 가는 게 좋겠어요", "무리하게 뛰지 마시고 다음 차를 노리세요."

        st.divider()
        st.subheader("⏱️ 환승 가능성 안내")
        probability_cols = st.columns([1, 2])
        with probability_cols[0]:
            st.metric("환승 가능성(시뮬레이션)", f"{probability}%", status)
        with probability_cols[1]:
            st.markdown(f"### {status}")
            st.write(message)
            st.progress(probability / 100)
        st.info(
            f"참고용 계산: 다음 차량까지 {simulated_wait_minutes}분(가정), "
            f"환승 지점까지 도보 약 {walk_minutes}분, 안전 여유 {safety_buffer}분을 적용했습니다. "
            "실제 탑승 성공 확률이나 실시간 운행정보가 아닙니다."
        )
        st.caption("혼잡도는 테스트 데이터로 소폭 반영한 값이며, 실제 만차 여부·운행 지연·승강장 이동·엘리베이터 대기 등은 반영하지 않습니다.")

        with st.expander("환승 지점 선택 기준 보기"):
            st.write(
                f"현재 프로토타입은 출발지({origin_mode}) 좌표에서 가장 가까운 반대 교통수단 "
                f"장소({transfer_place['교통수단']})를 환승 후보로 자동 선택합니다. "
                "도착지까지 실제로 연결되는 노선인지 검증하는 기능은 아직 없습니다."
            )
else:
    st.info("출발지와 도착지의 교통수단을 선택하고 장소명을 검색하면 환승 안내가 표시됩니다.")


# ============================================================
# 10. 지도: 선택한 교통수단에 맞춰 마커 표시
# ============================================================
st.divider()
st.header("🗺️ 대중교통 주변 지도")
if not has_gps:
    st.info("GPS 위치를 확인하면 현재 위치를 중심으로 주변 지도와 교통수단 마커를 표시합니다.")
else:
    map_obj = folium.Map(location=[user_lat, user_lon], zoom_start=15, control_scale=True)
    folium.Marker(
        [user_lat, user_lon],
        tooltip="현재 위치",
        popup="현재 GPS 위치",
        icon=folium.Icon(color="red", icon="user", prefix="fa"),
    ).add_to(map_obj)

    if mode_bus:
        add_bus_markers(map_obj, nearby_bus.head(10))
    if mode_subway:
        add_subway_markers(map_obj, nearby_subway.head(10))

    st.caption("빨강: 현재 위치 / 파랑: 버스 정류장 / 보라: 지하철역")
    st_folium(map_obj, width=None, height=560, key=f"transport_map_{transport_mode}")


# ============================================================
# 11. 안내 및 데이터 한계
# ============================================================
st.divider()
st.header("ℹ️ 데이터 및 기능 안내")
st.markdown(
    "- 버스 노선·정류장: 프로젝트의 `prototype_bus_data.csv` 사용\n"
    "- 지하철역: 프로젝트의 `prototype_subway_data.csv` 사용\n"
    "- 주변 거리와 환승 거리: 좌표 간 직선거리 기준\n"
    "- 버스 혼잡도·도착 카운트다운: 테스트용 시뮬레이션\n"
    "- 지하철 열차 도착·객실별 혼잡도: 역·호선 기반 테스트용 시뮬레이션\n"
    "- 출발지·도착지 검색형 환승 안내: 반대 교통수단의 최근접 장소를 자동 후보로 제시하는 프로토타입\n"
    "- 환승 가능성: 가정한 다음 차량 도착시간·도보시간·혼잡도에 기반한 시뮬레이션\n"
    "- 실시간 버스·지하철 도착, 실시간 혼잡도, 실제 보행 경로 API는 아직 연결되지 않음"
)
st.caption("나도좀타자! | GPS 기반 스마트 대중교통 안내 앱 프로토타입")
