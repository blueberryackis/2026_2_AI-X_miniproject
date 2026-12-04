# 나도좀타자! 모듈형 프로젝트

## 실행
```bash
pip install -r requirements.txt
python -m streamlit run main.py
```

## 기존 데이터 경로 유지
- `data/prototype/prototype_bus_data.csv`
- `data/prototype/prototype_subway_data.csv`

`main.py` 위치를 기준으로 절대 경로를 구성하므로 프로젝트 루트 폴더에서 실행하면 됩니다.

## 폴더 구조
```text
check_unmatched/
├── main.py
├── modules/
│   ├── __init__.py
│   ├── data_loader.py
│   ├── utils.py
│   ├── bus_view.py
│   ├── subway_view.py
│   ├── transfer_view.py
│   └── map_view.py
├── data/
│   ├── csv/
│   ├── processed/
│   ├── prototype/
│   └── raw_data/
├── docs/
├── general/
├── models/
├── script/
└── requirements.txt
```

## 팀 역할 분담

| 파일명 | 주요 기능 | 수정 시 주의사항 |
|---|---|---|
| `main.py` | 앱 설정, 데이터 경로, 교통수단 선택, GPS, 화면 연결 | 상세 화면 코드를 다시 넣지 말고 `render_*` 호출만 관리 |
| `modules/data_loader.py` | CSV 읽기 및 전처리, 정류장·역 목록 생성 | CSV 컬럼명과 반환 DataFrame 구조를 바꾸면 관련 화면도 확인 |
| `modules/utils.py` | 거리 계산, 거리 표시, 도착·혼잡 시뮬레이션 등 공통 함수 | 함수명·인자·반환 형태를 바꾸면 모든 사용 모듈 확인 |
| `modules/bus_view.py` | 버스 노선, 정류장, 혼잡도, 도착 예상 UI | `render_bus_view(bus_df, bus_stops, nearby_bus, has_gps, mode_bus)` 인자 유지 |
| `modules/subway_view.py` | 지하철 검색, 도착·혼잡도, 환승 UI | DataFrame 컬럼명 및 `render_subway_view(...)` 인자 유지 |
| `modules/transfer_view.py` | 출발·도착 선택, 환승 후보·거리·시간·가능성 UI | 데이터 입력 3종(`bus_df`, `bus_stops`, `subway_stations`) 구조 유지 |
| `modules/map_view.py` | Folium 지도와 교통수단별 마커 | 좌표 컬럼명 및 렌더 함수 입력 순서 유지 |

## 모듈 간 인터페이스
- `load_bus_data(path)` → 버스 DataFrame
- `load_subway_data(path)` → 지하철 DataFrame
- `prepare_transport_data(bus_df, subway_df)` → `(bus_stops, subway_stations)`
- 각 화면은 `render_*` 함수로 화면을 렌더링합니다.
- 화면 모듈끼리는 서로 import하지 않습니다. 공통 계산은 `utils.py`, 데이터 처리는 `data_loader.py`에서 담당합니다.

## 검증
- 모든 Python 파일 AST 문법 분석 및 `py_compile` 컴파일 검사
- 모듈 간 import 의존성 확인: 순환 참조 없음
- 기존 CSV·원본 자료·스크립트·문서 포함
- 이 실행 환경에는 Streamlit, streamlit-folium, streamlit-geolocation이 설치되어 있지 않아 브라우저 통합 실행 테스트는 수행하지 못했습니다. 팀 PC에서 의존성 설치 후 실행 확인이 필요합니다.

## 환승 이동시간 계산 기준
- 환승 거리는 1,000m 미만은 m, 1,000m 이상은 km(소수점 둘째 자리)로 표시합니다.
- 출발 교통수단이 버스이면 시속 15km, 지하철이면 시속 30km의 가정 평균 속도로 예상 이동시간을 계산합니다.
- 직선거리 기반 프로토타입 추정치이며 실제 노선 경로, 정차, 대기, 교통 정체는 반영하지 않습니다.
