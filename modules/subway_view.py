"""지하철 역 검색, 도착·혼잡도 시뮬레이션 및 환승 정보 화면."""
import hashlib
import time
import pandas as pd
import streamlit as st
from .utils import (initialize_subway_arrival, format_remaining, get_subway_congestion,
                    calculate_distance, format_distance, nearest_item, estimate_walk_minutes)

@st.fragment(run_every="1s")
def render_subway_arrival_countdown(arrival_key, direction):
    """상행·하행 열차 도착시간을 1초마다 갱신합니다."""

    remain = max(
        0,
        int(st.session_state[arrival_key] - time.time())
    )

    if remain > 0:
        st.metric(
            f"{direction} 도착 예상",
            format_remaining(remain)
        )
    else:
        st.success(
            f"{direction} 열차가 도착했습니다."
        )

        # 다음 열차 도착시간을 설정합니다.
        seed_text = f"{arrival_key}_next"
        seed = int(
            hashlib.md5(
                seed_text.encode("utf-8")
            ).hexdigest()[:8],
            16
        )

        st.session_state[arrival_key] = (
            time.time() + 90 + (seed % 420)
        )


def render_subway_view(subway_stations, nearby_subway, has_gps, bus_stops, bus_df, mode_subway):
    """지하철 화면을 렌더링하고 상세 확인 대상 역을 Series 또는 None으로 반환합니다."""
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

            st.caption(
                "상행·하행은 화면 시연용 방면 구분입니다. "
                "실제 종착역·운행 방향과 다를 수 있습니다."
            )

            arrival_cols = st.columns(2)

            for col, direction in zip(
                arrival_cols,
                ("상행 방면", "하행 방면")
            ):
                arrival_key = initialize_subway_arrival(
                station_name,
                line_name,
                direction
            )

                with col:
                    render_subway_arrival_countdown(
                        arrival_key,
                        direction
                    )

            st.caption(
                "참고용 시뮬레이션입니다. "
                "실제 열차 운행·도착정보 API와 연결되지 않았습니다."
            )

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
    return selected_subway_station
