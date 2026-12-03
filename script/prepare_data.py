
import pandas as pd
from pathlib import Path

# 프로젝트 경로
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data" / "csv"
OUTPUT_DIR = BASE_DIR / "data" / "processed"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# 한글 CSV 읽기
def read_csv_safely(path, **kwargs):
    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
        try:
            return pd.read_csv(
                path,
                encoding=encoding,
                low_memory=False,
                **kwargs
            )
        except UnicodeDecodeError:
            continue

    raise ValueError(f"파일 인코딩 오류: {path.name}")


# ID 형식 통일
def normalize_id(series):
    return (
        series.astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )


print("===== 데이터 정리 시작 =====")

# 1. 버스 정류장 데이터
stop_file = DATA_DIR / "bus._stop_시내버스 단독 정류장.csv"

stops = read_csv_safely(
    stop_file,
    dtype={"ARS-ID": "string"}
)

# 실제 필요한 컬럼만 선택
stop_columns = [
    "기준일",
    "ARS-ID",
    "정류소명",
    "공항",
    "마을",
    "간선",
    "지선",
    "순환",
    "광역",
    "전체",
    "자치구"
]

stop_columns = [
    col for col in stop_columns
    if col in stops.columns
]

clean_stops = stops[stop_columns].copy()

clean_stops = clean_stops.rename(
    columns={"ARS-ID": "ARS_ID"}
)

clean_stops["ARS_ID"] = normalize_id(
    clean_stops["ARS_ID"]
)

clean_stops = clean_stops.dropna(
    subset=["ARS_ID", "정류소명"]
)

clean_stops = clean_stops.drop_duplicates(
    subset=["ARS_ID"]
)

# 2. 버스 노선 데이터
route_file = DATA_DIR / "bus_routes.csv_Data.csv"

routes = read_csv_safely(
    route_file,
    dtype={
        "ARS_ID": "string",
        "ROUTE_ID": "string",
        "NODE_ID": "string"
    }
)

routes["ARS_ID"] = normalize_id(
    routes["ARS_ID"]
)

routes["노선명"] = routes["노선명"].astype("string").str.strip()
routes["정류소명"] = routes["정류소명"].astype("string").str.strip()

# 필요한 컬럼만 선택
route_columns = [
    "ROUTE_ID",
    "노선명",
    "순번",
    "NODE_ID",
    "ARS_ID",
    "정류소명",
    "X좌표",
    "Y좌표"
]

clean_routes = routes[route_columns].copy()

clean_routes = clean_routes.dropna(
    subset=["ARS_ID", "노선명"]
)

# 3. 정류장과 노선 연결
joined = pd.merge(
    clean_routes,
    clean_stops,
    on="ARS_ID",
    how="left",
    suffixes=("_노선", "_정류장")
)

# 4. 결과 저장
clean_stops.to_csv(
    OUTPUT_DIR / "clean_bus_stops.csv",
    index=False,
    encoding="utf-8-sig"
)

clean_routes.to_csv(
    OUTPUT_DIR / "clean_bus_routes.csv",
    index=False,
    encoding="utf-8-sig"
)

joined.to_csv(
    OUTPUT_DIR / "bus_route_stop_joined.csv",
    index=False,
    encoding="utf-8-sig"
)

# 5. 연결 결과 확인
matched = joined["정류소명_정류장"].notna().sum()

print("\n===== 정리 결과 =====")
print("정류장 데이터:", len(clean_stops))
print("노선 데이터:", len(clean_routes))
print("전체 연결 행:", len(joined))
print("정류장 정보 연결 성공:", matched)
print("정류장 정보 연결 실패:", len(joined) - matched)

print("\n저장 위치:", OUTPUT_DIR)
print("===== 작업 완료 =====")
