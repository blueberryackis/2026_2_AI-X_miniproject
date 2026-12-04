"""버스 노선, 혼잡도, 도착 시뮬레이션 및 주변 정류장 화면."""
import pandas as pd
import streamlit as st
import time
from .utils import get_stop_name, get_sample_congestion, initialize_arrival, format_remaining, format_distance

@st.fragment(run_every="1s")
def render_bus_arrival_countdown(arrival_key):
    """버스 도착 카운트다운 영역만 1초마다 갱신합니다."""

    remaining = max(
        0,
        int(st.session_state[arrival_key] - time.time())
    )

    if remaining > 0:
        st.metric("테스트 도착 예상", format_remaining(remaining))
    else:
        st.success("시뮬레이션상 버스가 정류장에 도착했습니다.")

def render_bus_view(bus_df, bus_stops, nearby_bus, has_gps, mode_bus):
    """버스 화면을 렌더링하고 선택된 주변 정류장 Series 또는 None을 반환합니다."""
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
            render_bus_arrival_countdown(arrival_key)
            st.caption("실제 버스 도착정보 API와 연결되지 않은 시뮬레이션입니다. 자동 새로고침은 꺼져 있으며, 화면을 다시 실행하면 남은 시간이 갱신됩니다.")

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
    return selected_bus_stop
