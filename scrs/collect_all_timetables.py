
import time
import requests
import pandas as pd

from pathlib import Path

from collect_subway_timetable import (
    API_KEY,
    BASE_URL,
    SERVICE
)


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "timetable_raw"

RAW_DIR.mkdir(parents=True, exist_ok=True)

REQUEST_INTERVAL = 0.2
BATCH_SIZE = 1000

COLUMNS = [
    "LINE_NUM",
    "FR_CODE",
    "STATION_CD",
    "STATION_NM",
    "TRAIN_NO",
    "ARRIVETIME",
    "LEFTTIME",
    "ORIGINSTATION",
    "DESTSTATION",
    "SUBWAYSNAME",
    "SUBWAYENAME",
    "WEEK_TAG",
    "INOUT_TAG",
    "FL_FLAG",
    "DESTSTATION2",
    "EXPRESS_YN",
    "BRANCH_LINE"
]

session = requests.Session()


# 시간표 API 조회
def fetch_timetable(fr_code, day_type, direction):

    rows = []
    start = 1
    total = None

    while True:

        end = start + BATCH_SIZE - 1

        url = (
            f"{BASE_URL}/{API_KEY}/json/"
            f"{SERVICE}/{start}/{end}/"
            f"{fr_code}/{day_type}/{direction}/"
        )

        response = None

        # 네트워크 오류 시 최대 3회 시도
        for attempt in range(3):

            try:

                response = session.get(
                    url,
                    timeout=30
                )

                break

            except requests.RequestException:

                if attempt == 2:
                    raise RuntimeError(
                        "API 연결 실패"
                    ) from None

                time.sleep(2 ** attempt)

        if response.status_code != 200:

            raise RuntimeError(
                f"HTTP 오류: {response.status_code}"
            )

        try:
            data = response.json()

        except ValueError:
            raise RuntimeError(
                "JSON 응답 변환 실패"
            ) from None

        time.sleep(REQUEST_INTERVAL)

        # 데이터 없음과 실제 API 오류 구분
        if SERVICE not in data:

            result = data.get("RESULT", {})
            code = result.get("CODE")

            if code == "INFO-200" and start == 1:

                return pd.DataFrame(columns=COLUMNS)

            raise RuntimeError(
                f"API 응답 오류: {code}"
            )

        result = data[SERVICE]
        result_code = result.get("RESULT", {}).get("CODE")

        if result_code == "INFO-200" and start == 1:

            return pd.DataFrame(columns=COLUMNS)

        if result_code != "INFO-000":

            raise RuntimeError(
                f"API 처리 오류: {result_code}"
            )

        reported_total = int(result["list_total_count"])

        if total is None:
            total = reported_total

        elif total != reported_total:
            raise RuntimeError(
                "페이지 간 전체 데이터 수 변경"
            )

        batch = result.get("row", [])

        if not batch:

            if total == 0 and start == 1:
                return pd.DataFrame(columns=COLUMNS)

            raise RuntimeError(
                "전체 수집 전 응답이 끊겼습니다."
            )

        rows.extend(batch)

        if len(rows) >= total:
            break

        start += len(batch)

    if len(rows) != total:

        raise ValueError(
            f"데이터 개수 불일치: {len(rows)} / {total}"
        )

    return pd.DataFrame(rows)


# 응답 데이터 검증
def validate_timetable(df, station_cd, day_type, direction):

    if df.empty:
        return

    expected = {
        "STATION_CD": str(station_cd),
        "WEEK_TAG": str(day_type),
        "INOUT_TAG": str(direction)
    }

    for column, value in expected.items():

        returned = set(
            df[column].astype(str).str.strip()
        )

        if returned != {value}:

            raise ValueError(
                f"{column} 불일치 "
                f"| 예상: {value} "
                f"| 응답: {returned}"
            )


# 수집 결과 안전하게 저장
def save_csv(df, path):

    temp_path = path.with_suffix(".tmp")

    df.to_csv(
        temp_path,
        index=False,
        encoding="utf-8-sig"
    )

    temp_path.replace(path)


# 전체 시간표 수집
def collect_all():

    if not API_KEY:
        raise ValueError("API 인증키가 없습니다.")

    mapping = pd.read_csv(
        DATA_DIR / "subway_station_mapping.csv",
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False
    )

    if not mapping["match_status"].eq("matched").all():

        raise ValueError(
            "매칭되지 않은 역사가 존재합니다."
        )

    if mapping[["station_cd", "fr_code"]].eq("").any().any():

        raise ValueError(
            "역코드가 누락된 역사가 존재합니다."
        )

    total = len(mapping) * 3 * 2

    completed = 0
    skipped = 0
    downloaded = 0
    empty_count = 0

    paths = []

    for _, station in mapping.iterrows():

        line = station["line"]
        name = station["station_name"]
        original_code = station["original_code"]
        station_cd = station["station_cd"]
        fr_code = station["fr_code"]

        for day_type in [1, 2, 3]:

            for direction in [1, 2]:

                filename = (
                    f"{line}_{station_cd}_{fr_code}_"
                    f"{day_type}_{direction}.csv"
                )

                path = RAW_DIR / filename

                # 이미 수집된 데이터는 건너뜀
                if path.exists():

                    completed += 1
                    skipped += 1

                    paths.append(path)

                    continue

                try:

                    df = fetch_timetable(
                        fr_code,
                        day_type,
                        direction
                    )

                    validate_timetable(
                        df,
                        station_cd,
                        day_type,
                        direction
                    )

                    # 기존 그래프와 연결하기 위한 정보
                    df["graph_line"] = line
                    df["graph_station_code"] = original_code
                    df["graph_station_name"] = name
                    df["request_day_type"] = day_type
                    df["request_direction"] = direction

                    save_csv(df, path)

                except Exception as e:

                    print("\n===== 수집 중단 =====")
                    print("역사:", line, name)
                    print("요일:", day_type)
                    print("방향:", direction)
                    print("오류:", e)
                    print("완료:", completed, "/", total)
                    print("재실행하면 이어서 수집합니다.")

                    return

                completed += 1
                downloaded += 1

                paths.append(path)

                if df.empty:
                    empty_count += 1

                print(
                    f"[{completed}/{total}]",
                    f"{line}호선 {name}",
                    f"요일 {day_type}",
                    f"방향 {direction}",
                    f"| {len(df)}행"
                )

    print("\n===== 수집 완료 =====")

    print("전체 요청 조합:", total)
    print("이번 수집:", downloaded)
    print("기존 파일 재사용:", skipped)
    print("이번 수집 빈 응답:", empty_count)

    merge_timetables(paths)


# 수집한 시간표를 하나의 CSV로 통합
def merge_timetables(paths):

    frames = []
    empty_files = []

    for path in paths:

        df = pd.read_csv(
            path,
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False
        )

        if df.empty:

            empty_files.append(path.name)

        else:

            frames.append(df)

    if not frames:
        raise ValueError("통합할 시간표가 없습니다.")

    combined = pd.concat(
        frames,
        ignore_index=True
    )

    output_path = DATA_DIR / "subway_timetable.csv"

    save_csv(combined, output_path)

    print("\n===== 시간표 통합 완료 =====")
    print("전체 파일 수:", len(paths))
    print("빈 응답 파일 수:", len(empty_files))
    print("전체 데이터 크기:", combined.shape)
    print("저장 위치:", output_path)

    print("\n===== 호선별 시간표 행 수 =====")
    print(combined["graph_line"].value_counts().sort_index())

    print("\n===== 요일별 시간표 행 수 =====")
    print(combined["request_day_type"].value_counts())

    print("\n===== 빈 응답 파일 목록 =====")

    for filename in empty_files:
        print(filename)


if __name__ == "__main__":

    start_time = time.perf_counter()

    collect_all()

    print(
        "\n전체 실행시간:",
        round(time.perf_counter() - start_time, 2),
        "초"
    )
