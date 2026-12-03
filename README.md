# PaceGuide 🚇

나에게 맞는 속도로 가는 대중교통 길안내 (서울 종로·중구 시범 구간)

## 폴더 구성
```
app.py                 화면 (Streamlit)
routing.py             길찾기 엔진 (도보 네트워크 + 지하철)
nlu.py                 "A역에서 B역까지" 문장 해석
realtime.py            실시간 지하철·버스, 음성 인식
prepare_data.py        도보 데이터 정리 (처음 한 번만)
data/nodes.csv         종로·중구 보행 노드 (14,060개)
data/edges.csv         종로·중구 보행 링크 (17,693개, 시작·종료 노드 포함)
requirements.txt       필요한 라이브러리
.streamlit/            테마, 키 예시
```

## 내 컴퓨터에서 실행
```
pip install -r requirements.txt
streamlit run app.py
```

## 실시간 정보용 인증키 (없어도 길찾기는 돼요)
`.streamlit/secrets.toml.example`을 `.streamlit/secrets.toml`로 복사해 키를 넣으세요.

| 키 이름 | 어디서 받나요 |
|---|---|
| `SEOUL_SUBWAY_KEY` | 서울 열린데이터광장 (지하철 실시간 도착정보) |
| `DATA_GO_KEY` | 공공데이터포털 (버스도착정보조회 서비스) |

## 깃허브 + Streamlit Cloud 배포
1. 깃허브에서 새 저장소를 만들고 이 폴더의 파일을 올립니다.
   (`.gitignore`가 키 파일과 큰 CSV는 자동으로 제외해요.)
2. https://share.streamlit.io 에 깃허브로 로그인 → **Create app** → 저장소 선택, 메인 파일은 `app.py`.
3. **Advanced settings → Secrets**에 아래를 붙여 넣고 본인 키로 바꿉니다.
   ```
   SEOUL_SUBWAY_KEY = "..."
   DATA_GO_KEY = "..."
   ```
4. **Deploy**를 누르면 주소가 생겨요. 그 주소를 휴대폰에서 열면 됩니다.

## 알아둘 점
- 지하철역·랜드마크 좌표는 대략값이에요. `routing.py` 위쪽 표에서 고칠 수 있어요.
- 도보 데이터에는 계단·경사·턱 정보가 없어서, 교통약자·휠체어 모드는 육교·지하도를 피하고 환승·도보를 줄이는 방식이에요.
- 지하철 소요시간은 역 간 거리로 어림한 값이에요. 버스 노선은 길찾기에 아직 넣지 않았고, "실시간 도착" 탭에서 753번만 조회돼요.
- 음성 안내는 브라우저 읽어주기를 써요. 스마트폰에서는 **🔊 다시 듣기** 버튼을 눌러야 소리가 나는 경우가 있어요.
- 음성 입력은 구글 음성인식(SpeechRecognition)을 써요.
