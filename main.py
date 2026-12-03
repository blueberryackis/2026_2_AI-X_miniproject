
from pathlib import Path
import math
import time
import hashlib

import pandas as pd
import streamlit as st
from streamlit_geolocation import streamlit_geolocation
from streamlit_autorefresh import st_autorefresh

import folium
from streamlit_folium import st_folium


# ==========================================
# 1. 기본 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

DATA_FILE = (
    BASE_DIR
    / "data"
    / "prototype"
    / "prototype_bus_data.csv"
)

st.set_page_config(
    page_title="나도좀타자!",
    page_icon="🚌",
    layout="wide"
)

if not DATA_FILE.exists():
    st.error(f"데이터 파일을 찾을 수 없습니다: {DATA_FILE}")
    st.stop()


# ==========================================
# 2. 데이터 불러오기
# ==========================================

@st.cache_data
def load_data():

    data = pd.read_csv(
        DATA_FILE,
        encoding="utf-8-sig"
    )

    required_columns = [
        "노선명",
        "순번",
        "ARS_ID",
        "X좌표",
        "Y좌표"
    ]

    missing = [
        col for col in required_columns
        if col not in data.columns
    ]

    if missing:
        raise ValueError(
            f"CSV에 필요한 컬럼이 없습니다: {missing}"
        )

    data["노선명"] = (
        data["노선명"]
        .astype(str)
        .str.strip()
    )

    data["ARS_ID"] = (
        data["ARS_ID"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    for col in ["순번", "X좌표", "Y좌표"]:
        data[col] = pd.to_numeric(
            data[col],
            errors="coerce"
        )

    data = data.dropna(
        subset=["순번", "X좌표", "Y좌표"]
    )

    return data


try:
    df = load_data()

except Exception as e:
    st.error(f"데이터를 불러오지 못했습니다: {e}")
    st.stop()


# ==========================================
# 3. 거리 계산
# ==========================================

def calculate_distance(lat1, lon1, lat2, lon2):

    earth_radius = 6371000

    lat1 = math.radians(float(lat1))
    lon1 = math.radians(float(lon1))
    lat2 = math.radians(float(lat2))
    lon2 = math.radians(float(lon2))

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a)
    )

    return earth_radius * c


def format_distance(distance):

    if distance >= 1000:
        return f"{distance / 1000:.2f}km"

    return f"{distance:.0f}m"


# ==========================================
# 4. 정류장 데이터 정리
# ==========================================

def make_stop_data(data):

    stops = data.copy()

    stops = stops[
        (stops["ARS_ID"] != "")
        & (stops["ARS_ID"] != "nan")
    ]

    stops = stops.sort_values("순번")

    stops = stops.groupby(
        "ARS_ID",
        as_index=False
    ).first()

    if "정류소명_정류장" in stops.columns:

        stops["표시정류장명"] = (
            stops["정류소명_정류장"]
            .fillna(stops.get("정류소명_노선"))
        )

    elif "정류소명_노선" in stops.columns:

        stops["표시정류장명"] = stops["정류소명_노선"]

    else:

        stops["표시정류장명"] = "이름 없는 정류장"

    stops["표시정류장명"] = (
        stops["표시정류장명"]
        .fillna("이름 없는 정류장")
    )

    return stops


stop_data = make_stop_data(df)


# ==========================================
# 5. 노선 정보 함수
# ==========================================

def get_route_data(route_name):

    route = df[
        df["노선명"] == route_name
    ].copy()

    route = route.sort_values(
        "순번"
    ).reset_index(drop=True)

    return route


def get_stop_name(row):

    if (
        "정류소명_노선" in row.index
        and pd.notna(row["정류소명_노선"])
    ):
        return str(row["정류소명_노선"])

    if (
        "정류소명_정류장" in row.index
        and pd.notna(row["정류소명_정류장"])
    ):
        return str(row["정류소명_정류장"])

    return "이름 없는 정류장"


# ==========================================
# 6. 테스트용 혼잡도 생성
# ==========================================

def get_sample_congestion(route_name):

    # 같은 노선에서는 화면 새로고침 후에도
    # 혼잡도 단계가 유지되도록 계산
    code = int(
        hashlib.md5(
            route_name.encode("utf-8")
        ).hexdigest()[:8],
        16
    )

    levels = [
        {
            "name": "여유",
            "color": "#16A34A",
            "description": "좌석 또는 이동 공간에 여유가 있습니다."
        },
        {
            "name": "보통",
            "color": "#CA8A04",
            "description": "일반적인 이용 혼잡도입니다."
        },
        {
            "name": "혼잡",
            "color": "#EA580C",
            "description": "차량 내부가 혼잡할 수 있습니다."
        },
        {
            "name": "매우 혼잡",
            "color": "#DC2626",
            "description": "탑승 공간이 부족할 수 있습니다."
        }
    ]

    return levels[code % len(levels)]


# ==========================================
# 7. 테스트용 도착시간 생성
# ==========================================

def initialize_arrival(route_name, stop_id):

    key = f"arrival_{route_name}_{stop_id}"

    if key not in st.session_state:

        seed_text = f"{route_name}_{stop_id}"

        seed = int(
            hashlib.md5(
                seed_text.encode("utf-8")
            ).hexdigest()[:8],
            16
        )

        initial_seconds = 180 + (seed % 720)

        st.session_state[key] = (
            time.time() + initial_seconds
        )

    return key


def get_remaining_seconds(key):

    remaining = int(
        st.session_state[key] - time.time()
    )

    return max(0, remaining)


def format_remaining(seconds):

    minutes = seconds // 60
    seconds = seconds % 60

    return f"{minutes}분 {seconds}초"


# ==========================================
# 8. 화면 제목
# ==========================================

st.title("🚌 나도좀타자!")

st.subheader(
    "GPS 기반 스마트 버스 이동 안내"
)

st.write(
    "주변 정류장과 버스 노선을 확인하고 "
    "도착 예상시간 및 혼잡도 정보를 살펴보세요."
)

st.divider()


# ==========================================
# 9. 데이터 현황
# ==========================================

col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "버스 노선 종류",
        f"{df['노선명'].nunique():,}개"
    )

with col2:
    st.metric(
        "정류장 수",
        f"{stop_data['ARS_ID'].nunique():,}개"
    )

with col3:
    st.metric(
        "노선 데이터",
        f"{len(df):,}개"
    )

st.divider()


# ==========================================
# 10. 버스 번호 선택 및 직접 입력
# ==========================================

st.header("🔎 버스 노선 검색")

route_names = sorted(
    df["노선명"].dropna().unique().tolist()
)

search_method = st.radio(
    "버스 번호 입력 방식",
    ["목록에서 선택", "직접 입력"],
    horizontal=True
)

selected_route = None

if search_method == "목록에서 선택":

    selected_route = st.selectbox(
        "버스 노선을 선택하세요",
        route_names,
        key="route_select"
    )

else:

    route_input = st.text_input(
        "버스 번호를 입력하세요",
        placeholder="예: 202, 2212, 서초22",
        key="route_direct_input"
    ).strip()

    if route_input:

        matched_routes = [
            route
            for route in route_names
            if route_input.lower() in route.lower()
        ]

        if not matched_routes:

            st.warning("검색된 버스 노선이 없습니다.")

        elif len(matched_routes) == 1:

            selected_route = matched_routes[0]

        else:

            selected_route = st.selectbox(
                "검색 결과에서 노선을 선택하세요",
                matched_routes,
                key="route_search_result"
            )


# ==========================================
# 11. 선택한 버스 노선 정보
# ==========================================

if selected_route:

    route_data = get_route_data(selected_route)

    st.divider()

    st.header(f"🚌 {selected_route} 노선 정보")

    first_stop = route_data.iloc[0]
    last_stop = route_data.iloc[-1]

    origin_name = get_stop_name(first_stop)
    destination_name = get_stop_name(last_stop)

    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "기점 (첫 번째 정류장)",
            origin_name
        )

    with col2:
        st.metric(
            "종점 (마지막 정류장)",
            destination_name
        )

    st.metric(
        "경유 정류장 수",
        f"{len(route_data)}개"
    )

    st.subheader("📍 전체 경유 정류장")

    route_display = pd.DataFrame({
        "순서": route_data["순번"].astype(int),
        "정류장명": route_data.apply(
            get_stop_name,
            axis=1
        ),
        "정류장 번호": route_data["ARS_ID"]
    })

    st.dataframe(
        route_display,
        use_container_width=True,
        hide_index=True
    )

    # ==========================================
    # 12. 버스 혼잡도
    # ==========================================

    st.subheader("👥 버스 내부 혼잡도")

    congestion = get_sample_congestion(
        selected_route
    )

    st.markdown(
        f"""
        <div style="
            display:flex;
            align-items:center;
            gap:12px;
            padding:12px 0;
        ">
            <span style="
                color:{congestion['color']};
                font-size:28px;
            ">●</span>
            <span style="
                font-size:22px;
                font-weight:600;
            ">{congestion['name']}</span>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.caption(
        congestion["description"]
    )

    st.warning(
        "테스트용 혼잡도입니다. 실제 차량 혼잡도 API와 연결되지 않았습니다."
    )

    # ==========================================
    # 13. 선택한 버스의 정류장 도착시간
    # ==========================================

    st.subheader("⏱️ 정류장 도착 예상시간")

    arrival_stop_options = route_data.apply(
        lambda row: (
            f"{int(row['순번'])}. {get_stop_name(row)}"
            f" ({row['ARS_ID']})"
        ),
        axis=1
    ).tolist()

    arrival_stop_index = st.selectbox(
        "도착시간을 확인할 정류장을 선택하세요",
        options=list(range(len(route_data))),
        format_func=lambda i: arrival_stop_options[i],
        key="arrival_stop_select"
    )

    arrival_stop = route_data.iloc[
        arrival_stop_index
    ]

    arrival_key = initialize_arrival(
        selected_route,
        arrival_stop["ARS_ID"]
    )

    # 1초마다 화면 갱신
    st_autorefresh(
        interval=1000,
        key="arrival_refresh"
    )

    remaining = get_remaining_seconds(
        arrival_key
    )

    if remaining > 0:

        st.metric(
            "도착 예상까지 남은 시간",
            format_remaining(remaining)
        )

    else:

        st.success(
            "시뮬레이션상 버스가 정류장에 도착했습니다."
        )

    st.caption(
        "도착 카운트다운은 테스트용 시뮬레이션입니다. "
        "실제 버스 위치나 도착정보를 반영하지 않습니다."
    )


# ==========================================
# 14. GPS 현재 위치
# ==========================================

st.divider()

st.header("📡 내 주변 버스 정류장")

st.write(
    "GPS 위치 확인 버튼을 눌러 브라우저의 위치 권한을 허용해 주세요."
)

try:

    location = streamlit_geolocation()

except Exception as e:

    location = None

    st.error(
        f"GPS 기능을 불러오지 못했습니다: {e}"
    )


if isinstance(location, dict):

    latitude = location.get("latitude")
    longitude = location.get("longitude")
    accuracy = location.get("accuracy")

else:

    latitude = None
    longitude = None
    accuracy = None


# ==========================================
# 15. 주변 정류장 검색
# ==========================================

if latitude is None or longitude is None:

    st.info(
        "현재 GPS 위치가 확인되지 않았습니다. "
        "위치 확인 버튼을 눌러 주세요."
    )

else:

    latitude = float(latitude)
    longitude = float(longitude)

    st.success("현재 위치를 확인했습니다.")

    if accuracy is not None:

        st.caption(
            f"GPS 정확도: 약 {float(accuracy):.1f}m"
        )

    nearby = stop_data.copy()

    nearby["거리(m)"] = nearby.apply(
        lambda row: calculate_distance(
            latitude,
            longitude,
            row["Y좌표"],
            row["X좌표"]
        ),
        axis=1
    )

    nearby = nearby.sort_values(
        "거리(m)"
    ).reset_index(drop=True)

    nearby_top = nearby.head(10).copy()

    nearby_top["거리"] = (
        nearby_top["거리(m)"]
        .apply(format_distance)
    )

    st.subheader("📍 주변 정류장 TOP 10")

    display_columns = [
        "표시정류장명",
        "ARS_ID",
        "거리"
    ]

    if "자치구" in nearby_top.columns:
        display_columns.append("자치구")

    st.dataframe(
        nearby_top[display_columns],
        use_container_width=True,
        hide_index=True
    )

    # ==========================================
    # 16. 정류장 이름이 표시되는 지도
    # ==========================================

    st.subheader("🗺️ 주변 정류장 지도")

    map_object = folium.Map(
        location=[latitude, longitude],
        zoom_start=15
    )

    # 현재 위치 마커
    folium.Marker(
        location=[latitude, longitude],
        tooltip="현재 내 위치",
        popup="현재 GPS 위치",
        icon=folium.Icon(
            color="red",
            icon="user"
        )
    ).add_to(map_object)

    # 정류장 이름이 표시되는 마커
    for _, row in nearby_top.iterrows():

        stop_name = str(row["표시정류장명"])

        distance_text = format_distance(
            row["거리(m)"]
        )

        folium.Marker(
            location=[
                row["Y좌표"],
                row["X좌표"]
            ],
            tooltip=stop_name,
            popup=(
                f"<b>{stop_name}</b><br>"
                f"정류장 번호: {row['ARS_ID']}<br>"
                f"현재 위치와 거리: {distance_text}"
            ),
            icon=folium.Icon(
                color="blue",
                icon="bus",
                prefix="fa"
            )
        ).add_to(map_object)

        # 지도 위에 정류장 이름 라벨 표시
        folium.Marker(
            location=[
                row["Y좌표"],
                row["X좌표"]
            ],
            icon=folium.DivIcon(
                html=f"""
                <div style="
                    font-size:11px;
                    font-weight:bold;
                    color:#1D4ED8;
                    white-space:nowrap;
                    background:white;
                    padding:2px 4px;
                    border:1px solid #93C5FD;
                    border-radius:4px;
                ">
                    {stop_name}
                </div>
                """
            )
        ).add_to(map_object)

    st_folium(
        map_object,
        width=None,
        height=500,
        key="nearby_bus_map"
    )

    # ==========================================
    # 17. 정류장 선택 및 정차 버스
    # ==========================================

    st.divider()

    st.subheader("🚏 정류장 선택")

    stop_options = nearby_top["ARS_ID"].tolist()

    stop_name_map = dict(
        zip(
            nearby_top["ARS_ID"],
            nearby_top["표시정류장명"]
        )
    )

    selected_stop_id = st.selectbox(
        "확인할 정류장을 선택하세요",
        stop_options,
        format_func=lambda x: (
            f"{stop_name_map[x]} "
            f"({format_distance(
                nearby_top.loc[
                    nearby_top["ARS_ID"] == x,
                    "거리(m)"
                ].iloc[0]
            )})"
        ),
        key="selected_nearby_stop"
    )

    selected_stop_routes = df[
        df["ARS_ID"] == selected_stop_id
    ].copy()

    route_list = sorted(
        selected_stop_routes["노선명"]
        .dropna()
        .unique()
        .tolist()
    )

    st.write(
        f"**선택한 정류장: {stop_name_map[selected_stop_id]}**"
    )

    st.metric(
        "정차 버스 노선 수",
        f"{len(route_list)}개"
    )

    if route_list:

        st.dataframe(
            pd.DataFrame({
                "버스 노선": route_list
            }),
            use_container_width=True,
            hide_index=True
        )

    else:

        st.warning(
            "해당 정류장의 버스 노선 정보가 없습니다."
        )


# ==========================================
# 18. 환승 예상 소요시간
# ==========================================

st.divider()

st.header("🔄 환승 안내")

transfer_distance = st.number_input(
    "환승 이동 거리 (m)",
    min_value=0,
    max_value=10000,
    value=250,
    step=50,
    key="transfer_distance_input"
)

walking_speed = 60

transfer_seconds = int(
    transfer_distance / walking_speed * 60
)

minutes = transfer_seconds // 60
seconds = transfer_seconds % 60

transfer_time = f"{minutes}분 {seconds}초"

col1, col2 = st.columns(2)

with col1:

    st.metric(
        "환승 예상 소요시간",
        transfer_time
    )

with col2:

    st.metric(
        "환승 이동 거리",
        f"{transfer_distance:,.0f}m"
    )

st.caption(
    "분당 60m의 보행 속도를 가정한 테스트 계산입니다."
)


# ==========================================
# 19. 환승 가능성 안내
# ==========================================

st.subheader("🚦 환승 가능성 안내")

st.caption(
    "현재는 테스트용 확률 입력 기능입니다. "
    "실시간 버스 도착정보와 연결된 실제 확률은 아닙니다."
)

transfer_probability = st.slider(
    "환승 가능성 테스트 (%)",
    min_value=0,
    max_value=100,
    value=85,
    step=1,
    key="transfer_probability_test"
)

if transfer_probability >= 80:

    message = "천천히 이동하셔도 충분합니다."
    color = "#16A34A"

elif transfer_probability >= 60:

    message = "정상 속도로 이동하시면 탈 수 있어요."
    color = "#CA8A04"

elif transfer_probability >= 40:

    message = "만차 변수에 주의하고 다음 차도 고려하세요."
    color = "#EA580C"

else:

    message = "무리하게 뛰지 마시고 다음 차를 노리세요."
    color = "#DC2626"


st.markdown(
    f"""
    <div style="
        display:flex;
        align-items:center;
        gap:10px;
        padding:8px 0;
    ">
        <span style="
            color:{color};
            font-size:22px;
        ">●</span>

        <span style="
            font-size:17px;
            font-weight:500;
        ">
            {message}
        </span>
    </div>
    """,
    unsafe_allow_html=True
)


# ==========================================
# 20. 접근성 기능 연결 예정
# ==========================================

st.divider()

st.header("♿ 교통약자 이동 지원")

st.info(
    "음성 안내, 휠체어 접근성, 엘리베이터 및 자동문 연동은 "
    "현재 모듈이 비어 있어 아직 연결되지 않았습니다. "
    "관련 기능은 별도 구현 후 통합할 예정입니다."
)


# ==========================================
# 21. 하단 안내
# ==========================================

st.divider()

st.caption(
    "나도좀타자! | GPS 기반 스마트 버스 이동 안내 프로토타입"
)

st.caption(
    "GPS 주변 정류장 거리는 직선거리입니다. "
    "버스 혼잡도와 도착시간은 테스트용 시뮬레이션입니다."
)
