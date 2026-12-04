"""출발·도착 장소 선택과 환승 후보·가능성 화면."""
import hashlib
import math
import pandas as pd
import streamlit as st
from .utils import (get_stop_name, calculate_distance, format_distance,
                    estimate_walk_minutes, estimate_transport_minutes, get_subway_congestion, get_sample_congestion)


def render_transfer_view(bus_df, bus_stops, subway_stations):
    """출발·도착 장소 선택부터 환승 경로 결과까지 전체 화면을 렌더링합니다."""
    st.divider()
    st.header("🧭 나의 환승 경로")
    st.write("출발 장소와 도착 장소를 선택하면 갈아탈 장소와 이동 정보를 한 화면에서 확인할 수 있습니다.")
    st.caption("현재 CSV 좌표를 이용한 초기 프로토타입입니다. 실제 노선 연결, 보행 경로, 실시간 도착·혼잡도는 검증되지 않습니다.")

    # 환승 화면 전용 장소 데이터 구성
    bus_place_rows = []
    for _, row in bus_stops.iterrows():
        ars_id = str(row.get("ARS_ID", ""))
        stop_name = str(row.get("표시정류장명", get_stop_name(row)))
        routes = sorted(
            bus_df.loc[bus_df["ARS_ID"].astype(str) == ars_id, "노선명"]
            .dropna().astype(str).unique().tolist()
        )
        try:
            lat, lon = float(row["Y좌표"]), float(row["X좌표"])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        bus_place_rows.append({
            "교통수단": "버스",
            "장소명": stop_name,
            "상세": f"정류장 번호 {ars_id} · 노선 {', '.join(routes[:5]) if routes else '정보 없음'}",
            "위도": lat,
            "경도": lon,
            "ARS_ID": ars_id,
            "검색표시": f"{stop_name} | {ars_id} | {', '.join(routes[:3]) if routes else '노선 정보 없음'}",
        })

    subway_place_rows = []
    for _, row in subway_stations.iterrows():
        try:
            lat, lon = float(row["위도"]), float(row["경도"])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        station_name = str(row["역명"])
        line_name = str(row["노선명"])
        subway_place_rows.append({
            "교통수단": "지하철",
            "장소명": station_name,
            "상세": line_name,
            "위도": lat,
            "경도": lon,
            "검색표시": f"{station_name} | {line_name}",
        })


    def choose_trip_place(prefix: str, heading: str, icon: str):
        """교통수단과 검색어를 받아 선택된 장소 정보를 반환합니다."""
        with st.container(border=True):
            st.markdown(f"#### {icon} {heading}")
            transport = st.radio(
                f"{heading} 이용 수단", ["버스", "지하철"], horizontal=True,
                key=f"{prefix}_transport_mode",
            )
            keyword = st.text_input(
                f"{heading} 검색", placeholder="역명, 정류장명, 정류장 번호 입력",
                key=f"{prefix}_place_keyword",
            )
            source = bus_place_rows if transport == "버스" else subway_place_rows
            term = keyword.strip().casefold()
            filtered = [
                item for item in source
                if not term or term in (item["장소명"] + " " + item["상세"] + " " + item["검색표시"]).casefold()
            ]
            if not filtered:
                st.warning(f"검색 결과가 없습니다. 다른 {transport} 장소명을 입력해 주세요.")
                return None
            # 검색 결과가 많아도 기본 선택은 첫 번째 일치 항목이며, selectbox에서 변경할 수 있습니다.
            labels = [item["검색표시"] for item in filtered]
            selected_index = st.selectbox(
                f"{heading} 선택 · 검색 결과 {len(filtered)}개",
                range(len(filtered)), format_func=lambda idx: labels[idx],
                key=f"{prefix}_place_select",
            )
            selected = filtered[selected_index]
            st.caption(f"선택됨: **{selected['장소명']}** · {selected['교통수단']} · {selected['상세']}")
            return selected


    origin_col, destination_col = st.columns(2, gap="large")
    with origin_col:
        trip_origin = choose_trip_place("trip_origin", "현재 탑승 중인 정류장 / 역", "🟢")
    with destination_col:
        trip_destination = choose_trip_place("trip_destination", "목적지 정류장 / 역", "🏁")

    if trip_origin is None or trip_destination is None:
        st.info("출발 장소와 도착 장소를 모두 선택하면 경로 안내가 표시됩니다.")
    elif (trip_origin["장소명"] == trip_destination["장소명"]
          and trip_origin["교통수단"] == trip_destination["교통수단"]
          and abs(trip_origin["위도"] - trip_destination["위도"]) < 0.00001
          and abs(trip_origin["경도"] - trip_destination["경도"]) < 0.00001):
        st.warning("출발 장소와 도착 장소가 같습니다. 서로 다른 장소를 선택해 주세요.")
    else:
        origin_mode = trip_origin["교통수단"]
        destination_mode = trip_destination["교통수단"]
        direct_distance = calculate_distance(
            trip_origin["위도"], trip_origin["경도"],
            trip_destination["위도"], trip_destination["경도"],
        )

        st.divider()
        st.subheader("🗺️ 선택한 이동 경로")

        if origin_mode == destination_mode:
            # 같은 교통수단 간 경로는 노선·정차 순서 데이터가 없어 환승을 임의로 만들지 않습니다.
            route_cols = st.columns([1, 0.22, 1], gap="small")
            with route_cols[0]:
                with st.container(border=True):
                    st.caption("① 출발")
                    st.markdown(f"**{trip_origin['장소명']}**")
                    st.caption(f"{origin_mode} · {trip_origin['상세']}")
            with route_cols[1]:
                st.markdown("<div style='text-align:center;padding-top:35px;font-size:24px'>→</div>", unsafe_allow_html=True)
            with route_cols[2]:
                with st.container(border=True):
                    st.caption("② 도착")
                    st.markdown(f"**{trip_destination['장소명']}**")
                    st.caption(f"{destination_mode} · {trip_destination['상세']}")
            st.info(
                f"출발과 도착이 모두 {origin_mode}입니다. 현재 데이터에는 노선별 정차 순서와 실제 경로가 없어 "
                "중간 환승 지점을 정확히 산출할 수 없습니다. 임의의 환승역 대신 두 장소의 위치 정보만 표시합니다."
            )
            distance_cols = st.columns(2)
            distance_cols[0].metric("두 장소 사이 직선거리", format_distance(direct_distance))
            distance_cols[1].metric("도보 환산 참고값", f"약 {estimate_walk_minutes(direct_distance)}분")
            st.caption("도보 환산은 분당 60m 기준의 단순 계산이며 실제 대중교통 소요시간이 아닙니다.")

        else:
            # 출발 수단에서 도착 수단으로 갈아타는 목적지 수단의 후보를 좌표로 추천합니다.
            candidate_source = subway_place_rows if destination_mode == "지하철" else bus_place_rows
            candidate_rows = []
            for item in candidate_source:
                from_origin = calculate_distance(
                    trip_origin["위도"], trip_origin["경도"], item["위도"], item["경도"]
                )
                to_destination = calculate_distance(
                    item["위도"], item["경도"], trip_destination["위도"], trip_destination["경도"]
                )
                if (item["장소명"] == trip_destination["장소명"]
                    and item["상세"] == trip_destination["상세"]
                    and abs(item["위도"] - trip_destination["위도"]) < 0.00001
                    and abs(item["경도"] - trip_destination["경도"]) < 0.00001):
                    continue
                candidate_rows.append({
                    **item,
                    "출발지거리": from_origin,
                    "도착지거리": to_destination,
                    "추천점수": from_origin + to_destination,
                })

            candidate_rows.sort(key=lambda item: item["추천점수"])
            if not candidate_rows:
                st.warning(f"갈아탈 {destination_mode} 후보를 찾지 못했습니다.")
            else:
                top_candidates = candidate_rows[:30]
                st.markdown(f"#### 🔁 갈아탈 {destination_mode} 찾기")
                st.caption(f"현재 {origin_mode}에서 {destination_mode}(으)로 갈아타는 후보입니다. 가까운 후보부터 표시합니다.")
                candidate_labels = [
                    f"{item['장소명']} · {item['상세']}  (출발지에서 {format_distance(item['출발지거리'])})"
                    for item in top_candidates
                ]
                selected_candidate_index = st.selectbox(
                    f"갈아탈 {destination_mode} 장소 선택",
                    range(len(top_candidates)),
                    format_func=lambda idx: candidate_labels[idx],
                    key="transfer_candidate_select",
                )
                transfer_place = top_candidates[selected_candidate_index]
                transfer_distance = float(transfer_place["출발지거리"])
                # 출발지에서 환승 후보까지는 출발 시 선택한 교통수단 기준으로 추정합니다.
                transfer_travel_minutes = estimate_transport_minutes(transfer_distance, origin_mode)
                transfer_to_destination = float(transfer_place["도착지거리"])

                # 세 단계 경로를 화면 폭에 맞춰 카드로 표시
                route_cols = st.columns([1, 0.16, 1, 0.16, 1], gap="small")
                with route_cols[0]:
                    with st.container(border=True):
                        st.caption("🟢 01 · 출발")
                        st.markdown(f"**{trip_origin['장소명']}**")
                        st.caption(f"{origin_mode} · {trip_origin['상세']}")
                with route_cols[1]:
                    st.markdown("<div style='text-align:center;padding-top:38px;font-size:22px'>→</div>", unsafe_allow_html=True)
                with route_cols[2]:
                    with st.container(border=True):
                        st.caption("🔁 02 · 환승")
                        st.markdown(f"**{transfer_place['장소명']}**")
                        st.caption(f"갈아탈 수단: {destination_mode}")
                        st.caption(str(transfer_place["상세"]))
                with route_cols[3]:
                    st.markdown("<div style='text-align:center;padding-top:38px;font-size:22px'>→</div>", unsafe_allow_html=True)
                with route_cols[4]:
                    with st.container(border=True):
                        st.caption("🏁 03 · 도착")
                        st.markdown(f"**{trip_destination['장소명']}**")
                        st.caption(f"{destination_mode} · {trip_destination['상세']}")

                # 환승 장소 바로 아래에 핵심 이동 정보를 크게 노출
                with st.container(border=True):
                    st.markdown("#### 🚍 환승 지점까지 이동 정보")
                    metric_cols = st.columns(2)
                    metric_cols[0].metric("예상 환승 거리", format_distance(transfer_distance))
                    metric_cols[1].metric("예상 소요시간", f"약 {transfer_travel_minutes:02d}분 소요 예상")
                    average_speed = "시속 15km" if origin_mode == "버스" else "시속 30km"
                    st.caption(
                        f"{origin_mode} 기준 가정 평균 속도({average_speed})로 계산한 참고값입니다. "
                        "좌표상 직선거리를 사용하며 실제 노선 경로·정차·대기·교통 정체는 반영되지 않습니다."
                    )

                later_cols = st.columns(2)
                later_cols[0].metric("환승 지점 → 도착지 직선거리", format_distance(transfer_to_destination))
                later_cols[1].metric("도착지까지 도보 환산 참고", f"약 {estimate_walk_minutes(transfer_to_destination)}분")

                # 확률은 실제 통계가 아닌 반복 가능한 시뮬레이션 추정값입니다.
                seed_text = f"{trip_origin['장소명']}_{trip_destination['장소명']}_{transfer_place['장소명']}_transfer"
                seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
                simulated_wait_minutes = 4 + (seed % 9)  # 다음 차량 대기 4~12분 가정
                safety_buffer = 2
                margin = simulated_wait_minutes - transfer_travel_minutes - safety_buffer
                base_probability = 92 if margin >= 5 else 84 if margin >= 3 else 72 if margin >= 1 else 52 if margin >= 0 else 28

                congestion_penalty = 0
                if destination_mode == "지하철":
                    congestion_info = get_subway_congestion(transfer_place["장소명"], transfer_place["상세"])
                    if congestion_info["average"] >= 80:
                        congestion_penalty = 8
                    elif congestion_info["average"] >= 60:
                        congestion_penalty = 4
                else:
                    matching_bus = bus_df[bus_df["ARS_ID"].astype(str) == str(transfer_place.get("ARS_ID", ""))]
                    if not matching_bus.empty:
                        congestion = get_sample_congestion(str(matching_bus.iloc[0]["노선명"]))
                        if congestion["name"] == "매우 혼잡":
                            congestion_penalty = 8
                        elif congestion["name"] == "혼잡":
                            congestion_penalty = 4

                probability = max(5, min(98, base_probability - congestion_penalty))
                if probability >= 80:
                    status, message, status_color = "🟢 여유", "천천히 이동하셔도 충분합니다", "green"
                elif probability >= 60:
                    status, message, status_color = "🟡 가능", "정상 속도로 이동하시면 탈 수 있어요", "orange"
                elif probability >= 40:
                    status, message, status_color = "🟠 못 탈지도 몰라요", "만차 변수 주의, 다음 차까지 고려 필요", "orange"
                else:
                    status, message, status_color = "🔴 천천히 가는게 좋겠어요", "무리하게 뛰지 마시고 다음 차를 노리세요", "red"

                st.markdown("#### ⏱️ 환승 성공 가능성")
                with st.container(border=True):
                    probability_cols = st.columns([1, 2], gap="large")
                    with probability_cols[0]:
                        st.metric("환승 가능성 · 추정", f"{probability}%")
                    with probability_cols[1]:
                        st.markdown(f"### {status}")
                        st.write(message)
                        st.progress(probability / 100)
                    st.info("초기 프로토타입의 시뮬레이션 추정값입니다. 실제 탑승 성공률이나 실시간 운행정보가 아닙니다.")
                    st.caption(
                        f"계산 가정: 다음 차량 대기 {simulated_wait_minutes}분, {origin_mode} 기준 이동 {transfer_travel_minutes}분, "
                        f"안전 여유 {safety_buffer}분, 혼잡도 보정 -{congestion_penalty}%p. "
                        "차량 지연·실제 만차·승강장 이동·엘리베이터 대기는 반영되지 않습니다."
                    )

                with st.expander("추천 후보 및 계산 기준 자세히 보기"):
                    st.write(
                        f"현재 선택한 환승 후보는 **{transfer_place['장소명']}**입니다. "
                        "후보는 출발지와 도착지까지의 직선거리 합이 짧은 순서로 정렬했습니다. "
                        "실제 노선이 연결되는지 또는 해당 장소에서 실제 환승이 가능한지는 검증되지 않았습니다."
                    )
