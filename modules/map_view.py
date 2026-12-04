"""Folium 지도와 버스·지하철 마커 렌더링."""
import html
import folium
import streamlit as st
from streamlit_folium import st_folium


def add_bus_markers(map_obj, data):
    """버스 정류장 DataFrame을 지도에 마커로 추가합니다."""
    for _, row in data.iterrows():
        name = html.escape(str(row["표시정류장명"]))
        ars = html.escape(str(row.get("ARS_ID", "")))
        folium.Marker([row["Y좌표"], row["X좌표"]], tooltip=f"버스 | {name}",
            popup=f"<b>{name}</b><br>정류장 번호: {ars}",
            icon=folium.Icon(color="blue", icon="bus", prefix="fa")).add_to(map_obj)


def add_subway_markers(map_obj, data):
    """지하철역 DataFrame을 지도에 마커로 추가합니다."""
    for _, row in data.iterrows():
        name = html.escape(str(row["역명"]))
        line = html.escape(str(row["노선명"]))
        folium.Marker([row["위도"], row["경도"]], tooltip=f"지하철 | {name} ({line})",
            popup=f"<b>{name}</b><br>노선: {line}",
            icon=folium.Icon(color="purple", icon="subway", prefix="fa")).add_to(map_obj)


def render_map_view(has_gps, user_lat, user_lon, transport_mode, mode_bus, mode_subway, nearby_bus, nearby_subway):
    """GPS 위치와 선택된 교통수단에 따라 주변 마커 지도를 렌더링합니다."""
    st.divider()
    st.header("🗺️ 대중교통 주변 지도")
    if not has_gps:
        st.info("GPS 위치를 확인하면 현재 위치를 중심으로 주변 지도와 교통수단 마커를 표시합니다.")
    else:
        map_obj = folium.Map(location=[user_lat, user_lon], zoom_start=15, control_scale=True)
        folium.Marker([user_lat, user_lon], tooltip="현재 위치", popup="현재 GPS 위치",
            icon=folium.Icon(color="red", icon="user", prefix="fa")).add_to(map_obj)
        if mode_bus:
            add_bus_markers(map_obj, nearby_bus.head(10))
        if mode_subway:
            add_subway_markers(map_obj, nearby_subway.head(10))
        st.caption("빨강: 현재 위치 / 파랑: 버스 정류장 / 보라: 지하철역")
        st_folium(map_obj, width=None, height=560, key=f"transport_map_{transport_mode}")
