"""서울시 역사마스터·버스정류소 CSV에서 종로·중구 안의 역과 정류장만 뽑아 앱용 파일을 만든다.

사용법 (원본 CSV를 바꿨을 때만 다시 실행):
    python prepare_places.py

필요한 파일 (서울 열린데이터광장에서 받은 그대로):
    서울시 역사마스터 정보.csv
    서울시 버스정류소 위치정보.csv
결과: data/stations.csv, data/bus_stops.csv  (이 두 파일만 깃허브에 올리면 돼요)
"""
import re

import numpy as np
import pandas as pd

STATION_SRC = "서울시 역사마스터 정보.csv"
BUS_SRC = "서울시 버스정류소 위치정보.csv"
SUBWAY_LINES = ["1호선", "2호선", "3호선", "4호선", "5호선", "6호선"]
STATION_NEAR = 100   # 도보망에서 이 거리(m) 안에 있는 역만 쓴다
BUS_NEAR = 60        # 정류장은 더 엄격하게 (구 경계 바깥 정류장 제외)


def read(path):
    try:
        return pd.read_csv(path, encoding="cp949")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="utf-8-sig")


nodes = pd.read_csv("data/nodes.csv")
n_lat, n_lon = nodes["lat"].to_numpy(), nodes["lon"].to_numpy()
box = (n_lat.min(), n_lat.max(), n_lon.min(), n_lon.max())


def gap(lat, lon):
    """가장 가까운 도보 노드까지 거리(m)."""
    return float(np.sqrt(((n_lat - lat) * 111000) ** 2 + ((n_lon - lon) * 88000) ** 2).min())


def inside(df, lat, lon, near):
    df = df[df[lat].between(box[0], box[1]) & df[lon].between(box[2], box[3])].copy()
    df["gap"] = [gap(a, o) for a, o in zip(df[lat], df[lon])]
    return df[df["gap"] <= near]


# ---------------------------------------------------------------- 지하철역
st = read(STATION_SRC)
st = st[st["호선"].isin(SUBWAY_LINES)]
st = inside(st, "위도", "경도", STATION_NEAR)
# '광화문(세종문화회관)' → 이름 '광화문', 별칭 '세종문화회관'
st["name"] = [re.sub(r"\(.*\)", "", n).strip() for n in st["역사명"]]
st["alias"] = [(re.search(r"\((.*)\)", n) or [None, ""])[1] for n in st["역사명"]]
stations = (st.groupby("name")
            .agg(lat=("위도", "mean"), lon=("경도", "mean"),
                 lines=("호선", lambda s: "|".join(sorted(set(s)))),
                 alias=("alias", "first"))
            .reset_index())
stations.to_csv("data/stations.csv", index=False)

# ---------------------------------------------------------------- 버스정류장
bus = read(BUS_SRC)
bus = bus[bus["정류소 타입"] != "한강선착장"]
bus = inside(bus, "Y좌표", "X좌표", BUS_NEAR)
bus = (bus.rename(columns={"정류소명": "name", "Y좌표": "lat", "X좌표": "lon", "정류소번호": "stop_no"})
       .drop_duplicates("name")[["name", "lat", "lon", "stop_no"]])
bus.to_csv("data/bus_stops.csv", index=False)

print(f"지하철역 {len(stations)}개, 버스정류장 {len(bus)}개 저장 완료 (data/ 폴더)")
