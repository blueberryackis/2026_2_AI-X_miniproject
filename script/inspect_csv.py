
import pandas as pd
from pathlib import Path

# 프로젝트 내부 CSV 파일 전체 검색
BASE_DIR = Path(__file__).resolve().parent
csv_files = list(BASE_DIR.rglob("*.csv"))

report = []

for file in csv_files:
    try:
        # 한글 인코딩 자동 대응
        df = None

        for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
            try:
                df = pd.read_csv(
                    file,
                    encoding=encoding,
                    low_memory=False
                )
                break
            except UnicodeDecodeError:
                continue

        if df is None:
            raise ValueError("파일 인코딩을 확인할 수 없습니다.")

        report.append("=" * 70)
        report.append(f"파일명: {file.name}")
        report.append(f"경로: {file}")
        report.append(f"행 개수: {len(df)}")
        report.append(f"열 개수: {len(df.columns)}")

        report.append("\n[컬럼 이름]")
        report.append(str(list(df.columns)))

        report.append("\n[데이터 형식]")
        report.append(str(df.dtypes))

        report.append("\n[데이터 샘플 5개]")
        report.append(
            df.head(5).to_string(
                index=False,
                max_cols=15,
                max_colwidth=80
            )
        )

        report.append("\n[빈 데이터 개수]")
        report.append(str(df.isnull().sum()))

        print(f"분석 완료: {file.name}")

    except Exception as e:
        report.append(f"\n분석 실패: {file.name}")
        report.append(str(e))

# 분석 결과 저장
output = BASE_DIR / "CSV_ANALYSIS.txt"
output.write_text("\n".join(report), encoding="utf-8")

print("\n전체 분석 완료!")
print(f"결과 파일: {output}")
