"""나도좀타자! Streamlit 앱 실행 진입점."""
from pathlib import Path

import streamlit as st
from streamlit_geolocation import streamlit_geolocation

from modules.data_loader import load_bus_data, load_subway_data, prepare_transport_data
from modules.utils import calculate_distance
from modules.bus_view import render_bus_view
from modules.subway_view import render_subway_view
from modules.transfer_view import render_transfer_view
from modules.map_view import render_map_view


# 프로젝트 루트 기준 상대 경로를 유지합니다.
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


# 1. 데이터 로드 및 공통 목록 생성
try:
    bus_df = load_bus_data(BUS_DATA_FILE)
    subway_df = load_subway_data(SUBWAY_DATA_FILE)
    bus_stops, subway_stations = prepare_transport_data(bus_df, subway_df)
except Exception as error:
    st.error(f"데이터를 불러오지 못했습니다.\\n\\n{error}")
    st.info("data/prototype 폴더에 버스·지하철 CSV가 있는지 확인해 주세요.")
    st.stop()


# 2. 이동수단 선택 및 현황 요약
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

metric_columns = st.columns(4)
metric_columns[0].metric("버스 노선", f"{bus_df['노선명'].nunique():,}개")
metric_columns[1].metric("버스 정류장", f"{len(bus_stops):,}개")
metric_columns[2].metric("지하철 노선", f"{subway_stations['노선명'].nunique():,}개")
metric_columns[3].metric("지하철 역 데이터", f"{len(subway_stations):,}개")


# 3. GPS 위치 확인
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


# 4. GPS 기준 주변 거리 계산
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


# 5. 기능별 화면 연결
if mode_bus:
    render_bus_view(bus_df, bus_stops, nearby_bus, has_gps, mode_bus)

if mode_subway:
    render_subway_view(subway_stations, nearby_subway, has_gps, bus_stops, bus_df, mode_subway)

render_transfer_view(bus_df, bus_stops, subway_stations)
render_map_view(has_gps, user_lat, user_lon, transport_mode, mode_bus, mode_subway, nearby_bus, nearby_subway)


# 6. 데이터 안내
st.divider()
st.header("ℹ️ 데이터 및 기능 안내")
st.markdown(
    "- 버스 노선·정류장: 프로젝트의 `prototype_bus_data.csv` 사용\\n"
    "- 지하철역: 프로젝트의 `prototype_subway_data.csv` 사용\\n"
    "- 주변 거리와 환승 거리: 좌표 간 직선거리 기준\\n"
    "- 버스 혼잡도·도착 카운트다운: 테스트용 시뮬레이션\\n"
    "- 지하철 열차 도착·객실별 혼잡도: 역·호선 기반 테스트용 시뮬레이션\\n"
    "- 출발지·도착지 검색형 환승 안내: 양쪽 장소와의 좌표 거리 합으로 환승 후보를 정렬하고 사용자가 선택하는 프로토타입\\n"
    "- 환승 가능성: 가정한 다음 차량 도착시간·도보시간·혼잡도에 기반한 시뮬레이션\\n"
    "- 실시간 버스·지하철 도착, 실시간 혼잡도, 실제 보행 경로 API는 아직 연결되지 않음"
)
st.caption("나도좀타자! | GPS 기반 스마트 대중교통 안내 앱 프로토타입")
