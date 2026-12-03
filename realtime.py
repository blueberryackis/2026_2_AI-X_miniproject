"""실시간 지하철·버스 도착정보와 음성 인식."""
import io
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import streamlit as st

SUBWAY_ID = {"1호선": "1001", "2호선": "1002", "3호선": "1003",
             "4호선": "1004", "5호선": "1005", "6호선": "1006"}
BUS_BASE = "http://ws.bus.go.kr/api/rest/stationinfo"  # 서울특별시_정류소정보조회 서비스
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


# ---------------------------------------------------------------- 버스 (모든 노선)
def _bus_get(name, params):
    """서울시 정류소정보조회 서비스 호출. 오류면 RuntimeError(이유)."""
    params["ServiceKey"] = secret("DATA_GO_KEY")
    res = requests.get(f"{BUS_BASE}/{name}", params=params, timeout=8)
    if not res.text.strip().startswith("<"):
        raise RuntimeError(res.text[:200])
    root = ET.fromstring(res.text)
    code = root.findtext(".//headerCd")
    if code not in ("0", "4"):  # 0: 정상, 4: 결과 없음
        raise RuntimeError(root.findtext(".//headerMsg") or "알 수 없는 오류")
    return root


@st.cache_data(ttl=3600, show_spinner=False)
def find_bus_stops(query):
    """이름으로 정류소 찾기. 반환: [(정류소 이름, 정류소 번호 arsId)]"""
    root = _bus_get("getStationByName", {"stSrch": query})
    return [(i.findtext("stNm"), i.findtext("arsId")) for i in root.iter("itemList")
            if i.findtext("arsId") not in (None, "", "0")]


@st.cache_data(ttl=15, show_spinner=False)
def stop_arrivals(ars_id):
    """정류소에 오는 모든 버스. 반환: [{버스, 방면, 다음정류장, 도착: [(문구, 저상, 혼잡도)]}]"""
    root = _bus_get("getStationByUid", {"arsId": ars_id})
    crowd = {"3": "여유", "4": "보통", "5": "혼잡"}
    out = []
    for i in root.iter("itemList"):
        arrivals = []
        for n in ("1", "2"):
            msg = (i.findtext("arrmsg" + n) or "").strip()
            if not msg:
                continue
            busy = crowd.get(i.findtext("rerideNum" + n)) if i.findtext("rerdieDiv" + n) == "4" else None
            arrivals.append((msg, i.findtext("busType" + n) == "1", busy))
        out.append({"버스": i.findtext("rtNm"), "방면": i.findtext("adirection"),
                    "다음정류장": i.findtext("nxtStn"), "도착": arrivals})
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
