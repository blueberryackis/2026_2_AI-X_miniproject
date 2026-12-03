"""실시간 지하철·버스 도착정보와 음성 인식."""
import io
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import streamlit as st

SUBWAY_ID = {"1호선": "1001", "2호선": "1002", "3호선": "1003",
             "4호선": "1004", "5호선": "1005", "6호선": "1006"}
BUS_BASE = "http://ws.bus.go.kr/api/rest/arrive"
BUS_ROUTE_ID = "100100118"  # 753번
ENV_FILE = Path(__file__).parent / ".env"


def _dotenv():
    """.env 파일의 KEY = "값" 줄들을 읽는다 (파일이 없으면 빈 dict)."""
    vals = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def secret(name):
    """키는 코드에 쓰지 않고 Streamlit secrets → 환경변수 → .env 파일 순서로 찾는다."""
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name) or _dotenv().get(name, "")


# ---------------------------------------------------------------- 지하철
@st.cache_data(ttl=20, show_spinner=False)
def subway_arrivals(station, line=None, toward=None):
    """역의 실시간 도착정보. 반환: (목록, 오류문구)
    line: '5호선' 처럼 호선으로 거르기, toward: 다음 역 이름(방면)으로 거르기"""
    key = secret("SEOUL_SUBWAY_KEY")
    if not key:
        return [], "지하철 인증키가 없어 실시간 정보를 건너뛰었어요."
    station = station.removesuffix("역")  # API는 '서울역'이 아니라 '서울'로 찾는다
    url = (f"http://swopenapi.seoul.go.kr/api/subway/{key}/json/"
           f"realtimeStationArrival/0/20/{station}")
    try:
        data = requests.get(url, timeout=8).json()
    except Exception:
        return [], "실시간 정보를 불러오지 못했어요."
    rows = data.get("realtimeArrivalList")
    if not rows:
        return [], data.get("message", "도착 정보가 없어요.")
    if line:
        rows = [r for r in rows if r.get("subwayId") == SUBWAY_ID.get(line)] or rows
    if toward:
        rows = [r for r in rows if toward in r.get("trainLineNm", "")] or rows
    out = [{"방면": r.get("trainLineNm"), "도착": r.get("arvlMsg2")} for r in rows[:3]]
    return out, ""


# ---------------------------------------------------------------- 버스 (753번)
def _bus_get(name, params):
    params["ServiceKey"] = secret("DATA_GO_KEY")
    res = requests.get(f"{BUS_BASE}/{name}", params=params, timeout=8)
    if not res.text.strip().startswith("<"):
        raise RuntimeError(res.text[:200])
    return ET.fromstring(res.text)


@st.cache_data(ttl=3600, show_spinner=False)
def bus_stops():
    """753번 노선의 정류소 목록: [(순번, 이름, stId)]"""
    root = _bus_get("getArrInfoByRouteAll", {"busRouteId": BUS_ROUTE_ID})
    return [(i.findtext("staOrd"), i.findtext("stNm"), i.findtext("stId"))
            for i in root.iter("itemList")]


@st.cache_data(ttl=15, show_spinner=False)
def bus_arrival(st_id, ord_no):
    """정류소의 753번 도착정보. 반환: 목록 [{도착, 저상, 혼잡도}]"""
    root = _bus_get("getArrInfoByRoute",
                    {"stId": st_id, "busRouteId": BUS_ROUTE_ID, "ord": ord_no})
    item = root.find(".//itemList")
    if item is None:
        return []
    crowd = {"3": "여유", "4": "보통", "5": "혼잡"}
    out = []
    for n in ("1", "2"):
        div = item.findtext("rerdie_Div" + n)
        out.append({
            "도착": item.findtext("arrmsg" + n),
            "저상": item.findtext("busType" + n) == "1",
            "혼잡도": crowd.get(item.findtext("reride_Num" + n), "정보없음") if div == "4" else "정보없음",
        })
    return out


# ---------------------------------------------------------------- 음성 인식
def transcribe(audio_file):
    """녹음된 음성을 한국어 글자로 바꾼다. 실패하면 None."""
    try:
        import speech_recognition as sr
        r = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(audio_file.getvalue())) as src:
            audio = r.record(src)
        return r.recognize_google(audio, language="ko-KR")
    except Exception:
        return None
