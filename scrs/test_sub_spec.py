
import pandas as pd

from pathlib import Path
from collect_subway_timetable import get_timetable


DATA_DIR = Path(__file__).resolve().parent / "data"

stations = pd.read_csv(
    DATA_DIR / "subway_stations.csv",
    encoding="cp949",
    dtype=str
)

station_mapping = pd.read_csv(
    DATA_DIR / "subway_station_mapping.csv",
    encoding="utf-8-sig",
    dtype=str
)

station_mapping["line"] = (
    station_mapping["line"].astype(int)
)
stations["line"] = (
    stations["호선"]
    .str.extract(r"(\d+)")[0]
    .astype(int)
)

stations["name"] = stations["역명"].str.strip()


# 테스트할 인접 역사
TEST_SEGMENTS = {
    2: [
        ("성수", "건대입구"),
        ("성수", "용답"),
        ("신도림", "문래"),
        ("신도림", "도림천")
    ],

    5: [
        ("강동", "길동"),
        ("강동", "둔촌동")
    ],

    6: [
        ("응암", "역촌"),
        ("역촌", "불광"),
        ("불광", "독바위"),
        ("독바위", "연신내"),
        ("연신내", "구산"),
        ("구산", "응암"),
        ("응암", "새절")
    ]
}


def time_to_seconds(value):

    if pd.isna(value):
        return None

    try:

        h, m, s = map(int, str(value).split(":"))

        if h < 0 or not 0 <= m < 60 or not 0 <= s < 60:
            return None

        return h * 3600 + m * 60 + s

    except (ValueError, TypeError):

        return None


# 동일 역사 API 중복 호출 방지
cache = {}



def load_station(line, name):

    key = (line, name)

    if key in cache:
        return cache[key]

    matched = station_mapping[
        (station_mapping["line"] == line)
        & (station_mapping["station_name"] == name)
        & (station_mapping["match_status"] == "matched")
    ]

    if len(matched) != 1:
        raise ValueError(
            f"역사 매칭 실패: {line}호선 {name}"
        )

    original_code = matched.iloc[0]["original_code"]
    station_cd = matched.iloc[0]["station_cd"]
    code = matched.iloc[0]["fr_code"]

    print(f"\n===== {line}호선 {name} =====")
    print("기존 그래프 코드:", original_code)
    print("공식 내부역코드:", station_cd)
    print("공식 외부역코드:", code)

    # 상행·하행 데이터 저장용 리스트
    frames = []

    for direction in [1, 2]:

        df = get_timetable(
            station_code=code,
            day_type=1,
            direction=direction
        )

        if df.empty:
            print(f"방향 {direction}: 응답 데이터 없음")
            continue

        # API 응답의 역사 코드 검증
        returned_codes = set(
            df["STATION_CD"].astype(str).str.strip()
        )

        if returned_codes != {station_cd}:
            raise ValueError(
                f"API 역사 불일치: {name} "
                f"| 예상: {station_cd} "
                f"| 응답: {returned_codes}"
            )

        df = df.copy()

        df["request_direction"] = direction

        df["arrival_seconds"] = (
            df["ARRIVETIME"].apply(time_to_seconds)
        )

        df["departure_seconds"] = (
            df["LEFTTIME"].apply(time_to_seconds)
        )

        print(
            f"방향 {direction}",
            "| 열차 수:", len(df),
            "| 열차번호 중복:",
            df["TRAIN_NO"].duplicated().sum()
        )

        # 각 방향의 데이터를 반복문 내부에서 저장
        frames.append(df)

    if not frames:
        raise ValueError(f"시간표 조회 실패: {name}")

    combined = pd.concat(
        frames,
        ignore_index=True
    )

    combined = combined.dropna(
        subset=["TRAIN_NO"]
    )

    duplicates = combined[
        combined["TRAIN_NO"].duplicated(keep=False)
    ]

    print("전체 시간표:", len(combined))
    print("고유 열차번호:", combined["TRAIN_NO"].nunique())
    print("중복 열차번호 행:", len(duplicates))

    if not duplicates.empty:

        print("\n[중복 열차번호 예시]")

        print(
            duplicates[[
                "TRAIN_NO",
                "ARRIVETIME",
                "LEFTTIME",
                "SUBWAYSNAME",
                "SUBWAYENAME",
                "INOUT_TAG"
            ]].head(12).to_string(index=False)
        )

    cache[key] = combined

    return combined



# 두 역사 사이의 동일 열차 연결 확인
def compare_segment(line, start, end):

    first = load_station(line, start).copy()
    second = load_station(line, end).copy()

    # 각 도착 기록에 고유 ID 부여
    second["event_id_to"] = range(len(second))

    matched = first.merge(
        second,
        on="TRAIN_NO",
        suffixes=("_from", "_to")
    )

    print(f"\n===== 구간 검증: {line}호선 {start} -> {end} =====")

    print(
        "공통 열차번호 수:",
        matched["TRAIN_NO"].nunique()
    )

    # 출발역 출발시간부터 도착역 도착시간까지
    matched["travel_time"] = (
        matched["arrival_seconds_to"]
        - matched["departure_seconds_from"]
    )

    # 인접역 이동시간이 양수이고 15분 이하인
    # 연결을 우선 확인하는 진단용 조건
    valid = matched[
        matched["travel_time"].between(1, 900)
        & (matched["departure_seconds_from"] > 0)
        & (matched["arrival_seconds_to"] > 0)
    ].copy()

    print("중복 제거 전 연결 수:", len(valid))

    valid = (
        valid
        .sort_values("travel_time")
        .drop_duplicates(
            subset=["event_id_to"],
            keep="first"
        )
    )

    print("중복 제거 후 연결 수:", len(valid))


    print("시간상 연결 가능 행:", len(valid))

    print(
        "시간상 연결 가능 열차:",
        valid["TRAIN_NO"].nunique()
    )

    if valid.empty:
        return

    print(
        "이동시간 중앙값:",
        valid["travel_time"].median(),
        "초"
    )

    print("\n[방향 조합별 연결 수]")

    print(
        valid.groupby([
            "request_direction_from",
            "request_direction_to"
        ]).size().to_string()
    )

    print("\n[종착역별 연결 수]")

    print(
        valid["SUBWAYENAME_from"]
        .value_counts()
        .to_string()
    )

    print("\n[마지막 연결 열차 3개]")

    print(
        valid.sort_values("departure_seconds_from")
        .tail(3)[[
            "TRAIN_NO",
            "LEFTTIME_from",
            "ARRIVETIME_to",
            "travel_time",
            "SUBWAYENAME_from",
            "SUBWAYENAME_to"
        ]].to_string(index=False)
    )


if __name__ == "__main__":

    compare_segment(6, "응암", "새절")
