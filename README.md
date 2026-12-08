# 💚 나만의 주치의 AI 에이전트 v4

복용 중인 약·영양제를 관리하고, "귤 먹어도 돼?" 같은 질문에 등록 약 성분과 식약처 **e약은요** 정보를 근거로 답하는 모바일 퍼스트 Streamlit 프로토타입입니다.

## 구조
```text
my_doctor_agent/
├── app.py              # 라우팅 + 7개 화면 흐름
├── ui_components.py    # 최소 CSS, 칩·카드, 상단 탭, 알림 시간 테스트 패널, 약 카드, 음식 판정 카드
├── engine.py           # 성분 중복·상호작용, 알레르기 매칭, 음식 질문 엔진, 규칙/LLM 상담, 진료 준비, 병원 메모
├── utils.py            # e약은요 API·drugs_cache.json, 세션 상태, 시간 시뮬레이션·자동 초기화, 복약 기록
├── data.py             # 내장 약품·영양제 81종(한 줄 = 한 품목), 음식 15종·규칙, 알레르기·증상·프롬프트 상수
├── .streamlit/config.toml  # 초록 테마(커스텀 CSS 대신)
└── requirements.txt
```

## 상태 관리 원칙 (v4.2)
- 앱이 쓰는 값은 일반 상태(`ss.page`, `ss.settings[...]`, `ss.allergies` 등)에만 저장합니다.
- 위젯 `key`에는 코드에서 값을 대입하지 않습니다(읽기만). 버튼 key는 어떤 경우에도 건드리지 않습니다.
- 코드가 위젯 표시값을 바꿔야 할 때는 key에 버전 번호(`wg_nav_3`처럼)를 붙여 새 위젯을 만들고, 초기값은 일반 상태에서 넘깁니다.
- 설정 위젯은 `ui_components.bind()`로 만들며, 바뀐 값은 `on_change`에서 `ss.settings`로 복사됩니다.

## 키 설정 — 서버 기본키 + 사용자 BYOK (선택)
`.env.example`을 `.env`로 복사해 채우세요(`.env`는 `.gitignore`에 포함). 우선순위는 **내 키(사이드바 입력, 세션 메모리 한정) → 환경변수/.env → secrets.toml → 없음(규칙 기반·내장 데이터 폴백)** 입니다. 공용 LLM 키는 세션당 `SHARED_LLM_SESSION_LIMIT`회(기본 15)까지만 쓰고, 넘으면 '내 키 입력'을 안내하거나 규칙 기반으로 답합니다. 키 문자열은 화면·캐시·로그·LLM 컨텍스트에 출력하지 않습니다.

(구) secrets.toml 방식도 그대로 동작합니다:
```toml
MFDS_SERVICE_KEY = "data.go.kr e약은요 인증키"
GEMINI_API_KEY   = "선택"
OPENAI_API_KEY   = "선택"
```
키가 없으면 사이드바 비밀번호 입력란(세션 한정)을 쓰거나 내장 데이터·규칙 기반 응답으로 동작합니다.

## e약은요 하이브리드 조회 (`drug_store.py`)
정적 데이터(`drugs_static.csv`/`.json`, 컬럼=e약은요 응답 필드) → 로컬 캐시(`drugs_cache.json`, API 결과 자동 저장) → 실시간 API(앞 단계에 없고 키가 있을 때만). 같은 검색어로 실패했다면 재호출하지 않고, '최신 정보로 다시 확인'으로만 강제 호출합니다.

## 복용 슬롯 상태 (`dose_log.py`)
`dose_log[날짜][약id]["08:00"] = {taken, taken_at}` 구조. 버튼 key = `slot_{화면}_{약id}_{slot_id}_{시각목록버전}`. 모든 쓰기는 `utils.set_slot()` 한 곳을 거치며 한 슬롯만 바꿉니다. `m["done"]`은 로그에서 파생한 표시용 사본입니다.

## 테스트
```bash
python -m unittest discover -s tests -v   # Streamlit 없이 슬롯·하이브리드·키 로직 검증
```

## 실행
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 안전장치
내장 약품 정보는 시연용 요약이며 실제 성분·함량은 e약은요/제품 라벨이 우선합니다. AI는 확정 진단이나 복용 중단·변경 지시를 하지 않고, 알레르기가 등록돼 있으면 모든 답변에 의사·약사·처방병원 상담 안내가 붙습니다.
=======
# 2026_2_AI-X_miniproject
>>>>>>> 842555fdb434e1a40f6dcd965b02de32124a9a39
