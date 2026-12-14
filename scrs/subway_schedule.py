
import pandas as pd
import networkx as nx

from pathlib import Path
from collections import Counter
from build_subway_graph import add_subway_graph


DATA_DIR = Path(__file__).resolve().parent / "data"


# 시간표 시각을 운행일 기준 초 단위로 변환
def time_to_seconds(value):

    value = str(value).strip()

    if value in ["", "00:00:00"]:
        return None

    h, m, s = map(int, value.split(":"))

    if h < 0 or not 0 <= m < 60 or not 0 <= s < 60:
        raise ValueError(f"잘못된 시간 형식: {value}")

    return h * 3600 + m * 60 + s


# 초 단위 시간을 시간표 형식으로 복원
def seconds_to_time(value):

    if pd.isna(value):
        return "-"

    value = int(value)

    h, remainder = divmod(value, 3600)
    m, s = divmod(remainder, 60)

    return f"{h:02d}:{m:02d}:{s:02d}"


# 기존 지하철 그래프에서 인접역 관계 추출
def get_adjacency(line):

    G = nx.MultiDiGraph()

    add_subway_graph(G)

    adjacency = set()

    for u, v, data in G.edges(data=True):

        if data.get("edge_type") != "ride":
            continue

        if str(G.nodes[u].get("line")) != str(line):
            continue

        adjacency.add((
            G.nodes[u]["name"],
            G.nodes[v]["name"]
        ))

    return adjacency


# 열차별 운행 일정 생성
def build_schedule(line=5):

    df = pd.read_csv(
        DATA_DIR / "subway_timetable.csv",
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False
    )

    df = df[
        df["graph_line"] == str(line)
    ].copy()

    print(f"\n===== {line}호선 시간표 분석 =====")
    print("원본 데이터:", len(df))

    # 완전히 동일한 행만 중복 제거
    duplicate_count = df.duplicated().sum()

    df = df.drop_duplicates().copy()

    print("완전 중복 행:", duplicate_count)

    df["arrival_sec"] = (
        df["ARRIVETIME"].apply(time_to_seconds)
    )

    df["departure_sec"] = (
        df["LEFTTIME"].apply(time_to_seconds)
    )

    # 도착시간이 없으면 출발시간을 사용해 정렬
    df["event_sec"] = df["arrival_sec"].fillna(
        df["departure_sec"]
    )

    adjacency = get_adjacency(line)

    print("인접역 연결 수:", len(adjacency))

    frames = []
    rejected = []
    errors = Counter()
    valid_count = 0

    group_columns = [
        "request_day_type",
        "TRAIN_NO"
    ]

    # 요일 및 열차번호별 운행 일정 복원
    for (day_type, train_no), group in df.groupby(
        group_columns
    ):

        group = group.sort_values(
            "event_sec"
        ).reset_index(drop=True)

        reason = None

        if not train_no:
            reason = "missing_train_no"

        elif group["event_sec"].isna().any():
            reason = "missing_event_time"

        elif len(group) < 2:
            reason = "single_station"

        # 열차번호 재사용 가능성 확인
        elif (
            group["ORIGINSTATION"]
            .replace("", pd.NA).nunique() > 1
            or group["DESTSTATION"]
            .replace("", pd.NA).nunique() > 1
        ):
            reason = "multiple_service_patterns"

        # 각 역에서 도착보다 출발이 빠르면 오류
        elif (
            group["arrival_sec"].notna()
            & group["departure_sec"].notna()
            & (
                group["arrival_sec"]
                > group["departure_sec"]
            )
        ).any():
            reason = "invalid_station_time"

        # 연속된 역의 연결 검증
        if reason is None:

            for i in range(len(group) - 1):

                current = group.iloc[i]
                following = group.iloc[i + 1]

                segment = (
                    current["graph_station_name"],
                    following["graph_station_name"]
                )

                if segment not in adjacency:

                    reason = "invalid_adjacency"
                    break

                departure = current["departure_sec"]
                arrival = following["arrival_sec"]

                if pd.isna(departure) or pd.isna(arrival):

                    reason = "missing_segment_time"
                    break

                if arrival <= departure:

                    reason = "invalid_segment_time"
                    break

        if reason is not None:

            errors[reason] += 1

            rejected.append({
                "day_type": day_type,
                "train_no": train_no,
                "station_count": len(group),
                "reason": reason
            })

            continue

        # 열차의 역사 방문 순서
        group["event_seq"] = range(len(group))

        frames.append(group)

        valid_count += 1

    print("\n===== 운행 일정 검증 =====")
    print("정상 운행 일정:", valid_count)
    print("제외된 운행 일정:", len(rejected))

    print("\n[오류 유형별 집계]")

    for reason, count in errors.items():
        print(reason, ":", count)

    if rejected:

        rejected_df = pd.DataFrame(rejected)

        rejected_df.to_csv(
            DATA_DIR / f"subway_rejected_{line}.csv",
            index=False,
            encoding="utf-8-sig"
        )

        print("\n[제외된 열차 예시]")

        print(
            rejected_df.head(10).to_string(index=False)
        )

    if not frames:
        raise ValueError("유효한 운행 일정이 없습니다.")

    schedule = pd.concat(
        frames,
        ignore_index=True
    )

    schedule.to_csv(
        DATA_DIR / f"subway_schedule_{line}.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n===== 운행 일정 생성 완료 =====")
    print("전체 시간표 행:", len(schedule))
    print("정상 열차 운행 일정:", valid_count)

    print(
        "\n[요일별 정상 운행 일정 수]"
    )

    print(
        schedule.groupby(
            "request_day_type"
        )["TRAIN_NO"].nunique()
    )

    return schedule


if __name__ == "__main__":

    for line in [1, 3, 4, 6]:
        build_schedule(line=line)