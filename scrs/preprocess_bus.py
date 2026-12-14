
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

ROUTE_PATH = DATA_DIR / "bus_routes.xlsx"

SPEED_PATH = (
    DATA_DIR / "tpss_route_section_speedh_2026.11.16-11.22.csv"
)

OUTPUT_PATH = DATA_DIR / "bus_travel_time.csv"

KEYS = [
    "노선_ID",
    "출발_정류장_ID",
    "도착_정류장_ID",
    "출발_정류장_순서",
    "도착_정류장_순서"
]

SIMPLE_KEYS = KEYS[:3]

HOUR_COLS = [
    f"운행시간_{h:02d}시"
    for h in range(24)
]


def preprocess_bus():

    # 1. 데이터 불러오기
    routes = pd.read_excel(ROUTE_PATH)

    speed = pd.read_csv(
        SPEED_PATH,
        encoding="cp949",
        low_memory=False
    )

    print("원본 운행시간 데이터:", len(speed))

    # 2. 버스 노선별 이동 구간 생성
    routes = routes.sort_values(
        ["ROUTE_ID", "순번"]
    ).copy()

    routes["다음_NODE_ID"] = (
        routes.groupby("ROUTE_ID")["NODE_ID"].shift(-1)
    )

    routes["다음_순번"] = (
        routes.groupby("ROUTE_ID")["순번"].shift(-1)
    )

    segments = routes[
        routes["다음_순번"] == routes["순번"] + 1
    ].copy()

    segments = segments.rename(columns={
        "ROUTE_ID": "노선_ID",
        "NODE_ID": "출발_정류장_ID",
        "다음_NODE_ID": "도착_정류장_ID",
        "순번": "출발_정류장_순서",
        "다음_순번": "도착_정류장_순서"
    })

    segments = segments[KEYS].astype("int64")
    segments = segments.drop_duplicates()

    print("전체 이동 구간:", len(segments))

    # 3. 우리 버스 노선에 해당하는 데이터만 유지
    speed = speed[
        speed["노선_ID"].isin(segments["노선_ID"])
    ].copy()

    print("대상 노선 운행 데이터:", len(speed))

    # 4. 완전히 동일한 중복 데이터 제거
    before = len(speed)

    speed = speed.drop_duplicates()

    print("중복 제거:", before - len(speed))

    # 5. 유효하지 않은 운행시간 처리
    time_cols = ["운행시간"] + HOUR_COLS

    speed[time_cols] = speed[time_cols].where(
        speed[time_cols] > 0
    )

    # 6. 날짜별 동일 구간 집계
    daily = speed.groupby(
        ["기준_날짜"] + KEYS,
        as_index=False
    )[time_cols].median()

    # 7. 날짜 변환 및 평일/주말 구분
    daily["date"] = pd.to_datetime(
        daily["기준_날짜"].astype(str),
        format="%Y%m%d"
    )

    daily["is_weekend"] = (
        daily["date"].dt.day_of_week >= 5
    )

    # 8. 구간별 전체 대표 운행시간
    profiles = daily.groupby(KEYS).agg(
        travel_time=("운행시간", "median"),
        observed_days=("운행시간", "count")
    )

    # 9. 평일과 주말 시간대별 중앙값 계산
    for label, is_weekend in [
        ("weekday", False),
        ("weekend", True)
    ]:

        subset = daily[
            daily["is_weekend"] == is_weekend
        ]

        hourly = subset.groupby(KEYS)[
            time_cols
        ].median()

        hourly = hourly.rename(columns={
            "운행시간": f"{label}_travel_time",
            **{
                col: f"{label}_{h:02d}"
                for h, col in enumerate(HOUR_COLS)
            }
        })

        profiles = profiles.join(hourly)

    profiles = profiles.reset_index()

    # 유효한 대표 운행시간이 있는 구간만 사용
    profiles = profiles[
        profiles["travel_time"].notna()
    ].copy()

    # 10. 기존 버스 이동 구간과 정확히 매칭
    result = segments.merge(
        profiles,
        on=KEYS,
        how="left",
        validate="one_to_one"
    )

    result["match_type"] = "unmatched"

    result.loc[
        result["travel_time"].notna(),
        "match_type"
    ] = "exact"

    # 11. 순번이 변경된 구간 추가 매칭
    # 동일 노선에서 정류장 쌍이 유일한 경우만 허용

    unique_segments = segments[
        ~segments.duplicated(
            SIMPLE_KEYS,
            keep=False
        )
    ]

    unique_profiles = profiles[
        ~profiles.duplicated(
            SIMPLE_KEYS,
            keep=False
        )
    ]

    profile_cols = [
        col for col in profiles.columns
        if col not in KEYS
    ]

    pending = result[
        result["match_type"] == "unmatched"
    ].copy()

    pending["row_id"] = pending.index

    recovered = pending[
        ["row_id"] + SIMPLE_KEYS
    ].merge(
        unique_segments[SIMPLE_KEYS],
        on=SIMPLE_KEYS,
        how="inner"
    )

    recovered = recovered.merge(
        unique_profiles[SIMPLE_KEYS + profile_cols],
        on=SIMPLE_KEYS,
        how="inner"
    )

    if not recovered.empty:

        row_ids = recovered["row_id"].to_numpy()

        result.loc[row_ids, profile_cols] = (
            recovered[profile_cols].to_numpy()
        )

        result.loc[
            row_ids,
            "match_type"
        ] = "station_pair"

    # 12. 결과 저장
    result.to_csv(
        OUTPUT_PATH,
        index=False,
        encoding="utf-8-sig"
    )

    # 13. 전처리 결과 출력
    print("\n===== 전처리 결과 =====")
    print("최종 데이터 크기:", result.shape)

    print("\n매칭 유형:")
    print(result["match_type"].value_counts())

    print("\n최종 매칭률:")
    print(
        result["travel_time"].notna().mean() * 100
    )

    print("\n대표 운행시간 분포:")
    print(result["travel_time"].describe())

    print("\n관측 일수 분포:")
    print(result["observed_days"].value_counts().sort_index())

    print("\n평일 시간대별 데이터 확보율(%):")

    weekday_cols = [
        f"weekday_{h:02d}"
        for h in range(24)
    ]

    print(
        result[weekday_cols].notna().mean() * 100
    )

    print("\n데이터 예시:")
    print(
        result[
            KEYS + [
                "travel_time",
                "weekday_08",
                "weekday_14",
                "weekday_18",
                "weekend_14",
                "observed_days",
                "match_type"
            ]
        ].head(10).to_string(index=False)
    )

    print("\n저장 완료:", OUTPUT_PATH)

    return result


if __name__ == "__main__":
    preprocess_bus()
