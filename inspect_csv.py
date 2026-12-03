
import pandas as pd
from pathlib import Path

file_path = Path("data/raw_data/subway_station_official.csv")

if not file_path.exists():
    print("파일을 찾을 수 없습니다.")
else:
    encodings = ["utf-8-sig", "cp949", "euc-kr", "utf-8"]

    for encoding in encodings:
        try:
            df = pd.read_csv(file_path, encoding=encoding)

            print("\nCSV 읽기 성공!")
            print("사용 인코딩:", encoding)

            print("\n전체 컬럼명:")
            print(df.columns.tolist())

            print("\n데이터 크기:")
            print(df.shape)

            print("\n데이터 상위 10개:")
            print(df.head(10).to_string(index=False))

            break

        except UnicodeDecodeError:
            continue
    else:
        print("CSV 인코딩을 확인할 수 없습니다.")
