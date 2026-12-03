
import pandas as pd
from pathlib import Path
import re

# 프로젝트 폴더 기준 경로
data_folder = Path("data")

# 엑셀 원본 폴더
source_folder = data_folder / "raw_data"

# CSV 저장 폴더
output_folder = data_folder / "csv"
output_folder.mkdir(parents=True, exist_ok=True)

# 원본 엑셀 파일 검색
excel_files = list(source_folder.glob("*.xlsx"))

if not excel_files:
    print("엑셀 파일을 찾을 수 없습니다.")
    print(f"확인한 경로: {source_folder.resolve()}")

for file in excel_files:

    # 엑셀 임시 파일 제외
    if file.name.startswith("~$"):
        continue

    try:
        print(f"\n변환 시작: {file.name}")

        # 엑셀 시트 목록 확인
        excel = pd.ExcelFile(file, engine="openpyxl")

        for sheet in excel.sheet_names:

            # 시트 데이터 읽기
            df = pd.read_excel(
                file,
                sheet_name=sheet,
                dtype=str,
                engine="openpyxl"
            )

            # 파일명에 사용할 수 없는 문자 제거
            safe_sheet = re.sub(r'[\\/:*?"<>|]', "_", sheet)

            # CSV 파일명 생성
            output_name = f"{file.stem}_{safe_sheet}.csv"
            output_path = output_folder / output_name

            # UTF-8 BOM 인코딩으로 저장
            df.to_csv(
                output_path,
                index=False,
                encoding="utf-8-sig"
            )

            print(f"변환 완료: {output_path}")

    except Exception as e:
        print(f"변환 실패: {file.name}")
        print(f"오류 내용: {e}")

print("\n모든 엑셀 변환 작업 종료!")
