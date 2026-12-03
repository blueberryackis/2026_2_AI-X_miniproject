
import pandas as pd
from pathlib import Path

# 파일 경로
official_path = Path("data/raw_data/subway_station_official.csv")
prototype_path = Path("data/prototype/prototype_subway_data.csv")

# CSV 안전하게 읽기
def read_csv_safely(path):
    for encoding in ["utf-8-sig", "cp949", "euc-kr", "utf-8"]:
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError:
            continue

    raise ValueError(f"CSV 인코딩 확인 필요: {path}")


print("지하철 공식 데이터 연결 시작!")

# 데이터 불러오기
official = read_csv_safely(official_path)
prototype = read_csv_safely(prototype_path)

# 필요한 공식 컬럼 확인
required_columns = [
    "외구간_역_수",
    "역한글명칭",
    "호선명칭",
    "환승역X좌표",
    "환승역Y좌표"
]

for column in required_columns:
    if column not in official.columns:
        raise ValueError(f"공식 데이터에 컬럼이 없습니다: {column}")

# 역명과 노선명 정리
def normalize(value):
    if pd.isna(value):
        return ""

    value = str(value).strip().replace(" ", "")

    # 역명 뒤에 붙은 부역명 제거
    if "(" in value:
        value = value.split("(")[0]

    return value

prototype["역명_비교"] = prototype["역명"].apply(normalize)
prototype["노선명_비교"] = prototype["노선명"].apply(normalize)

official["역명_비교"] = official["역한글명칭"].apply(normalize)
official["노선명_비교"] = official["호선명칭"].apply(normalize)

# 공식 좌표 숫자 변환
official["환승역X좌표"] = pd.to_numeric(
    official["환승역X좌표"], errors="coerce"
)

official["환승역Y좌표"] = pd.to_numeric(
    official["환승역Y좌표"], errors="coerce"
)

# 필요한 공식 데이터만 추출
official_data = official[
    [
        "역명_비교",
        "노선명_비교",
        "외구간_역_수",
        "환승역X좌표",
        "환승역Y좌표"
    ]
].copy()

# 중복된 역-노선 조합 확인
duplicates = official_data.duplicated(
    subset=["역명_비교", "노선명_비교"],
    keep=False
)

if duplicates.any():
    print("\n주의: 공식 데이터에 중복된 역-노선 조합이 있습니다.")
    print(
        official_data.loc[
            duplicates,
            ["역명_비교", "노선명_비교"]
        ].to_string(index=False)
    )

# 중복 조합은 첫 번째 자료 사용
official_data = official_data.drop_duplicates(
    subset=["역명_비교", "노선명_비교"]
)

# 기존 데이터와 공식 데이터 연결
result = prototype.merge(
    official_data,
    on=["역명_비교", "노선명_비교"],
    how="left"
)

# 공식 좌표가 있는 경우에만 교체
matched = (
    result["환승역X좌표"].notna()
    & result["환승역Y좌표"].notna()
)

result.loc[matched, "경도"] = result.loc[
    matched, "환승역X좌표"
]

result.loc[matched, "위도"] = result.loc[
    matched, "환승역Y좌표"
]

# 공식 역번호 추가
result["공식역번호"] = result["외구간_역_수"]

# 좌표 출처 표시
result["데이터구분"] = "기존 테스트 좌표 (공식 데이터 미매칭)"

result.loc[
    matched, "데이터구분"
] = "서울 지하철 공식 좌표 연결"

# 불필요한 비교 컬럼 제거
result = result.drop(
    columns=[
        "역명_비교",
        "노선명_비교",
        "외구간_역_수",
        "환승역X좌표",
        "환승역Y좌표"
    ]
)

# 결과 저장
result.to_csv(
    prototype_path,
    index=False,
    encoding="utf-8-sig"
)

# 결과 출력
print("\n========== 좌표 연결 결과 ==========")
print(f"전체 테스트 역: {len(result)}개")
print(f"공식 좌표 연결: {matched.sum()}개")
print(f"미매칭 역: {(~matched).sum()}개")

if (~matched).any():
    print("\n공식 데이터에서 찾지 못한 역:")
    print(
        result.loc[
            ~matched,
            ["노선명", "역명"]
        ].to_string(index=False)
    )

print("\n최종 CSV 저장 완료!")
print(prototype_path)
