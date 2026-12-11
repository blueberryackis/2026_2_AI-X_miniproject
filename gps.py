"""GPS 위치 권한 팝업과 현재 위치 연동 (v6.1.2).

[흐름]
1. 앱 최초 진입: 스플래시(로고) 후 'GPS 위치 정보를 켜시겠습니까?' 팝업을 한 번 띄운다. (세션당 1회, 닫기만 해도 다시 안 뜸)
2. [허용] → ss.geo_req 를 올리고, 브라우저 Geolocation을 컴포넌트(assets/geo/index.html)로 한 번 호출한다.
   좌표를 받으면 ss.geo = {"lat", "lon"} 에 저장 → 약국 화면이 이 좌표를 기준으로 바뀐다.
3. [거부 · 나중에] 또는 브라우저 권한 차단·실패 → ss.geo 는 None 그대로, 기본 위치(서울 강남구 역삼동)로 정상 이용.

세션 상태: geo_shown(팝업 표시 여부), geo_asked, geo_status(idle|pending|allowed|later|denied|error|unsupported), geo(좌표|None), geo_req(요청 번호)
"""
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from utils import ss

_GEO_DIR = Path(__file__).resolve().parent / "assets" / "geo"
_geo_component = components.declare_component("geo_locator", path=str(_GEO_DIR))

DEFAULTS = {"geo_shown": False, "geo_asked": False, "geo_status": "idle", "geo": None, "geo_req": 0}
MESSAGES = {
    "allowed": "현재 위치를 확인했어요. 약국 화면이 내 위치 기준으로 바뀌어요.",
    "denied": "위치 권한이 꺼져 있어 기본 위치로 보여 드려요. 브라우저 설정에서 허용하면 다시 쓸 수 있어요.",
    "error": "현재 위치를 가져오지 못해 기본 위치로 보여 드려요.",
    "unsupported": "이 브라우저는 위치 정보를 지원하지 않아 기본 위치로 보여 드려요.",
}


def init():
    for k, v in DEFAULTS.items():
        ss.setdefault(k, v)


def current():
    """사용 가능한 현재 좌표 (lat, lon) 또는 None. 없으면 호출한 쪽이 기본 위치를 쓴다."""
    g = ss.get("geo")
    return (g["lat"], g["lon"]) if g else None


def _on_result(val):
    """컴포넌트가 돌려준 결과를 세션에 반영한다. 요청 번호가 맞는 결과만 쓴다(옛 응답 무시)."""
    if not isinstance(val, dict) or val.get("req") != ss.geo_req or ss.geo_status != "pending":
        return
    status = val.get("status")
    if status == "ok":
        ss.geo = {"lat": float(val["lat"]), "lon": float(val["lon"])}
        ss.geo_status = "allowed"
    else:
        ss.geo = None
        ss.geo_status = status if status in MESSAGES else "error"
    ss.flash_ok = MESSAGES.get(ss.geo_status, "")


@st.dialog("GPS 위치 정보를 켜시겠습니까?")
def _prompt():
    st.write("내 위치 근처의 약국을 찾으려면 위치 정보가 필요해요. 허용하지 않아도 기본 위치로 모든 기능을 쓸 수 있어요.")
    st.caption("위치는 약국 찾기 화면에서 거리와 지도를 그리는 데만 써요. 서버에 저장하지 않아요.")
    c1, c2 = st.columns(2)
    if c1.button("허용", type="primary", use_container_width=True, key="gps_allow", icon=":material/my_location:"):
        ss.geo_asked = True
        ss.geo_status = "pending"
        ss.geo_req += 1
        st.rerun()
    if c2.button("거부 · 나중에", use_container_width=True, key="gps_later"):
        ss.geo_asked = True
        ss.geo_status = "later"
        st.rerun()


def run(booted):
    """app.py에서 스플래시 직후 매 실행마다 호출한다. 팝업 1회 표시 + 브라우저 위치 결과 수신."""
    if booted and not ss.geo_shown:
        ss.geo_shown = True  # 닫기(X)만 눌러도 같은 세션에서는 다시 띄우지 않는다
        _prompt()
    val = _geo_component(req=ss.geo_req, key="geo_locator", default=None)
    _on_result(val)
