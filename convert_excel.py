
import pandas as pd
from pathlib import Path

# 엑셀 파일이 들어 있는 폴더
data_folder = Path("data")

# CSV 저장 폴더
output_folder = data_folder / "csv"
output_folder.mkdir(exist_ok=True)

# 엑셀 파일 전체 검색
excel_files = list(data_folder.glob("*.xlsx"))

for file in excel_files:
    try:
        excel = pd.ExcelFile(file)

        # 엑셀 내부 시트별 변환
        for sheet in excel.sheet_names:
            df = pd.read_excel(file, sheet_name=sheet)

            # 파일명과 시트명을 조합
            output_name = f"{file.stem}_{sheet}.csv"
            output_path = output_folder / output_name

            df.to_csv(
                output_path,
                index=False,
                encoding="utf-8-sig"
            )

            print(f"변환 완료: {output_name}")

    except Exception as e:
        print(f"변환 실패: {file.name} / {e}")

print("\n모든 엑셀 파일 변환 작업 종료!")
