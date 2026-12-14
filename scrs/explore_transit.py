
import pandas as pd
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"


def read_csv(filename):

    path = DATA_DIR / filename

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:

        try:
            df = pd.read_csv(
                path,
                encoding=encoding,
                low_memory=False
            )

            print("인코딩:", encoding)

            return df

        except UnicodeDecodeError:
            continue

    raise ValueError(f"파일 읽기 실패: {filename}")


def explore(df, name):

    print("\n" + "=" * 60)
    print(name)
    print("=" * 60)

    print("\n데이터 크기:")
    print(df.shape)

    print("\n컬럼:")
    print(df.columns.tolist())

    print("\n데이터 예시:")
    print(df.head(10).to_string(index=False))

    print("\n자료형:")
    print(df.dtypes)

    print("\n결측치:")
    print(df.isnull().sum())

    print("\n중복 행:")
    print(df.duplicated().sum())


subway_stations = read_csv("subway_stations.csv")
subway_links = read_csv("subway_links.csv")

bus_master = read_csv(
    "서울시 노선 정류장마스터 정보.csv"
)

explore(subway_stations, "지하철 역사 정보")
explore(subway_links, "지하철 역간 이동 정보")
explore(bus_master, "버스 노선 정류장마스터 정보")


print("\n===== 지하철 추가 검증 =====")

print("\n호선별 역사 개수:")
print(subway_stations.groupby("호선").size())

print("\n호선별 역간 이동 데이터 개수:")
print(subway_links.groupby("호선").size())

# 동일 호선에서 중복 등장하는 역
duplicates = subway_links[
    subway_links.duplicated(
        subset=["호선", "역명"],
        keep=False
    )
]

print("\n역간 이동 데이터 내 중복 역사:")
print(duplicates.to_string(index=False))

# 역사 정보에 없는 역
matched = subway_links.merge(
    subway_stations[["호선", "역명"]],
    on=["호선", "역명"],
    how="left",
    indicator=True
)

print("\n역사 정보와 매칭되지 않는 역:")
print(
    matched[matched["_merge"] == "left_only"]
    .to_string(index=False)
)

# 구간거리 또는 소요시간이 0인 역
print("\n구간 시작점 후보:")
print(
    subway_links[
        (subway_links["역간거리(km)"] == 0)
        | (subway_links["소요시간"] == "00:00")
    ].to_string(index=False)
)

# 호선별 역 연결 순서
print("\n호선별 역사 순서:")

for line, group in subway_links.groupby("호선"):

    group = group.sort_values("연번")

    print(f"\n{line}호선:")
    print(" -> ".join(group["역명"]))



print("\n===== 버스 구간거리 검증 =====")

bus_routes = pd.read_excel(
    DATA_DIR / "bus_routes.xlsx"
)

bus_routes = bus_routes.sort_values(
    ["ROUTE_ID", "순번"]
).copy()

bus_routes["이전_순번"] = (
    bus_routes.groupby("ROUTE_ID")["순번"].shift(1)
)

# 이동 간선에 해당하는 도착 정류장만 선택
bus_segments = bus_routes[
    bus_routes["순번"]
    == bus_routes["이전_순번"] + 1
].copy()

bus_segments = bus_segments.rename(columns={
    "ROUTE_ID": "노선_ID",
    "NODE_ID": "정류장_ID",
    "순번": "정류장_순서"
})

distance_keys = [
    "노선_ID",
    "정류장_ID",
    "정류장_순서"
]

print("\n구간거리 데이터 Key 중복:")
print(bus_master.duplicated(distance_keys).sum())

# 동일 Key에 서로 다른 거리가 있는 경우 제외
distance_lookup = bus_master.groupby(
    distance_keys
)["링크_구간거리(m)"].agg(["first", "nunique"])

distance_lookup = (
    distance_lookup[distance_lookup["nunique"] == 1]
    .reset_index()
    .rename(columns={"first": "링크_구간거리(m)"})
)

merged = bus_segments.merge(
    distance_lookup,
    on=distance_keys,
    how="left",
    validate="many_to_one"
)

valid = merged["링크_구간거리(m)"] > 0

print("\n전체 이동 구간:", len(merged))
print("유효한 거리 매칭:", valid.sum())
print("매칭률:", valid.mean() * 100)

print("\n거리 데이터 분포:")
print(merged["링크_구간거리(m)"].describe())

print("\n거리 미확보 구간:")
print(
    merged.loc[~valid, distance_keys]
    .head(10)
    .to_string(index=False)
)

print("\n753번 실제 구간거리:")

print(
    merged[merged["노선_ID"] == 100100118][
        [
            "정류장_순서",
            "정류소명",
            "링크_구간거리(m)"
        ]
    ].head(20).to_string(index=False)
)

print("\n===== 지하철 분기 구간 확인 =====")

branch_rows = subway_links[
    subway_links["역명"].str.strip().isin([
        "성수",
        "시청",
        "용답",
        "신설동",
        "신도림",
        "도림천",
        "강동",
        "하남검단산",
        "둔촌동",
        "응암",
        "역촌",
        "구산",
        "새절"
    ])
    & subway_links["호선"].isin([2, 5, 6])
]

print(branch_rows.to_string(index=False))


print("\n===== 역사 좌표 역명 확인 =====")

print(
    subway_stations[
        subway_stations["역명"].str.contains(
            "서울|미아|신내|뚝섬|자양|이수|총신|암사"
        )
    ].to_string(index=False)
)


print("\n===== 8호선 역사 전체 =====")

print(
    subway_stations[
        subway_stations["호선"] == 8
    ].to_string(index=False)
)


print("\n===== 역사 고유 코드 중복 =====")

print(
    subway_stations.duplicated(
        ["호선", "고유역번호(외부역코드)"]
    ).sum()
)