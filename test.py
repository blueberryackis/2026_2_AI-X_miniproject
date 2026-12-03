import requests

API_KEY = "4a6e4b6e6768657033315176755262"   # sample 말고 본인 인증키를 넣으세요

station = input("지하철역 이름을 입력하세요 (예: 종로3가): ").strip()
station = station.removesuffix("역")   # '강남역'처럼 '역'을 붙여도 되게 처리

url = f"http://swopenapi.seoul.go.kr/api/subway/{API_KEY}/json/realtimeStationArrival/0/10/{station}"

data = requests.get(url).json()

if "realtimeArrivalList" in data:
    print(f"\n[{station}역 실시간 도착정보]")
    for train in data["realtimeArrivalList"]:
        print(train["trainLineNm"], "→", train["arvlMsg2"])
else:
    print("오류:", data.get("message"))


print()


import xml.etree.ElementTree as ET

API_KEY = "766ddecbcb81321973b5c9322f09584c4e145fc1b3dde6427e117dfa0b4c16aa"


BASE = "http://ws.bus.go.kr/api/rest/arrive"
ROUTE_ID = "100100118"           # 753번 노선

BUS_TYPE = {"0": "일반버스", "1": "저상버스", "2": "굴절버스"}
CROWD = {"3": "여유", "4": "보통", "5": "혼잡"}


def 요청(주소, params):
    """요청을 보내고, XML이 아니면 내용을 보여 주고 멈춘다."""
    params["ServiceKey"] = API_KEY
    res = requests.get(f"{BASE}/{주소}", params=params)
    if not res.text.strip().startswith("<"):
        print("서버 응답이 XML이 아닙니다:")
        print(res.text[:500])
        raise SystemExit
    return ET.fromstring(res.text)


def 정류소찾기(검색어):
    """노선에서 검색어가 들어간 정류소를 모두 찾는다."""
    root = 요청("getArrInfoByRouteAll", {"busRouteId": ROUTE_ID})
    찾은목록 = []
    for item in root.iter("itemList"):
        이름 = item.findtext("stNm", "")
        if 검색어 in 이름:
            찾은목록.append({
                "이름": 이름,
                "순번": item.findtext("staOrd"),
                "stId": item.findtext("stId"),
            })
    return 찾은목록


def 도착정보(st_id, ord_no):
    root = 요청("getArrInfoByRoute",
                {"stId": st_id, "busRouteId": ROUTE_ID, "ord": ord_no})
    item = root.find(".//itemList")
    if item is None:
        return None

    결과 = []
    for n in ("1", "2"):
        구분 = item.findtext("rerdie_Div" + n)
        결과.append({
            "도착": item.findtext("arrmsg" + n),
            "저상": item.findtext("busType" + n) == "1",
            "차량": BUS_TYPE.get(item.findtext("busType" + n), "알수없음"),
            "혼잡도": CROWD.get(item.findtext("reride_Num" + n), "정보없음") if 구분 == "4" else "정보없음",
        })
    return item.findtext("stNm"), item.findtext("rtNm"), 결과


# ---- 실행 부분 ----
검색어 = input("정류소 이름을 입력하세요 (예: 연신내): ").strip()
찾은목록 = 정류소찾기(검색어)

if not 찾은목록:
    print("정류소를 찾지 못했어요. 이름을 다시 확인해 주세요.")
    raise SystemExit

# 여러 개 찾았으면 번호로 고르게 한다
if len(찾은목록) == 1:
    선택 = 찾은목록[0]
else:
    print("\n여러 개가 검색됐어요. 번호를 골라 주세요.")
    for i, s in enumerate(찾은목록, start=1):
        print(f"  {i}. {s['이름']} (순번 {s['순번']})")
    번호 = int(input("번호: "))
    선택 = 찾은목록[번호 - 1]

정류소, 노선, 버스들 = 도착정보(선택["stId"], 선택["순번"])

print(f"\n[{정류소}] {노선}번")
for b in 버스들:
    표시 = "♿ 저상" if b["저상"] else b["차량"]
    print(f"  {b['도착']} | {표시} | 혼잡도: {b['혼잡도']}")