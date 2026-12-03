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

# ---------------------------------------------------------------- 엘리베이터
ELEVATOR_SRC = "서울시 지하철역 엘리베이터 위치정보.csv"
ELEVATOR_NEAR = 300  # 역 이름이 비어 있는 엘리베이터는 이 거리(m) 안의 가장 가까운 역으로


def meters(lat1, lon1, lat2, lon2):
    return float(np.hypot((lat1 - lat2) * 111000, (lon1 - lon2) * 88000))


def compass(lat1, lon1, lat2, lon2):
    """역 중심(1)에서 엘리베이터(2)가 어느 쪽인지."""
    ang = (np.degrees(np.arctan2((lon2 - lon1) * 88000, (lat2 - lat1) * 111000)) + 360) % 360
    return ["북쪽", "북동쪽", "동쪽", "남동쪽", "남쪽", "남서쪽", "서쪽", "북서쪽"][int((ang + 22.5) // 45) % 8]


# 엘리베이터는 서울 전체 역에 대해 만든다 (서울 전체 길찾기에서 쓰도록)
el = read(ELEVATOR_SRC)
el["lon"], el["lat"] = zip(*(map(float, re.findall(r"[\d.]+", w)) for w in el["노드 WKT"]))
all_st = read(STATION_SRC)
all_st["name"] = [re.sub(r"\(.*\)", "", n).strip() for n in all_st["역사명"]]
all_st = all_st.groupby("name")[["위도", "경도"]].mean()
st_xy = {n: (r.위도, r.경도) for n, r in all_st.iterrows()}
all_bus = read(BUS_SRC)
b_lat, b_lon = all_bus["Y좌표"].to_numpy(), all_bus["X좌표"].to_numpy()
b_name = all_bus["정류소명"].astype(str).str.replace(" ", "").to_numpy()
rows = []
for r in el.itertuples(index=False):
    name = re.sub(r"\(.*\)", "", str(r.지하철역명)).strip()
    # 역 이름이 없거나, 적힌 역과 너무 멀면(원본 오류) 가장 가까운 역으로
    if name not in st_xy or meters(r.lat, r.lon, *st_xy[name]) > ELEVATOR_NEAR:
        d, name = min((meters(r.lat, r.lon, *xy), n) for n, xy in st_xy.items())
        if d > ELEVATOR_NEAR:
            continue
    slat, slon = st_xy[name]
    gaps = np.hypot((b_lat - r.lat) * 111000, (b_lon - r.lon) * 88000)
    k = int(gaps.argmin())
    landmark = b_name[k] if gaps[k] <= 80 else ""
    exit_no = re.search(rf"{name}역(\d+)번출구", landmark)  # '종로3가역9번출구' 정류장 → 9번 출구
    rows.append({"station": name, "lat": r.lat, "lon": r.lon,
                 "side": compass(slat, slon, r.lat, r.lon),
                 "exit": int(exit_no[1]) if exit_no else "",
                 "landmark": "" if exit_no else landmark})
elevators = pd.DataFrame(rows).drop_duplicates(["station", "lat", "lon"])
elevators.to_csv("data/elevators.csv", index=False)

print(f"지하철역 {len(stations)}개, 버스정류장 {len(bus)}개, "
      f"엘리베이터 {len(elevators)}개 저장 완료 (data/ 폴더)")
no_lift = sorted(set(stations["name"]) - set(elevators["station"]))
if no_lift:
    print("종로·중구에서 엘리베이터 위치 정보가 없는 역:", ", ".join(no_lift))
print(f"엘리베이터 정보가 있는 역 (서울 전체): {elevators['station'].nunique()}개")
