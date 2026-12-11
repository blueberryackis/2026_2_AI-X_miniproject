"""스마트로드 - 국가시범도시(세종 5-1생활권) 교통약자 이동 지원 서비스 (Streamlit)

화면 흐름
0. 로고 애니메이션 (2초) → 시작 화면
1. 시작: 이름 + 교통약자 인증(시연용 가버튼) + 휠체어·유모차·음성안내 선택
2. 지도: 출발지(기본 현위치, '변경' 가능) · 도착지(검색 / 지도 누르기 / 말하기) → 정하면 바로 3으로
3. 경로 추천: 휠체어 운반 로봇 → 저상버스 → 휠체어 운반 로봇 처럼 여러 경로 ('첫번째'처럼 말하거나 눌러서 고른다)
4. 안내: 지도에 이동 현황 (가상)
   - 첫 구간이 로봇이면 출발지로 로봇이 자율주행으로 온다
   - 저상버스 정류장 10m 안에 들어가면 자동 예약 (휠체어·유모차 이용자) → 버스 단말기로 알림
   - 하차 정류장에는 내리는 시간에 맞춰 로봇이 미리 와 있다
   - 도착하면 "이용해주셔서 감사합니다" → 지도 화면으로
오른쪽 위 '음성모드'를 켜면 처음부터 끝까지 말로 진행할 수 있다 (브라우저 음성 인식).
로봇·버스 단말기 알림·인증은 아직 없는 서비스라 화면에서 가상으로 보여 준다.
"""
import base64
import datetime as dt
import difflib
import html
import importlib
import json
import re
import secrets
import time
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import places
import stops
from smartmap import smartmap

# 앱을 켜 둔 채로 places.py·stops.py를 고쳐도 바로 반영되게 (Streamlit은 app.py만 다시 읽는다)
for _mod in (places, stops):
    _mtime = Path(_mod.__file__).stat().st_mtime
    if getattr(_mod, "_loaded_mtime", None) != _mtime:
        importlib.reload(_mod)
    _mod._loaded_mtime = _mtime

try:  # 브라우저 GPS 위치 · 음성 인식 (pip install streamlit-js-eval)
    from streamlit_js_eval import get_geolocation, streamlit_js_eval
except ImportError:
    get_geolocation = streamlit_js_eval = None

APP = "스마트로드"
AI = "스마트"
ASSETS = Path(__file__).parent / "assets"
KST = dt.timezone(dt.timedelta(hours=9))

# 시연 위치: 세종 국가시범도시 5-1생활권 (합강동)
SEJONG = {"name": "세종 5-1생활권 (합강동)", "lat": 36.5274, "lon": 127.3349}
WHERE_SEJONG, WHERE_GPS = "세종 5-1생활권 (시연)", "내 실제 위치 (GPS)"
GPS_EVERY = 5        # 위치 확인 주기 (초)
BUS_EVERY = 15       # 실제 버스 위치 확인 주기 (초)
BUS_AHEAD = 1500     # 시연용 버스가 정류장 몇 m 앞에서 오기 시작할지
INTRO_SECONDS = 2.4  # 로고 애니메이션 길이 (2초 + 사라지는 시간)

# 디자인 색 (흰 바탕 + 민트 포인트 + 둥근 알약 버튼)
P = {"primary": "#33C1AD", "deep": "#13897A", "soft": "#E6F7F4", "ink": "#1F2430",
     "muted": "#8B92A0", "line": "#E6E8EC", "bg": "#F2F3F6"}


def themed(text):
    for k, v in P.items():
        text = text.replace(f"%{k.upper()}%", v)
    return text


# ------------------------------------------------------------------ 이동 수단
# 아이콘: Material Icons (Apache 2.0), 로봇은 직접 그린 전신 로봇
ICON = {
    "bus": '<svg viewBox="0 0 24 24"><path d="M4 16c0 .88.39 1.67 1 2.22V20c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1h8v1c0 '
           '.55.45 1 1 1h1c.55 0 1-.45 1-1v-1.78c.61-.55 1-1.34 1-2.22V6c0-3.5-3.58-4-8-4s-8 .5-8 4v10zm3.5 1c-.83 '
           '0-1.5-.67-1.5-1.5S6.67 14 7.5 14s1.5.67 1.5 1.5S8.33 17 7.5 17zm9 0c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 '
           '1.5.67 1.5 1.5-.67 1.5-1.5 1.5zm1.5-6H6V6h12v5z"/></svg>',
    "robot": ('<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M8 1.4h8a1 1 0 0 1 1 1V7H7V2.4a1 1 0 0 1 1-1zM10 3.2a1.05 1.05 0 1 0 0 2.1 1.05 1.05 0 1 0 0-2.1zM14 3.2a1.05 1.05 0 1 0 0 2.1 1.05 1.05 0 1 0 0-2.1zM8.2 8h7.6a1.2 1.2 0 0 1 1.2 1.2v6.6a1.2 1.2 0 0 1-1.2 1.2H8.2A1.2 1.2 0 0 1 7 15.8V9.2A1.2 1.2 0 0 1 8.2 8zM9.3 9.4h5.4a.5.5 0 0 1 .5.5v1.7a.5.5 0 0 1-.5.5H9.3a.5.5 0 0 1-.5-.5V9.9a.5.5 0 0 1 .5-.5zM9.2 13.3h1.3v1.4H9.2zM11.35 13.3h1.3v1.4h-1.3zM13.5 13.3h1.3v1.4h-1.3z"/><path d="M5.5 2.9H7v2.6H5.5zM17 2.9h1.5v2.6H17zM7 9.5v1.7L4.9 12v4.4H3.2v-5.5zM17 9.5v1.7l2.1.8v4.4h1.7v-5.5zM2.1 18a1.95 1.95 0 0 1 3.9 0H4.95a.9.9 0 0 0-1.8 0zM18 18a1.95 1.95 0 0 1 3.9 0h-1.05a.9.9 0 0 0-1.8 0zM8.7 17h2.3v5.6H7.4a.3.3 0 0 1-.3-.3v-.5c0-.6.6-1.1 1.6-1.4zM13 17h2.3v3.4c1 .3 1.6.8 1.6 1.4v.5a.3.3 0 0 1-.3.3H13z"/></svg>'),   # 로봇 전신 (직접 그림)
    "chair": '<svg viewBox="0 0 24 24"><circle cx="12" cy="4" r="2"/><path d="M19 13v-2c-1.54.02-3.09-.75-4.07-1.83l-1.29-'
             '1.43c-.17-.19-.38-.34-.61-.45-.01 0-.01-.01-.02-.01H13c-.35-.2-.75-.3-1.19-.26C10.76 7.11 10 8.04 10 '
             '9.09V15c0 1.1.9 2 2 2h5v5h2v-5.5c0-1.1-.9-2-2-2h-3v-3.45c1.29 1.07 3.25 1.94 5 1.95zm-6.17 5c-.41 1.16-1.52 '
             '2-2.83 2-1.66 0-3-1.34-3-3 0-1.31.84-2.41 2-2.83V12.1c-2.28.46-4 2.48-4 4.9 0 2.76 2.24 5 5 5 2.42 0 '
             '4.44-1.72 4.9-4h-2.07z"/></svg>',
    "walk": '<svg viewBox="0 0 24 24"><path d="M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9L7 23h2.1l1.8-8 '
            '2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 '
            '0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"/></svg>',
}
ICON["wheel"] = ICON["chair"]
KINDS = {   # name, 이/가, 색, 분당 속도(m), 탈 때 안내
    "robot": {"name": "휠체어 운반 로봇", "ga": "이", "color": "#22B3A0", "speed": 66,
              "board": "휠체어를 로봇 위로 올리면 로봇이 휠체어를 고정해요."},
    "chair": {"name": "자율주행 전동휠체어", "ga": "가", "color": "#7A5AF8", "speed": 66,
              "board": "전동휠체어에 앉아 안전벨트를 매 주세요."},
    "bus": {"name": "저상버스", "ga": "가", "color": "#2E7CF6", "speed": 400, "board": ""},
    "walk": {"name": "도보", "ga": "가", "color": "#A3A9B4", "speed": 55, "board": ""},
    "wheel": {"name": "휠체어", "ga": "가", "color": "#A3A9B4", "speed": 50, "board": ""},
}
for _k, _v in KINDS.items():
    _v["icon"] = ICON[_k]
VEHICLES = ("robot", "chair")


# ------------------------------------------------------------------ 로고·캐릭터 그림
def asset_path(name, exts=("png", "jpg", "jpeg", "webp")):
    for ext in exts:
        f = ASSETS / f"{name}.{ext}"
        if f.exists():
            return f
    return None


@st.cache_data
def _data_uri(path, mtime, kind="image"):
    ext = path.suffix.lstrip(".").lower().replace("jpg", "jpeg")
    return f"data:{kind}/{ext};base64," + base64.b64encode(path.read_bytes()).decode()


def image_uri(name):
    f = asset_path(name)
    return _data_uri(f, f.stat().st_mtime) if f else None


def smart_img(size):
    uri = image_uri("smart")
    if uri:
        return f'<img src="{uri}" alt="{AI}" style="width:{size}px;height:{size}px;object-fit:contain">'
    return f'<div style="width:{size}px;height:{size}px;border-radius:50%;background:%PRIMARY%"></div>'


st.set_page_config(page_title=APP, page_icon=str(asset_path("logo") or "🛣️"), layout="centered")

# ------------------------------------------------------------------ 디자인
st.markdown(themed("""
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css');
html, body, [class*="css"], .stApp, button, input, textarea { font-family: 'Pretendard', sans-serif !important; }
.stApp { background: #fff; color: %INK%; }
/* 화면 폭: 휴대폰 화면처럼 가운데 460px (Streamlit 버전마다 이름이 달라서 둘 다) */
.block-container, [data-testid="stMainBlockContainer"] { max-width: 460px !important; padding: 1rem 1rem 6rem !important;
    margin-left: auto !important; margin-right: auto !important; }
#MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
p, label { word-break: keep-all; }
label, [data-testid="stWidgetLabel"] p { font-weight: 800 !important; color: %INK% !important; font-size: 1.05rem !important; }

/* 좁은 화면에서도 칸 나누기(columns)가 아래로 쌓이지 않고 한 줄로 */
[data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 8px !important; }
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: 0 !important; }
/* 닫기(✕) 버튼: 작은 동그라미 */
.st-key-guide_back button, .st-key-routes_back button { width: 48px; min-height: 48px; height: 48px; padding: 0;
    border-radius: 50%; margin-left: auto; display: flex; }

/* 맨 위: 메뉴(☰) · 음성모드 */
.st-key-hdr_menu button { width: 52px; height: 52px; min-height: 52px; border-radius: 50%; background: #fff;
    border: 1px solid %LINE%; box-shadow: 0 4px 14px rgba(31,36,48,.08); padding: 0; }
.st-key-hdr_menu button p { font-size: 1.3rem; }
.st-key-hdr_menu button > div { margin: 0 !important; justify-content: center; width: 100%; }
.st-key-hdr_menu button > div > div:not(:first-child) { display: none !important; }   /* 숨긴 화살표 자리까지 없앤다 */
.st-key-hdr_menu [data-testid="stPopoverButton"] svg, .st-key-hdr_menu button [data-testid="stIconMaterial"]:last-child { display: none; }
[class*="st-key-hdr_voice"] { align-self: flex-end; margin-left: auto; }
[class*="st-key-hdr_voice"] button { border-radius: 999px; min-height: 52px; padding: 0 20px; background: #fff;
    border: 1px solid %LINE%; box-shadow: 0 4px 14px rgba(31,36,48,.08); color: %INK%; }
[class*="st-key-hdr_voice"] button p { font-weight: 800; font-size: 1.02rem; }
.st-key-hdr_voice_on button { background: %PRIMARY%; border-color: %PRIMARY%; color: #fff;
    animation: ring 1.4s ease-out infinite; }
.st-key-hdr_voice_on button:hover, .st-key-hdr_voice_on button:focus { color: #fff; border-color: %DEEP%; }
@keyframes ring { from { box-shadow: 0 0 0 0 rgba(51,193,173,.55) } to { box-shadow: 0 0 0 12px rgba(51,193,173,0) } }

/* 입력칸: 둥근 알약 */
[data-testid="stTextInput"] input { background: #fff; border-radius: 999px; border: 1px solid %LINE%;
    padding: 15px 22px; font-size: 1rem; }
[data-testid="stTextInput"] > div > div { border: 0; background: transparent; border-radius: 999px; }

/* 버튼: 흰 알약, 주요 버튼은 민트 */
.stButton > button { border-radius: 999px; font-weight: 700; min-height: 3.3rem; width: 100%;
    background: #fff; border: 1px solid %LINE%; color: %INK%; }
.stButton > button:hover { border-color: %PRIMARY%; color: %DEEP%; }
.stButton > button[kind="primary"] { background: %PRIMARY%; border-color: %PRIMARY%; color: #fff; min-height: 4rem; font-size: 1.15rem; }
.stButton > button[kind="primary"]:hover { background: %DEEP%; border-color: %DEEP%; color: #fff; }
.stButton > button:disabled, .stButton > button[kind="primary"]:disabled { background: %BG%; color: #B8BDC7; border-color: %BG%; }

/* 알약 고르기 (선택된 것은 민트) */
[data-testid="stButtonGroup"] { gap: 8px; flex-wrap: wrap; }
[data-testid^="stBaseButton-segmented_control"] { border-radius: 999px !important; border: 1px solid %LINE% !important;
    background: #fff !important; color: %INK% !important; min-height: 3.1rem; padding: 0 20px !important; font-weight: 600; }
[data-testid="stBaseButton-segmented_controlActive"] { background: %PRIMARY% !important; border-color: %PRIMARY% !important;
    color: #fff !important; font-weight: 700; }
.st-key-opts [data-testid="stButtonGroup"] > div, .st-key-opts [data-testid="stButtonGroup"] { width: 100%; }
.st-key-opts [data-testid="stElementContainer"] { width: 100% !important; }
.st-key-opts [role="group"] { display: flex; flex-wrap: nowrap; gap: 6px; width: 100%; max-width: none !important; }
.st-key-opts [data-testid^="stBaseButton-segmented_control"] { flex: 1; padding: 0 8px !important; min-width: 0; }
.st-key-opts [data-testid^="stBaseButton-segmented_control"] p { white-space: nowrap; }
.st-key-verify button p::after { content: "  ›"; font-weight: 800; }

/* 아래 메시지 칸 */
[data-testid="stChatInput"] { background: %BG% !important; border-radius: 999px !important; border: 0 !important; }
[data-testid="stChatInput"] textarea { font-size: 1rem; }
.hint { color: %MUTED%; font-size: .85rem; margin: -4px 4px 8px; }

/* 출발지·도착지 상자 */
.st-key-odbox { background: #fff; border-radius: 22px; padding: 10px 14px 4px; border: 1px solid %LINE%;
    box-shadow: 0 6px 20px rgba(31,36,48,.07); gap: 2px; }
.od { display: flex; align-items: center; gap: 10px; font-size: 1rem; font-weight: 700; padding: 6px 4px; }
.od .dot { width: 12px; height: 12px; border-radius: 50%; border: 3px solid; flex: none; }
.od .dot.s { border-color: #18B26B; } .od .dot.d { border-color: #F0445B; }
.od small { color: %MUTED%; font-weight: 600; margin-right: 2px; }
.od b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.st-key-odbox [data-testid="stTextInput"] input { border-radius: 14px; background: %BG%; border: 0; padding: 12px 16px; }
.st-key-b_edit_start button, .st-key-b_start_here button { min-height: 2.2rem; padding: 0 12px; font-size: .85rem;
    background: %BG%; border: 0; }
.st-key-b_edit_start button p, .st-key-b_start_here button p { font-size: .85rem; font-weight: 700; }
[class*="st-key-res_"] button { justify-content: flex-start; text-align: left; border-radius: 16px; min-height: 3.6rem; }

/* 경로 추천 카드 */
.odline { display: flex; align-items: center; gap: 8px; font-weight: 700; border: 1px solid %LINE%; border-radius: 18px;
    padding: 14px 16px; }
.odline span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 42%; }
.meta { color: %MUTED%; font-size: .9rem; margin: 6px 4px 2px; } .meta b { color: %PRIMARY%; }
[class*="st-key-rt_"] { position: relative; }
[class*="st-key-rtb_"] { position: absolute !important; inset: 0; z-index: 5; }
[class*="st-key-rtb_"] .stButton { height: 100% !important; }
[class*="st-key-rtb_"] button { height: 100% !important; width: 100%; opacity: 0; cursor: pointer; }
.rcard { background: #fff; border-radius: 22px; padding: 18px; border: 1px solid %LINE%; box-shadow: 0 4px 16px rgba(31,36,48,.05); }
.rcard .lbl { color: %PRIMARY%; font-weight: 800; font-size: .95rem; }
.rcard .lbl.other { color: %MUTED%; }
.rcard .t { font-size: 2.4rem; font-weight: 900; letter-spacing: -1.5px; line-height: 1.2; }
.rcard .t small { font-size: 1.1rem; font-weight: 700; margin: 0 4px 0 1px; letter-spacing: 0; }
.rcard .r { font-size: .92rem; color: %INK%; margin: 2px 0 12px; } .rcard .r span { color: %MUTED%; }
.seg { display: flex; gap: 3px; margin-bottom: 14px; }
.seg div { height: 26px; border-radius: 999px; display: flex; align-items: center; justify-content: center; gap: 2px;
    color: #fff; font-size: .72rem; font-weight: 800; min-width: 40px; }
.seg div svg { width: 15px; height: 15px; fill: #fff; flex: none; }
.steps { border-left: 2px solid %LINE%; margin-left: 9px; padding-left: 0; }
.step { display: flex; gap: 10px; align-items: flex-start; margin: 0 0 12px -10px; }
.step .ic { width: 18px; height: 18px; border-radius: 50%; display: flex; align-items: center; justify-content: center; flex: none; margin-top: 2px; }
.step .ic svg { width: 12px; height: 12px; fill: #fff; }
.step .k { font-weight: 800; font-size: .92rem; min-width: 118px; }
.step .p { font-size: .92rem; } .step .p em { font-style: normal; color: %MUTED%; margin-left: 4px; }
.chipno { display: inline-block; border: 1.5px solid #2E7CF6; color: #2E7CF6; border-radius: 6px; padding: 0 6px;
    font-weight: 800; font-size: .8rem; margin-left: 4px; }
.step.end { margin-bottom: 4px; } .step.end .ic { background: #fff; border: 3px solid %MUTED%; width: 16px; height: 16px; }
.rcard .go { margin-top: 12px; border: 1px solid %LINE%; border-radius: 14px; text-align: center; padding: 12px;
    font-weight: 800; color: %DEEP%; }
</style>
"""), unsafe_allow_html=True)

# ------------------------------------------------------------------ 상태
DEFAULTS = {"page": "splash", "nickname": "", "verified": False, "started": False, "who": "장애인",
            "wheelchair": False, "stroller": False, "voice": True, "handsfree": False,
            "say": None, "say_id": 0, "sid": secrets.token_hex(4), "listen_n": 0, "kick": False,
            "where": WHERE_SEJONG, "gps": None, "start": None, "edit_start": False, "dest": None,
            "dquery": "", "squery": "", "results": [], "routes": [], "route_i": 0, "map_ev": None,
            "guide_n": 0, "cmd": None}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
S = st.session_state


def button(label, **kw):
    return st.button(label, width="stretch", **kw)


def go(page):
    S.page = page
    st.rerun()


def embed(page, height):
    """HTML 조각을 화면에 넣는다 (새 버전은 st.iframe, 옛 버전은 components.html)."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:
        components.html(page, height=height)


def now_kst():
    return dt.datetime.now(KST)


def hm(t):
    """오후 2:26"""
    return f"{'오전' if t.hour < 12 else '오후'} {(t.hour - 1) % 12 + 1}:{t.minute:02d}"


def dur(m):
    """75 → '1시간 15분'"""
    return f"{m // 60}시간 {m % 60}분" if m >= 60 else f"{m}분"


# ------------------------------------------------------------------ 스마트 (말하는 캐릭터)
def say(text):
    """스마트가 소리 내어 말할 문장을 정한다 (말풍선에도 나온다)."""
    S.say_id += 1
    S.say = {"id": f"{S.sid}-{S.say_id}", "text": re.sub(r"\s+", " ", text).strip()}


SMART_HTML = """
<style>
  body { margin: 0; font-family: 'Pretendard', -apple-system, sans-serif; color: %INK%; }
  .hero { display: flex; flex-direction: column; align-items: center; padding-top: 4px; }
  .row { display: flex; align-items: center; gap: 10px; padding: 2px; }
  #char { transform-origin: 50% 100%; animation: bob 2.6s ease-in-out infinite; }
  #char img, #char div { display: block; }
  #char.talk { animation: hop .5s ease-in-out infinite; }
  @keyframes bob { 0%,100% { transform: translateY(0) } 50% { transform: translateY(-5px) } }
  @keyframes hop { 0%,100% { transform: translateY(0) scale(1.04,.96) } 45% { transform: translateY(-12px) scale(.96,1.05) } }
  .name { margin-top: 6px; background: #fff; border: 1px solid %LINE%; border-radius: 999px; padding: 6px 18px;
          font-weight: 800; font-size: 16px; box-shadow: 0 3px 10px rgba(31,36,48,.07); }
  .bubble { background: %BG%; border-radius: 26px; padding: 18px 24px; font-size: 17px; line-height: 1.55;
            word-break: keep-all; color: #3A3F4B; }
  .hero .bubble { margin: 16px 4px 0; align-self: stretch; }
  .row .bubble { flex: 1; padding: 12px 18px; font-size: 15px; border-radius: 20px; }
</style>
<div class="__MODE__">
  <div id="char">__CHAR__</div>
  __NAME__
  <div class="bubble" id="text"></div>
</div>
<script>
const SAY = __SAY__, VOICE = __VOICE__, SAID_KEY = "smartroad_said";
document.getElementById("text").textContent = SAY.text;
const char = document.getElementById("char");
function speak(text) {
  // 화면(부모 창)의 음성합성을 쓴다
  let synth = window.speechSynthesis, Utter = window.SpeechSynthesisUtterance;
  try { if (window.parent.speechSynthesis) { synth = window.parent.speechSynthesis; Utter = window.parent.SpeechSynthesisUtterance; } } catch (e) {}
  const u = new Utter(text.replace(/\\p{Extended_Pictographic}/gu, ""));
  u.lang = "ko-KR"; u.rate = 0.95; u.pitch = 1.15;
  char.className = "talk";
  let iv = null;
  const stop = () => { char.className = ""; clearInterval(iv); };
  u.onend = stop; u.onerror = stop;
  synth.cancel(); synth.speak(u);
  const t0 = Date.now();
  iv = setInterval(() => { if ((Date.now() - t0 > 1200 && !synth.speaking) || Date.now() - t0 > 4000 + text.length * 300) stop(); }, 300);
}
char.onclick = () => speak(SAY.text);
let said = null;
try { said = localStorage.getItem(SAID_KEY); localStorage.setItem(SAID_KEY, SAY.id); } catch (e) {}
if (VOICE && SAY.text && said !== SAY.id) speak(SAY.text);
</script>
"""


def smart(hero=False):
    """스마트 캐릭터 + 말풍선. hero: 시작 화면처럼 크게 가운데."""
    data = S.say or {"id": "", "text": f"안녕하세요! 저는 {AI}예요."}
    size = 64 if hero else 46
    page = themed(SMART_HTML.replace("__SAY__", json.dumps(data, ensure_ascii=False))
                  .replace("__MODE__", "hero" if hero else "row").replace("__CHAR__", smart_img(size))
                  .replace("__NAME__", f'<div class="name">{AI}</div>' if hero else "")
                  .replace("__VOICE__", "true" if S.voice else "false"))
    if hero:
        lines = -(-len(data["text"]) // 22)
        embed(page, height=size + 148 + lines * 27)
    else:
        lines = -(-len(data["text"]) // 24)
        embed(page, height=max(62, 28 + lines * 24))


# ------------------------------------------------------------------ 음성 (음성모드)
# 계속 듣기: 스마트 안내가 끝나면 알아서 듣고, 말이 없으면 다시 듣는다
HANDSFREE_JS = """new Promise(resolve => {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { resolve("__ERR__unsupported"); return; }
  const P = window.parent, sleep = ms => new Promise(r => setTimeout(r, ms));
  const speaking = () => { try { return P.speechSynthesis.speaking || P.speechSynthesis.pending; } catch (e) { return false; } };
  const quiet = async () => { await sleep(300); while (speaking()) await sleep(250); await sleep(250); };
  let over = false;
  const once = async () => {
    if (over) return;
    await quiet();                                   // 스마트가 말하는 동안은 듣지 않는다
    const r = new SR(); r.lang = "ko-KR"; r.interimResults = false; r.maxAlternatives = 1;
    let got = null, err = null;
    r.onresult = e => { got = e.results[0][0].transcript; };
    r.onerror = e => { err = e.error; };
    r.onend = () => {
      if (got && got.trim() && !speaking()) { over = true; resolve(got); return; }
      if (err && !["no-speech", "aborted", "network"].includes(err)) { over = true; resolve("__ERR__" + err); return; }
      setTimeout(once, 200);
    };
    try { r.start(); } catch (e) { setTimeout(once, 500); }
  };
  setTimeout(once, 600);
})"""
VOICE_ERR = {"unsupported": "이 브라우저는 음성 인식을 지원하지 않아요. 크롬이나 사파리에서 열어 주세요.",
             "not-allowed": "마이크 권한을 허용해 주세요. 주소창 왼쪽 자물쇠를 눌러 마이크를 허용하면 돼요.",
             "service-not-allowed": "마이크 권한을 허용해 주세요.",
             "audio-capture": "마이크를 찾지 못했어요."}


def header():
    """맨 위 줄(☰ 메뉴 · 음성모드) + 아래 메시지 칸. 말하거나 적은 문장을 돌려준다 (없으면 None)."""
    c1, c2 = st.columns([1, 3], vertical_alignment="center")
    with c1:
        with st.popover("☰", key="hdr_menu"):
            menu()
    with c2:
        on = S.handsfree
        if st.button("음성모드 켜짐" if on else "음성모드", key="hdr_voice_on" if on else "hdr_voice",
                     icon=":material/mic:"):
            S.handsfree = not on
            if S.handsfree:
                S.voice = True
                S.listen_n += 1
                say("음성모드를 켰어요. 이제 말로 진행할 수 있어요. " + page_hint())
            else:
                say("음성모드를 껐어요.")
            st.rerun()
    heard = listen() if S.handsfree else None
    typed = st.chat_input("메시지")
    text = typed or heard
    if text and re.search(r"음성\s*모드\s*(꺼|끄|종료)|그만\s*들어", text):
        S.handsfree = False
        say("음성모드를 껐어요.")
        st.rerun()
    return text


def listen():
    if streamlit_js_eval is None:
        return None
    text = streamlit_js_eval(js_expressions=HANDSFREE_JS, key=f"hf_{S.listen_n}")
    if text is None:
        return None
    S.listen_n += 1          # 다음 말은 새 듣기로
    S.kick = True            # 화면을 다 그린 뒤 한 번 더 실행해서 바로 다시 듣는다
    if text.startswith("__ERR__"):
        S.handsfree = False
        say(VOICE_ERR.get(text[7:], "잘 듣지 못했어요. 다시 말씀해 주세요."))
        st.rerun()
    return text


def menu():
    st.markdown(f"**{html.escape(S.nickname or '손님')}님** · {html.escape(S.who)}")
    S.where = picker("위치", [WHERE_SEJONG, WHERE_GPS], "where_pick", S.where)
    S.voice = st.toggle(f"{AI} 음성안내", S.voice)
    if S.started and button("처음 화면(지도)으로", key="m_home"):
        to_map("")
    if button("이름·인증 바꾸기", key="m_login"):
        S.started = False
        say(login_next())
        go("login")


def page_hint():
    return {"login": "이름을 말씀해 주세요.", "map": "어디로 갈까요? 도착지를 말씀해 주세요.",
            "routes": "'첫번째'처럼 경로를 골라 주세요.", "guide": "안내 중이에요."}.get(S.page, "")


def josa(word, pair):
    """받침에 맞는 조사: josa('로봇', '을/를') → '을',  josa('병원', '으로/로') → '으로'."""
    ch = re.sub(r"\s*\([^)]*\)\s*$", "", word).strip()[-1:] or " "
    code = ord(ch) - 0xAC00 if "가" <= ch <= "힣" else -1
    has, rieul = code >= 0 and code % 28 != 0, code >= 0 and code % 28 == 8
    a, b = pair.split("/")
    if pair == "으로/로":
        return a if has and not rieul else b
    return a if has else b


def norm(text):
    return re.sub(r"[\s.,!?~]", "", text or "")


def picker(label, options, key, value, **kw):
    """segmented_control. 말로 바꾼 값(value)은 화면에 반영하고, 손으로 누른 값은 덮어쓰지 않는다."""
    mark = f"_{key}_shown"
    if key not in st.session_state or st.session_state.get(mark) != value:
        st.session_state[key] = value
    got = st.segmented_control(label, options, key=key, **kw) or value
    st.session_state[mark] = got
    return got


# ------------------------------------------------------------------ 위치
def read_gps():
    if get_geolocation is None:
        return
    loc = get_geolocation(component_key=f"geo_{int(time.time() // GPS_EVERY)}")
    if loc and "coords" in loc:
        S.gps = {"lat": loc["coords"]["latitude"], "lon": loc["coords"]["longitude"],
                 "acc": loc["coords"].get("accuracy") or 999}


def here():
    if S.where == WHERE_SEJONG:
        return {**SEJONG, "name": "현위치 (세종 5-1생활권)"}
    if S.gps:
        return {"lat": S.gps["lat"], "lon": S.gps["lon"], "name": "현위치"}
    return {**SEJONG, "name": "현위치를 찾는 중…"}


def start_point():
    """출발지: '변경'으로 정한 곳이 없으면 지금 위치 (기본)."""
    return S.start or here()


# ------------------------------------------------------------------ 0. 로고 (2초 애니메이션)
SPLASH_HTML = """<!DOCTYPE html><html><head>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css">
<style>
html, body { margin: 0; height: 100%; background: #fff; overflow: hidden; }
.wrap { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center;
        animation: out .3s ease-in 2.05s forwards; }
.glow { position: absolute; width: 300px; height: 300px; border-radius: 50%; top: 50%; left: 50%;
        margin: -210px 0 0 -150px; background: radial-gradient(circle, rgba(106,216,194,.28), rgba(106,216,194,0) 68%);
        transform: scale(.3); opacity: 0; animation: glow 1.1s ease-out .05s forwards, out .3s ease-in 2.05s forwards; }
.sym { width: 124px; position: relative; opacity: 0; clip-path: inset(0 100% 0 0);
       animation: draw .7s cubic-bezier(.6,.05,.3,1) .1s forwards, pop .45s cubic-bezier(.3,1.6,.5,1) .55s; }
.sym img { width: 100%; display: block; }
.word { position: relative; margin-top: 14px; opacity: 0; transform: translateY(14px); filter: blur(6px);
        animation: up .5s ease-out .6s forwards; }
.word .wm { width: 240px; display: block; }
.word .sp { position: absolute; width: 30px; right: -27px; top: -20px; transform: scale(0) rotate(-20deg);
            transform-origin: 0% 100%; animation: spark .35s cubic-bezier(.3,1.8,.5,1) 1.05s forwards; }
.tag { margin-top: 16px; font-family: 'Pretendard', sans-serif; font-weight: 600; font-size: 15px; color: #2C6470;
       letter-spacing: .6em; opacity: 0; display: flex; align-items: center; gap: 12px;
       animation: tag .55s ease-out 1.1s forwards; }
.tag i { width: 22px; height: 1.5px; background: #2C6470; opacity: .55; }
@keyframes glow { to { transform: scale(1); opacity: 1; } }
@keyframes draw { 0% { opacity: 1; clip-path: inset(0 100% 0 0); } 100% { opacity: 1; clip-path: inset(0 0 0 0); } }
@keyframes pop { 0% { transform: scale(1); } 45% { transform: scale(1.08) translateY(-4px); } 100% { transform: scale(1); } }
@keyframes up { to { opacity: 1; transform: none; filter: none; } }
@keyframes spark { to { transform: scale(1) rotate(0); } }
@keyframes tag { to { opacity: 1; letter-spacing: .14em; } }
@keyframes out { to { opacity: 0; } }
</style></head><body><div class="glow"></div><div class="wrap">
<div class="sym"><img src="%SYM%"></div>
<div class="word"><img class="wm" src="%WORD%" alt="스마트로드"><img class="sp" src="%SPARK%"></div>
<div class="tag"><i></i>Door to door<i></i></div>
</div></body></html>"""


def page_splash():
    st.markdown("""<style>.stApp { background: #fff !important; }
        [data-testid="stMainBlockContainer"], .block-container { padding-top: 14vh !important; }</style>""",
                unsafe_allow_html=True)
    uris = {k: image_uri(k) for k in ("logo", "wordmark", "sparkle")}
    if all(uris.values()):
        embed(SPLASH_HTML.replace("%SYM%", uris["logo"]).replace("%WORD%", uris["wordmark"])
              .replace("%SPARK%", uris["sparkle"]), height=420)
        time.sleep(INTRO_SECONDS)
    go("login")


# ------------------------------------------------------------------ 1. 시작 화면
WHO = ["장애인", "고령자", "임산부", "기타 교통약자"]
WHO_DOC = {"장애인": "장애인등록증(복지카드)으로 인증",
           "고령자": "신분증으로 만 65세 이상 확인",
           "임산부": "임신확인서 또는 유모차 이용 임시증(2~3년)으로 인증",
           "기타 교통약자": "관련 기관 발급 임시증으로 인증"}
WHO_WORDS = {"장애인": ["장애"], "고령자": ["고령", "노인", "어르신", "65세"], "임산부": ["임산", "임신", "임산부"],
             "기타 교통약자": ["기타"]}
OPTS = ["휠체어", "유모차", "음성안내"]
NO_RE = re.compile(r"안\s*(써|쓰|타|사용|들|해)|아니|없어|꺼|끄")


def login_next():
    if not S.nickname:
        return "이름을 말해주시면 함께할게요!"
    if not S.verified:
        return f"{S.nickname}님, 반가워요. 교통약자 인증을 해 주세요."
    return "준비됐어요. '시작'이라고 말하거나 시작하기를 눌러 주세요."


def extract_name(text):
    t = re.sub(r"^(제|내|저의|나의)?\s*이름은\s*|^(저는|나는|전|난)\s*", "", text.strip())
    t = re.sub(r"\s*(이라고|라고)?\s*(해요|합니다|불러\s*줘)?\s*$", "", t)
    t = re.sub(r"(이에요|예요|입니다|이야|야|요|임)$", "", t.strip())
    t = norm(t)
    return t if 1 <= len(t) <= 10 else ""


def login_voice(text):
    t = norm(text)
    no = bool(NO_RE.search(text))
    did = False
    for who, words in WHO_WORDS.items():
        if any(w in t for w in words):
            S.who, did = who, True
    if "휠체어" in t:
        S.wheelchair, did = not no, True
    if "유모차" in t:
        S.stroller, did = not no, True
    if "음성안내" in t or "안내음성" in t:
        S.voice, did = not no, True
    if "인증" in t:
        S.verified, did = True, True
    if re.search(r"시작|들어가", t):
        if S.verified and S.nickname:
            start_app()
        say(login_next())
        return
    if not did:
        name = extract_name(text)
        if name:
            S.nickname = name
    say(login_next())


def start_app():
    S.started = True
    to_map(f"안녕하세요? {S.nickname}님, 어디로 갈까요? 도착지를 말하거나 검색하거나, 지도에서 눌러 주세요.", greet=True)


def page_login():
    if S.say is None:
        say(f"안녕하세요! 저는 {AI}예요. " + login_next())
    text = header()
    if text:
        login_voice(text)
        st.rerun()
    smart(hero=True)

    S.nickname = st.text_input("이름", S.nickname, placeholder="이름을 입력해 주세요").strip()
    S.who = picker("교통약자 인증", WHO, "who_pick", S.who)
    if S.verified:
        button(f"인증 완료 · {S.who}", key="verified_ok", disabled=True)
    elif button(f"인증하기 · {WHO_DOC[S.who]}", key="verify"):
        with st.spinner("인증하는 중…"):
            time.sleep(0.8)
        S.verified = True
        say(login_next())
        st.rerun()

    on = [o for o, v in zip(OPTS, (S.wheelchair, S.stroller, S.voice)) if v]
    with st.container(key="opts"):
        mark = "_opts_shown"
        if "opts_pick" not in st.session_state or st.session_state.get(mark) != on:
            st.session_state["opts_pick"] = on
        got = st.segmented_control("이용 옵션", OPTS, selection_mode="multi", key="opts_pick",
                                   label_visibility="collapsed")
        st.session_state[mark] = got
        S.wheelchair, S.stroller, S.voice = ("휠체어" in got), ("유모차" in got), ("음성안내" in got)

    ready = S.verified and S.nickname
    if button("시작하기", type="primary", disabled=not ready, key="go_start"):
        start_app()
    if not ready:
        st.markdown('<div class="hint">이름을 적고 인증하면 시작할 수 있어요.</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 2. 지도 (출발지·도착지)
PLACE_TAIL = re.compile(r"\s*(으로|로|까지|에|에서)?\s*(데려\s*다\s*(줘|주세요)|가\s*줘|가\s*주세요|가고\s*싶어(요)?|"
                        r"갈래(요)?|가자|해\s*줘|해\s*주세요|바꿔\s*줘|정해\s*줘|이야|야|요|입니다|이에요|예요)?\s*$")
PLACE_HEAD = re.compile(r"^\s*(도착지|목적지|출발지|출발|도착)\s*(는|은|를|을|가|이)?\s*")


def place_words(text):
    """'도착지는 세종충남대병원으로 가 줘' → '세종충남대병원'"""
    return PLACE_TAIL.sub("", PLACE_HEAD.sub("", text.strip())).strip()


def to_map(msg, greet=False):
    """지도 화면으로 (도착지·경로는 비운다)."""
    S.dest, S.routes, S.results, S.dquery, S.squery, S.edit_start, S.cmd = None, [], [], "", "", False, None
    if not greet and msg is not None:
        msg = f"{msg} 또 어디로 갈까요?".strip()
    if msg:
        say(msg)
    go("map")


def set_start(place):
    S.start = {"lat": place["lat"], "lon": place["lon"], "name": place["name"]}
    S.edit_start, S.results, S.squery = False, [], ""
    say(f"출발지를 {place['name']}{josa(place['name'], '으로/로')} 바꿨어요. 이제 도착지를 말씀해 주세요.")


def set_dest(place):
    """도착지를 정하면 바로 경로 추천 화면으로."""
    S.dest = {"lat": place["lat"], "lon": place["lon"], "name": place["name"]}
    S.results, S.dquery = [], ""
    S.routes = plan_routes(start_point(), S.dest)
    n = len(S.routes)
    say(f"{S.dest['name']}까지 갈 수 있는 경로 {n}개를 찾았어요. "
        + ("'첫번째', '두번째'처럼 말하거나 원하는 경로를 눌러 주세요." if n > 1 else "경로를 누르거나 '첫번째'라고 말씀해 주세요."))
    go("routes")


def map_voice(text):
    t = norm(text)
    if re.search(r"출발지?(를|을)?(변경|수정|바꾸|바꿔|다시)", t):
        S.edit_start = True
        say("출발지를 말씀하시거나 지도에서 눌러 주세요.")
        return
    if S.edit_start and re.search(r"현위치|지금위치|내위치|여기", t):
        S.start, S.edit_start = None, False
        say("출발지를 현위치로 했어요. 도착지를 말씀해 주세요.")
        return
    words = place_words(text)
    if not words:
        say(page_hint())
        return
    s = start_point()
    found = places.find_place(words, s["lat"], s["lon"])
    if not found:
        say(f"'{words}'(이)라는 곳을 찾지 못했어요. 건물 이름이나 주소로 다시 말씀해 주세요.")
        return
    if S.edit_start:
        set_start(found)
    else:
        set_dest(found)


def search(q, which):
    s = start_point()
    S.results = [dict(r, which=which) for r in places.kakao_near(q, s["lat"], s["lon"])] if q else []


def page_map():
    if S.where == WHERE_GPS:
        read_gps()
    text = header()
    if text:
        map_voice(text)
        st.rerun()
    s = start_point()
    with st.container(key="odbox"):
        c1, c2 = st.columns([4, 1.25], vertical_alignment="center")
        with c1:
            if S.edit_start:
                q = st.text_input("출발지 검색", S.squery, placeholder="출발지 검색 (장소·주소)", label_visibility="collapsed").strip()
                if q != S.squery:
                    S.squery = q
                    search(q, "start")
            else:
                st.markdown(f'<div class="od"><span class="dot s"></span><small>출발</small><b>{html.escape(s["name"])}</b></div>',
                            unsafe_allow_html=True)
        with c2:
            if S.edit_start:
                if button("현위치", key="b_start_here"):
                    S.start, S.edit_start, S.results = None, False, []
                    say("출발지를 현위치로 했어요. 도착지를 말씀해 주세요.")
                    st.rerun()
            elif button("변경", key="b_edit_start"):
                S.edit_start = True
                say("출발지를 말씀하시거나, 검색하거나, 지도에서 눌러 주세요.")
                st.rerun()
        q = st.text_input("도착지 검색", S.dquery, placeholder="어디로 갈까요? (장소·주소 검색)",
                          label_visibility="collapsed").strip()
        if q != S.dquery:
            S.dquery = q
            search(q, "dest")
    if (S.dquery or S.squery) and not S.results:
        st.markdown('<div class="hint">검색 결과가 없어요. 지도를 눌러 정해도 돼요.</div>', unsafe_allow_html=True)
    for i, r in enumerate(S.results[:5]):
        km = f"{r['dist'] / 1000:.1f}km · " if r.get("dist") else ""
        if button(f"{r['name']}  ·  {km}{r['address']}", key=f"res_{i}"):
            (set_start if r["which"] == "start" else set_dest)(r)
            st.rerun()

    ev = smartmap(cfg={"mode": "pick", "start": s, "dest": S.dest, "edit": S.edit_start, "height": 380},
                  key="pickmap", default=None)
    if ev and ev.get("n") != S.map_ev:
        S.map_ev = ev["n"]
        if ev["kind"] == "pick":
            name = places.address_of(round(ev["lat"], 5), round(ev["lon"], 5)) or "지도에서 고른 곳"
            place = {"lat": ev["lat"], "lon": ev["lon"], "name": name}
            (set_start if ev["which"] == "start" else set_dest)(place)
            st.rerun()
    smart()


# ------------------------------------------------------------------ 3. 경로 추천
def stop_name(stop, other):
    return other if stop["name"] == "이름 없는 정류장" else stop["name"]


def _leg(kind, a, b, an, bn, extra=0, route="", ready=False):
    m = stops.dist_m(a[0], a[1], b[0], b[1]) * (1.25 if kind == "bus" else 1.15)   # 길이 돌아가는 만큼
    return {"kind": kind, "from": a, "to": b, "a": an, "b": bn, "m": round(m), "route": route, "ready": ready,
            "min": max(1, round(m / KINDS[kind]["speed"])) + extra}


def plan_routes(start, dest):
    """여러 경로 추천. 휠체어 이용자는 휠체어 운반 로봇, 그 밖은 자율주행 전동휠체어를 기본으로 하고,
    멀면 저상버스를 잇는다 (하차 정류장 로봇은 미리 와서 기다린다)."""
    hero = "robot" if S.wheelchair else "walk" if S.stroller else "chair"
    own = "wheel" if S.wheelchair else "walk"
    s, d = [start["lat"], start["lon"]], [dest["lat"], dest["lon"]]
    far = stops.dist_m(*s, *d)
    cands = []
    bus = None
    if far > 800:
        b, a = stops.nearby(*s, limit=1), stops.nearby(*d, limit=1)
        if b and a and b[0]["name"] != a[0]["name"] and stops.dist_m(b[0]["lat"], b[0]["lon"], a[0]["lat"], a[0]["lon"]) > 400:
            bus = (b[0], a[0])
    if bus:
        b, a = bus
        bn, an = stop_name(b, "출발 정류장"), stop_name(a, "도착 정류장")
        low = next((x for x in stops.arrivals(b) or [] if x["low"]), None)
        route, wait = (low["route"], low["min"]) if low else ("", 6)
        bp, ap = [b["lat"], b["lon"]], [a["lat"], a["lon"]]

        # 버스 현위치: 지나가는 정류장 이름들 + (노선을 알면) 실제 버스 위치를 물어볼 번호
        bus_info = {"ahead": BUS_AHEAD, "city": low["city"] if low else None, "route_id": low["route_id"] if low else "",
                    "stops": sorted([{"name": bn, "at": 0}, {"name": an, "at": round(stops.dist_m(*bp, *ap))}]
                                    + [x for x in stops.along(bp, ap, before=BUS_AHEAD) if x["name"] not in (bn, an)],
                                    key=lambda x: x["at"])}

        def via_bus(first, last):
            return [_leg(first, s, bp, start["name"], bn, extra=3 if first in VEHICLES else 0),
                    {**_leg("bus", bp, ap, bn, an, extra=wait, route=route), **bus_info},
                    _leg(last, ap, d, an, dest["name"], ready=last in VEHICLES)]
        cands.append(via_bus(hero, hero))
        if hero in VEHICLES:
            cands.append(via_bus(own, hero))
            cands.append(via_bus(own, own))
    if hero in VEHICLES:
        cands.append([_leg(hero, s, d, start["name"], dest["name"], extra=3)])
    if far <= 2500 or not cands:
        cands.append([_leg(own, s, d, start["name"], dest["name"])])
    routes = [{"legs": legs, "min": sum(x["min"] for x in legs)} for legs in cands]
    first = routes[0]
    rest = sorted(routes[1:], key=lambda r: r["min"])
    return [first] + rest[:2]   # 첫 번째는 교통약자 맞춤 추천, 나머지는 빠른 순


def route_card(r, i):
    t0 = now_kst()
    t1 = t0 + dt.timedelta(minutes=r["min"])
    m = r["min"]
    big = (f"{m // 60}<small>시간</small>{m % 60}<small>분</small>" if m >= 60 else f"{m}<small>분</small>")
    buses = sum(1 for x in r["legs"] if x["kind"] == "bus")
    robots = sum(1 for x in r["legs"] if x["kind"] in VEHICLES)
    extra = " · ".join(x for x in (f"저상버스 {buses}회" if buses else "", f"로봇·전동휠체어 {robots}회" if robots else "") if x)
    seg = "".join(f'<div style="flex:{max(x["min"], 4)};background:{KINDS[x["kind"]]["color"]}">'
                  f'{KINDS[x["kind"]]["icon"]}{x["min"]}분</div>' for x in r["legs"])
    steps = ""
    for x in r["legs"]:
        k = KINDS[x["kind"]]
        chip = f'<span class="chipno">{html.escape(x["route"])}</span>' if x["kind"] == "bus" and x["route"] else ""
        note = " · 미리 대기" if x["ready"] else ""
        steps += (f'<div class="step"><span class="ic" style="background:{k["color"]}">{k["icon"]}</span>'
                  f'<span class="k" style="color:{k["color"]}">{k["name"]}{chip}</span>'
                  f'<span class="p">{html.escape(x["a"])}<em>{x["min"]}분{note}</em></span></div>')
    steps += (f'<div class="step end"><span class="ic"></span><span class="k" style="color:{P["muted"]}">도착</span>'
              f'<span class="p">{html.escape(r["legs"][-1]["b"])}</span></div>')
    label = "추천" if i == 0 else f"{i + 1}번째 경로"
    return (f'<div class="rcard"><div class="lbl{"" if i == 0 else " other"}">{label}</div>'
            f'<div class="t">{big}</div><div class="r">{hm(t0)} – {hm(t1)}'
            f'{f"<span> | {extra}</span>" if extra else ""}</div><div class="seg">{seg}</div>'
            f'<div class="steps">{steps}</div><div class="go">이 경로로 안내 시작</div></div>')


ORDINAL = [r"첫|1번|일번|하나|처음거", r"두|둘|2번|이번째", r"세|셋|3번|삼번"]


def choose(i):
    S.route_i, S.guide_n, S.cmd = i, S.guide_n + 1, None
    first = S.routes[i]["legs"][0]
    if first["kind"] in VEHICLES:
        k = KINDS[first["kind"]]
        say(f"{i + 1}번째 경로로 안내할게요. {k['name']}{k['ga']} 출발지로 자율주행해서 오고 있어요.")
    else:
        say(f"{i + 1}번째 경로로 안내를 시작할게요.")
    go("guide")


def routes_voice(text):
    t = norm(text)
    if re.search(r"뒤로|다시|취소|처음|다른곳", t):
        to_map("", greet=True)
    for i, pat in enumerate(ORDINAL):
        if re.search(pat, t) and i < len(S.routes):
            choose(i)
    say("'첫번째', '두번째'처럼 경로를 골라 주세요.")


def odline(back_key):
    s, d = start_point(), S.dest
    c1, c2 = st.columns([6, 1], vertical_alignment="center")
    with c1:
        st.markdown(f'<div class="odline"><span class="od" style="padding:0"><span class="dot s"></span></span>'
                    f'<span>{html.escape(s["name"])}</span>→<span class="od" style="padding:0"><span class="dot d"></span></span>'
                    f'<span>{html.escape(d["name"])}</span></div>',
                    unsafe_allow_html=True)
    with c2:
        return button("✕", key=back_key)


def page_routes():
    if not S.routes:
        to_map("", greet=True)
    text = header()
    if text:
        routes_voice(text)
        st.rerun()
    if odline("routes_back"):
        to_map("어디로 갈까요? 도착지를 말씀해 주세요.", greet=True)
    smart()
    st.markdown(f'<div class="meta">오늘 <b>{now_kst():%H:%M} 출발</b> · 교통약자 맞춤 추천순</div>', unsafe_allow_html=True)
    for i, r in enumerate(S.routes):
        with st.container(key=f"rt_{i}"):
            st.markdown(route_card(r, i), unsafe_allow_html=True)
            if button(f"{i + 1}번째 경로 선택", key=f"rtb_{i}"):
                choose(i)


# ------------------------------------------------------------------ 4. 안내 (이동 현황)
def guide_cmd(action):
    S.cmd = {"n": (S.cmd or {"n": 0})["n"] + 1, "action": action}


def guide_voice(text):
    t = norm(text)
    if re.search(r"예약", t):
        guide_cmd("reserve")
    elif re.search(r"건너뛰|빨리", t):
        guide_cmd("skip")
    elif re.search(r"출발|탔|탑승", t):
        guide_cmd("depart")
    elif re.search(r"도착|내렸", t):
        guide_cmd("alight")
    elif re.search(r"종료|취소|그만|처음", t):
        to_map("안내를 종료했어요.")


def live_buses(legs):
    """지금 경로의 버스 노선을 달리는 실제 버스들 (위치 API를 쓸 수 없으면 빈 목록)."""
    return [{**b, "route": x["route"]} for x in legs if x["kind"] == "bus" and x.get("route_id")
            for b in stops.bus_positions(x.get("city"), x["route_id"])]


def page_guide():
    if not S.routes:
        to_map("", greet=True)
    text = header()
    if text:
        guide_voice(text)
    r = S.routes[S.route_i]
    s, d = start_point(), S.dest
    c1, c2 = st.columns([6, 1], vertical_alignment="center")
    with c1:
        st.markdown(f'<div class="odline" style="flex-direction:column;align-items:stretch;gap:0;padding:6px 16px">'
                    f'<div class="od"><span class="dot s"></span><b>{html.escape(s["name"])}</b></div>'
                    f'<div style="border-top:1px solid {P["line"]}"></div>'
                    f'<div class="od"><span class="dot d"></span><b>{html.escape(d["name"])}</b></div></div>',
                    unsafe_allow_html=True)
    with c2:
        if button("✕", key="guide_back"):
            to_map("안내를 종료했어요.")
    t0 = now_kst()
    cfg = {"mode": "guide", "legs": r["legs"], "kinds": KINDS, "voice": S.voice, "cmd": S.cmd, "height": 330,
           "range": f"{hm(t0)} – {hm(t0 + dt.timedelta(minutes=r['min']))} · {dur(r['min'])}",
           "autobus": bool(S.wheelchair or S.stroller)}
    live = any(x.get("route_id") for x in r["legs"])   # 노선을 알 때만 실제 버스 위치를 주기적으로 다시 확인
    st.fragment(guide_map, run_every=BUS_EVERY if live else None)(cfg)


def guide_map(cfg):
    cfg = {**cfg, "live": live_buses(cfg["legs"])}
    ev = smartmap(cfg=cfg, key=f"guide_{S.guide_n}", default=None)
    if ev and ev.get("n") != S.map_ev:
        S.map_ev = ev["n"]
        if ev["kind"] == "done":
            to_map("이용해주셔서 감사합니다. 또 어디로 갈까요? 도착지를 입력해주세요.", greet=True)
        elif ev["kind"] == "stop":
            to_map("안내를 종료했어요.")


# ------------------------------------------------------------------ 시작
if S.page not in ("splash", "login") and not S.started:
    S.page = "login"
{"splash": page_splash, "login": page_login, "map": page_map, "routes": page_routes,
 "guide": page_guide}[S.page]()
if S.kick:   # 음성모드: 들은 말을 처리했으면 바로 다음 듣기를 시작
    S.kick = False
    st.rerun()
