"""CSV 데이터 로드와 화면용 데이터 전처리."""
from pathlib import Path
import pandas as pd
import streamlit as st
from .utils import read_csv_safely, get_stop_name


@st.cache_data
def load_bus_data(data_file: str | Path) -> pd.DataFrame:
    """버스 원본 CSV를 읽고 좌표·필수 컬럼을 정리한 DataFrame을 반환합니다."""
    data = read_csv_safely(Path(data_file))
    required = ["노선명", "순번", "ARS_ID", "X좌표", "Y좌표"]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"버스 CSV에 필요한 컬럼이 없습니다: {missing}")
    data["노선명"] = data["노선명"].fillna("").astype(str).str.strip()
    data["ARS_ID"] = data["ARS_ID"].fillna("").astype(str).str.strip()
    for column in ("순번", "X좌표", "Y좌표"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["순번", "X좌표", "Y좌표"]).copy()
    return data[(data["Y좌표"].between(33, 39)) & (data["X좌표"].between(124, 132))]


@st.cache_data
def load_subway_data(data_file: str | Path) -> pd.DataFrame:
    """지하철 원본 CSV를 읽고 필수 컬럼과 좌표를 정리한 DataFrame을 반환합니다."""
    data = read_csv_safely(Path(data_file))
    required = ["노선명", "역명", "위도", "경도"]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"지하철 CSV에 필요한 컬럼이 없습니다: {missing}")
    data["노선명"] = data["노선명"].fillna("").astype(str).str.strip()
    data["역명"] = data["역명"].fillna("").astype(str).str.strip()
    for column in ("위도", "경도"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["위도", "경도"]).copy()
    return data[data["위도"].between(33, 39) & data["경도"].between(124, 132)]


def prepare_transport_data(bus_df: pd.DataFrame, subway_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """노선 데이터에서 중복 정류장을 정리하고 지하철역 목록을 반환합니다."""
    bus_stops = bus_df[bus_df["ARS_ID"].ne("") & bus_df["ARS_ID"].ne("nan")].copy()
    bus_stops = bus_stops.sort_values("순번").groupby("ARS_ID", as_index=False).first()
    bus_stops["표시정류장명"] = bus_stops.apply(get_stop_name, axis=1)
    subway_stations = subway_df.drop_duplicates(subset=["노선명", "역명", "위도", "경도"]).copy()
    return bus_stops, subway_stations
