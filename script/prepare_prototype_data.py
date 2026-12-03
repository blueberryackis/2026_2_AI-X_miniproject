
from pathlib import Path
import pandas as pd

# 프로젝트 경로
BASE_DIR = Path(__file__).resolve().parent

# 원본 데이터
INPUT_FILE = BASE_DIR / "data" / "processed" / "bus_route_stop_joined.csv"

# 프로토타입 데이터 저장 폴더
OUTPUT_DIR = BASE_DIR / "data" / "prototype"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "prototype_bus_data.csv"


def main():
    print("프로토타입 데이터 준비 시작...")

    # 데이터 불러오기
    df = pd.read_csv(INPUT_FILE, encoding="utf-8-sig")

    # 정류장 연결에 성공한 행만 선택
    df = df.dropna(subset=["정류소명_정류장"])

    # 정류장 이름과 노선명 정리
    df["노선명"] = df["노선명"].astype("string").str.strip()
    df["정류소명_노선"] = df["정류소명_노선"].astype("string").str.strip()
    df["정류소명_정류장"] = df["정류소명_정류장"].astype("string").str.strip()

    # 정류장 좌표가 없는 데이터 제외
    df["X좌표"] = pd.to_numeric(df["X좌표"], errors="coerce")
    df["Y좌표"] = pd.to_numeric(df["Y좌표"], errors="coerce")
    df = df.dropna(subset=["X좌표", "Y좌표"])

    # 노선별 정류장 순서대로 정렬
    df["순번"] = pd.to_numeric(df["순번"], errors="coerce")
    df = df.dropna(subset=["순번"])
    df = df.sort_values(["노선명", "순번"])

    # 저장
    df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    print("\n===== 프로토타입 데이터 준비 완료 =====")
    print(f"최종 데이터 행 수: {len(df):,}")
    print(f"노선 종류 수: {df['노선명'].nunique():,}")
    print(f"정류장 수: {df['ARS_ID'].nunique():,}")
    print(f"좌표 누락 수: {df[['X좌표', 'Y좌표']].isna().any(axis=1).sum():,}")
    print(f"\n저장 위치: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
