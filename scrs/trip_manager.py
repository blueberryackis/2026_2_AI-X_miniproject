
import json
import time

from pathlib import Path

from realtime_weights import evaluate_realtime_route

from transfer_predictor import predict_next_boarding

class TripManager:

    def __init__(
        self,
        G,
        profile,
        realtime_manager,
        save_path=None
    ):

        self.G = G
        self.profile = profile
        self.realtime_manager = realtime_manager

        self.session = None

        self.save_path = (
            Path(save_path)
            if save_path is not None
            else Path(__file__).resolve().parent / "trip_session.json"
        )


    # 이동 세션 시작
    def start(self, result, route_index=0):

        route = result["routes"][route_index]

        self.session = {
            "version": 1,
            "created_at": time.time(),
            "updated_at": time.time(),

            "route_name": route["name"],
            "path_edges": route["path_edges"],

            # 현재 이동할 간선의 인덱스
            "cursor": 0,

            # 출발지 및 목적지 접근거리
            "start_distance": result["start_distance"],
            "end_distance": result["end_distance"],

            "start_access_pending": (
                result["start_distance"] > 0
            ),

            "end_access_pending": (
                result["end_distance"] > 0
            ),

            "original_time": route["estimated_time"]
        }

        self.save()

        print("이동 세션 생성 완료")

        return self.get_status()


    # 세션 존재 여부 확인
    def _require_session(self):

        if self.session is None:
            raise ValueError("활성화된 이동 세션이 없습니다.")


    # 목적지 도착 여부
    def is_completed(self):

        self._require_session()

        return (
            not self.session["start_access_pending"]
            and self.session["cursor"] >= len(
                self.session["path_edges"]
            )
            and not self.session["end_access_pending"]
        )


    # 남은 간선 목록
    def get_remaining_edges(self):

        self._require_session()

        cursor = self.session["cursor"]

        return self.session["path_edges"][cursor:]


    # 현재 간선 조회
    def get_current_edge(self):

        remaining = self.get_remaining_edges()

        if not remaining:
            return None

        return remaining[0]


    # 현재 이동 상태 조회
    def get_status(self):

        self._require_session()

        cursor = self.session["cursor"]
        edges = self.session["path_edges"]

        status = {
            "route_name": self.session["route_name"],
            "completed_edges": cursor,
            "remaining_edges": len(edges) - cursor,
            "completed": self.is_completed()
        }

        if status["completed"]:

            status["stage"] = "completed"
            status["message"] = "목적지 도착"

        elif self.session["start_access_pending"]:

            status["stage"] = "start_access"
            status["message"] = "출발 도보 노드까지 이동"

        elif cursor >= len(edges):

            status["stage"] = "end_access"
            status["message"] = "목적지까지 마지막 도보 이동"

        else:

            u, v, key = edges[cursor]

            data = self.G[u][v][key]

            status.update({
                "stage": "moving",
                "mode": data.get("mode", "walk"),
                "edge_type": data.get("edge_type", "walk"),
                "from": self.G.nodes[u].get("name", u),
                "to": self.G.nodes[v].get("name", v),
                "route_id": data.get("route_id")
            })

        status["next_board"] = self.get_next_boarding()

        return status


    # 다음 승차 위치 확인
    def get_next_boarding(self):

        for u, v, key in self.get_remaining_edges():

            data = self.G[u][v][key]

            if data.get("edge_type") != "board":
                continue

            ride = self.G.nodes[v]

            return {
                "station_name": self.G.nodes[u].get("name", u),
                "mode": data.get("mode"),
                "route_id": ride.get("route_id"),
                "route_name": ride.get("route_name"),
                "line": ride.get("line"),
                "edge": (u, v, key)
            }

        return None


    # 현재 이동 구간 완료 처리
    def advance(self):

        self._require_session()

        if self.is_completed():
            return self.get_status()

        if self.session["start_access_pending"]:

            self.session["start_access_pending"] = False

        elif self.session["cursor"] < len(
            self.session["path_edges"]
        ):

            self.session["cursor"] += 1

        elif self.session["end_access_pending"]:

            self.session["end_access_pending"] = False

        self.session["updated_at"] = time.time()

        self.save()

        return self.get_status()


    # 남은 경로의 예상 소요시간 재계산
    def refresh(self, force=False):

        self._require_session()

        if self.is_completed():

            return {
                "remaining_time": 0,
                "estimated_arrival_at": time.time(),
                "details": [],
                "status": self.get_status()
            }

        departure_at = time.time()

        start_distance = (
            self.session["start_distance"]
            if self.session["start_access_pending"]
            else 0
        )

        end_distance = (
            self.session["end_distance"]
            if self.session["end_access_pending"]
            else 0
        )

        remaining_time, details = evaluate_realtime_route(
            self.G,
            self.get_remaining_edges(),
            self.profile,
            self.realtime_manager,
            start_distance=start_distance,
            end_distance=end_distance,
            departure_at=departure_at,
            force=force
        )

        self.session["updated_at"] = time.time()

        self.save()

        return {
            "remaining_time": remaining_time,
            "estimated_arrival_at": (
                departure_at + remaining_time
            ),
            "details": details,
            "status": self.get_status()
        }

    
    def predict_transfer(self, force=False):

        self._require_session()

        start_distance = (
            self.session["start_distance"]
            if self.session["start_access_pending"]
            else 0
        )

        result = predict_next_boarding(
            self.G,
            self.get_remaining_edges(),
            self.profile,
            self.realtime_manager,
            start_distance=start_distance,
            force=force
        )

        # 이전에 교통수단에 탑승했는지 확인
        completed_edges = self.session["path_edges"][
            :self.session["cursor"]
        ]

        result["is_transfer"] = any(
            self.G[u][v][key].get("edge_type") == "board"
            for u, v, key in completed_edges
        )

        return result

        # 테스트 전용: 다음 승차 직전 구간으로 이동
    def simulate_to_next_boarding(self):

        self._require_session()

        edges = self.session["path_edges"]
        cursor = self.session["cursor"]

        for i in range(cursor, len(edges)):

            u, v, key = edges[i]

            data = self.G[u][v][key]

            if data.get("edge_type") == "board":

                # 승차 직전 간선으로 이동
                self.session["cursor"] = max(
                    cursor, i - 1
                )

                self.session["start_access_pending"] = False

                self.session["updated_at"] = time.time()

                self.save()

                return self.get_status()

        return None

    # 이동 세션 파일 저장
    def save(self):

        self._require_session()

        self.save_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp_path = self.save_path.with_suffix(".tmp")

        with open(
            temp_path,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                self.session,
                f,
                ensure_ascii=False,
                indent=2
            )

        temp_path.replace(self.save_path)


    # 기존 이동 세션 복원
    def load(self):

        if not self.save_path.exists():
            return False

        with open(
            self.save_path,
            "r",
            encoding="utf-8"
        ) as f:

            session = json.load(f)

        if session.get("version") != 1:

            raise ValueError(
                "지원하지 않는 이동 세션 형식입니다."
            )

        # JSON에서 리스트로 변환된 간선을 튜플로 복원
        session["path_edges"] = [
            tuple(edge)
            for edge in session["path_edges"]
        ]

        # 저장된 경로가 현재 그래프에도 존재하는지 확인
        for u, v, key in session["path_edges"]:

            if not self.G.has_edge(u, v, key):

                raise ValueError(
                    "저장된 경로와 현재 그래프가 일치하지 않습니다."
                )

        if not (
            0 <= session["cursor"] <= len(
                session["path_edges"]
            )
        ):

            raise ValueError("잘못된 이동 구간입니다.")

        self.session = session

        print("기존 이동 세션 복원 완료")

        return True


    # 이동 세션 종료 및 삭제
    def clear(self):

        self.session = None

        if self.save_path.exists():
            self.save_path.unlink()
