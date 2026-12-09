"""스마트로드 - 국가시범도시(세종 5-1생활권) 교통약자 이동 지원 서비스 (Streamlit)

기획서 흐름
1. 이름 + 교통약자 인증 (시연용 가버튼)
2. AI '스마트'가 "안녕하세요? OO님, 무엇을 도와드릴까요?" 하고 버튼 3개를 보여 준다
   - 저상버스 예약: GPS로 정류장 10m 안에 들어오면 예약 버튼에 불이 들어온다 → 자율주행버스 안전요원님 단말기로 전달
   - 휠체어 운반 로봇: 주차로봇처럼 휠체어 밑으로 들어가 목적지까지 자율주행 (택시처럼 호출)
   - 자율주행 전동휠체어: 휠체어가 없는 교통약자를 태우고 목적지까지 자율주행 (택시처럼 호출)
3. 도착하면 "이용해주셔서 감사합니다" → 로봇은 자리로 돌아가고, 앱은 첫 화면으로
로봇·전동휠체어·예약 알림은 아직 없는 서비스라 화면에서 가상으로 보여 준다.

디자인: 흰 바탕 + 초록 포인트 + 검정 버튼, 지도 중심 (유니버설 디자인 길찾기 앱 느낌)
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
from callmap import callmap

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
BUS_NEAR_M = 10      # 정류장에서 이만큼(m) 안에 들어오면 예약 버튼에 불이 들어온다
GPS_EVERY = 5        # 위치 확인 주기 (초)

SERVICES = {
    "robot": {"icon": "🤖", "name": "휠체어 운반 로봇", "vehicle": "로봇",
              "desc": "휠체어 밑으로 들어가 휠체어째 목적지까지 자율주행해요",
              "board": "로봇이 도착했어요. 휠체어를 로봇 위로 올려 주세요. 로봇이 휠체어를 고정해요."},
    "chair": {"icon": "🦽", "name": "자율주행 전동휠체어", "vehicle": "전동휠체어",
              "desc": "휠체어가 없어도 괜찮아요. 태우고 목적지까지 자율주행해요",
              "board": "전동휠체어가 도착했어요. 앉으신 뒤 안전벨트를 매 주세요."},
}

# 디자인 색 (흰 바탕 + 초록 포인트 + 검정 버튼)
P = {"primary": "#1FA595", "deep": "#0B7A70", "soft": "#E3F5F2", "ink": "#14171C",
     "muted": "#8A919B", "line": "#ECEEF1", "bg": "#F4F5F7"}


def themed(text):
    for k, v in P.items():
        text = text.replace(f"%{k.upper()}%", v)
    return text


# ------------------------------------------------------------------ 로고·캐릭터 그림
def asset_path(name):
    """assets/logo.png, assets/smart.png 처럼 넣어 둔 그림 (png·jpg·webp 아무거나)."""
    for ext in ("png", "jpg", "jpeg", "webp"):
        f = ASSETS / f"{name}.{ext}"
        if f.exists():
            return f
    return None


@st.cache_data
def _data_uri(path, mtime):
    ext = path.suffix.lstrip(".").lower().replace("jpg", "jpeg")
    return f"data:image/{ext};base64," + base64.b64encode(path.read_bytes()).decode()


def image_uri(name):
    f = asset_path(name)
    return _data_uri(f, f.stat().st_mtime) if f else None


# 캐릭터 그림이 아직 없을 때 쓰는 기본 '스마트' (초록 얼굴 + 안테나)
SMART_SVG = themed("""<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">
<line x1="60" y1="18" x2="60" y2="6" stroke="%INK%" stroke-width="3" stroke-linecap="round"/>
<circle cx="60" cy="6" r="5" fill="%INK%"/>
<circle cx="60" cy="62" r="46" fill="%PRIMARY%"/>
<ellipse cx="60" cy="66" rx="34" ry="30" fill="#fff" opacity=".16"/>
<ellipse cx="44" cy="56" rx="7" ry="9" fill="#fff"/><circle cx="45" cy="58" r="4" fill="%INK%"/>
<ellipse cx="76" cy="56" rx="7" ry="9" fill="#fff"/><circle cx="77" cy="58" r="4" fill="%INK%"/>
<circle cx="34" cy="74" r="6" fill="#FF8FA3" opacity=".55"/><circle cx="86" cy="74" r="6" fill="#FF8FA3" opacity=".55"/>
<ellipse class="mouth" cx="60" cy="80" rx="9" ry="5" fill="#fff"/>
</svg>""")

# 로고 그림이 없을 때: 검정 둥근 네모 안에 초록 길 모양
LOGO_SVG = themed("""<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg">
<rect width="64" height="64" rx="16" fill="%INK%"/>
<path d="M20 48 C20 36 44 34 44 22 C44 16 39 14 34 14" stroke="%PRIMARY%" stroke-width="7" fill="none" stroke-linecap="round"/>
<circle cx="20" cy="48" r="5" fill="%PRIMARY%"/>
</svg>""")


def smart_img(size):
    uri = image_uri("smart")
    if uri:
        return f'<img src="{uri}" alt="{AI}" style="width:{size}px;height:{size}px;object-fit:contain">'
    return f'<div style="width:{size}px;height:{size}px">{SMART_SVG}</div>'


def logo_img(size):
    uri = image_uri("logo")
    if uri:
        return f'<img src="{uri}" alt="{APP}" style="height:{size}px;object-fit:contain;border-radius:{size // 4}px">'
    return f'<span style="display:inline-block;width:{size}px;height:{size}px">{LOGO_SVG}</span>'


st.set_page_config(page_title=APP, page_icon=str(asset_path("logo") or "🛣️"), layout="centered")

# ------------------------------------------------------------------ 디자인
st.markdown(themed("""
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css');
html, body, [class*="css"], .stApp, button, input, textarea { font-family: 'Pretendard', sans-serif !important; }
.stApp { background: %BG%; color: %INK%; }
/* 화면 폭: 휴대폰 화면처럼 가운데 460px (Streamlit 버전마다 이름이 달라서 둘 다) */
.block-container, [data-testid="stMainBlockContainer"] { max-width: 460px !important; padding: 1rem 1rem 5rem !important;
    margin-left: auto !important; margin-right: auto !important; }
#MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
h1, h2, h3, h4 { color: %INK%; letter-spacing: -0.5px; }

/* 위쪽 머리 */
.topbar { display: flex; justify-content: space-between; align-items: center; margin: 2px 2px 10px; }
.topbar .brand { display: flex; align-items: center; gap: 9px; font-size: 1.2rem; font-weight: 800; color: %INK%; }
.chip { background: #fff; border: 1px solid %LINE%; border-radius: 999px; padding: 5px 12px;
        font-size: .8rem; font-weight: 600; color: %INK%; }

/* 카드 */
.card { background: #fff; border-radius: 20px; padding: 18px; margin: 8px 0;
        box-shadow: 0 4px 18px rgba(20,23,28,.06); color: %INK%; }
.card .label { color: %MUTED%; font-size: .85rem; font-weight: 600; }
.card h3 { margin: 2px 0 6px; font-size: 1.3rem; font-weight: 800; }
.card .big { font-size: 2.2rem; font-weight: 800; letter-spacing: -1px; }
.card .big small { font-size: 1rem; font-weight: 700; margin-left: 2px; }
.card .sub { color: %MUTED%; font-size: .88rem; }
.card.green { background: %PRIMARY%; color: #fff; }
.card.green .label, .card.green .sub { color: rgba(255,255,255,.85); }
.tag { display: inline-block; border-radius: 999px; padding: 2px 9px; font-size: .75rem; font-weight: 700; }
.tag.low { background: %SOFT%; color: %DEEP%; }
.tag.dark { background: %INK%; color: #fff; }
.arr { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-top: 1px solid %LINE%; }
.arr b { font-size: 1.05rem; min-width: 54px; }
.arr .when { margin-left: auto; font-weight: 800; }
.arr .when.soon { color: %PRIMARY%; }
.steps { margin: 10px 0 0; padding: 0; list-style: none; }
.steps li { position: relative; padding: 0 0 12px 26px; font-size: .95rem; }
.steps li::before { content: ""; position: absolute; left: 6px; top: 5px; width: 10px; height: 10px;
                    border-radius: 50%; background: %PRIMARY%; }
.steps li::after { content: ""; position: absolute; left: 10px; top: 17px; bottom: 0; width: 2px; background: %SOFT%; }
.steps li:last-child::after { display: none; }
.notify { background: %INK%; color: #fff; border-radius: 16px; padding: 14px 16px; margin-top: 12px; font-size: .95rem; }
.notify small { color: #9aa3ae; display: block; margin-bottom: 6px; font-size: .78rem; }
.demo { color: %MUTED%; font-size: .78rem; margin-top: 8px; }

/* 로그인 */
.hero { padding: 26px 4px 8px; }
.hero .kicker { color: %PRIMARY%; font-weight: 800; font-size: .9rem; margin: 14px 0 4px; }
.hero h1 { font-size: 2.6rem; font-weight: 900; margin: 0; line-height: 1.1; letter-spacing: -1.5px; }
.hero p { color: %INK%; font-size: 1.15rem; font-weight: 700; margin: 10px 0 0; line-height: 1.4; }
.hero .en { color: %MUTED%; font-size: .85rem; font-weight: 500; margin-top: 4px; }

/* 입력칸 */
[data-testid="stTextInput"] input { background: #fff; border-radius: 14px; border: 1px solid %LINE%;
    padding: 14px; font-size: 1rem; }
[data-testid="stTextInput"] > div > div { border: 0; background: transparent; }
label, [data-testid="stWidgetLabel"] p { font-weight: 700 !important; color: %INK% !important; }

/* 버튼: 기본은 흰색, 주요 버튼은 검정 (경로 시작 버튼 느낌) */
.stButton > button { border-radius: 14px; font-weight: 700; min-height: 3.1rem; width: 100%;
    background: #fff; border: 1px solid %LINE%; color: %INK%; }
.stButton > button:hover { border-color: %INK%; color: %INK%; }
.stButton > button[kind="primary"] { background: %INK%; border-color: %INK%; color: #fff; min-height: 3.6rem; font-size: 1.05rem; }
.stButton > button[kind="primary"]:hover { background: #000; color: #fff; }
.stButton > button:disabled { background: #E9EBEE; color: #B4B9C0; border-color: #E9EBEE; }

/* 알약 선택 (선택된 것은 검정) */
[data-testid="stBaseButton-segmented_control"] { background: #fff; border-color: %LINE% !important; color: %INK%; font-weight: 600; }
[data-testid="stBaseButton-segmented_controlActive"] { background: %INK% !important; border-color: %INK% !important; color: #fff !important; font-weight: 700; }

/* 첫 화면 메뉴 카드 */
[class*="st-key-menu_"] button { min-height: 5.6rem; justify-content: flex-start; text-align: left;
    padding: 0 22px; border: 0; border-radius: 20px; box-shadow: 0 4px 18px rgba(20,23,28,.06); }
[class*="st-key-menu_"] button p { font-size: 1.25rem; font-weight: 800; }
[class*="st-key-menu_"] button > div { justify-content: flex-start; width: 100%; }
p, .card, .hero p { word-break: keep-all; }
[class*="st-key-menu_"] button:hover { box-shadow: 0 0 0 2px %INK% inset; }
.st-key-menu_best button { background: %PRIMARY%; color: #fff; }
.st-key-menu_best button:hover { color: #fff; box-shadow: 0 0 0 2px %DEEP% inset; }
/* '추천' 표시: 작은 빨간 배지 */
.st-key-menu_best button p span { display: inline-block; vertical-align: middle; margin-left: 8px; padding: 2px 9px;
  font-size: .72rem !important; font-weight: 800; line-height: 1.5; color: #E5383B !important;
  background: #fff; border-radius: 999px; box-shadow: 0 1px 3px rgba(0,0,0,.12); }
.menu-desc { color: %MUTED%; font-size: .85rem; margin: -6px 6px 12px; }

/* 저상버스 예약 버튼: 정류장 10m 안이면 초록 불이 들어온다 */
.st-key-bus_lit button { background: %PRIMARY% !important; border: 0 !important; color: #fff !important;
    min-height: 4.6rem; animation: glow 1s ease-in-out infinite alternate; }
.st-key-bus_lit button p, .st-key-bus_dark button p { font-size: 1.3rem; font-weight: 800; }
.st-key-bus_dark button { min-height: 4.6rem; }
@keyframes glow { from { box-shadow: 0 0 4px 2px rgba(31,165,149,.35) } to { box-shadow: 0 0 22px 8px rgba(31,165,149,.75) } }

/* 🎙️ 음성으로 진행 */
[class*="st-key-mic_"] button { background: %PRIMARY%; border: 0; color: #fff; min-height: 3.4rem; }
[class*="st-key-mic_"] button:hover { background: %DEEP%; color: #fff; }
[class*="st-key-mic_"] button p { font-size: 1.1rem; font-weight: 800; }
.listening { display: flex; align-items: center; gap: 10px; justify-content: center; background: %INK%; color: #fff;
             border-radius: 14px; min-height: 3.4rem; font-weight: 800; font-size: 1.05rem; }
.pulse { width: 12px; height: 12px; border-radius: 50%; background: %PRIMARY%; animation: pulse 1s ease-out infinite; }
@keyframes pulse { from { box-shadow: 0 0 0 0 rgba(31,165,149,.8) } to { box-shadow: 0 0 0 14px rgba(31,165,149,0) } }
[data-testid="stChatInput"] textarea { font-size: .95rem; }
[data-testid="stToggle"] p { font-weight: 600 !important; }
</style>
"""), unsafe_allow_html=True)

# ------------------------------------------------------------------ 상태
DEFAULTS = {"page": "login", "nickname": "", "verified": False, "who": "장애인", "wheelchair": False,
            "voice": True, "say": None, "say_id": 0, "sid": secrets.token_hex(4),
            "where": WHERE_SEJONG, "gps": None, "bus_demo": False, "bus_lit": False, "bus_booking": None,
            "service": "robot", "dest": None, "results": [], "query": "",
            "stroller": False, "handsfree": False, "kick": False, "listen_n": 0, "last_heard": "", "bus_now": None,
            "start": None, "edit": None, "cmd": None, "trip_phase": "setup", "map_ev": None}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
S = st.session_state


def button(label, **kw):
    """화면 폭에 꽉 차는 버튼 (Streamlit 기본은 글자 길이만큼)."""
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


def topbar():
    uses = [x for x, on in (("♿ 휠체어", S.wheelchair), ("👶 유모차", S.stroller)) if on]
    chip = (f"{S.nickname}님 · " if S.nickname else "") + (" · ".join(uses) or S.who)
    st.markdown(f'<div class="topbar"><span class="brand">{logo_img(34)}{APP}</span>'
                f'<span class="chip">{html.escape(chip)}</span></div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 스마트 (말하는 캐릭터)
def say(text):
    """스마트가 소리 내어 말할 문장을 정한다 (화면 위 말풍선에도 나온다)."""
    S.say_id += 1
    S.say = {"id": f"{S.sid}-{S.say_id}", "text": re.sub(r"\s+", " ", text).strip()}


SMART_HTML = """
<style>
  body { margin: 0; font-family: 'Pretendard', -apple-system, sans-serif; }
  .box { display: flex; gap: 12px; align-items: center; background: #fff; border-radius: 20px;
         padding: 14px 16px 14px 12px; box-shadow: 0 4px 18px rgba(20,23,28,.06); margin: 2px 4px 10px; }
  .who { width: 76px; flex: none; text-align: center; }
  #char { width: 70px; height: 70px; margin: 0 auto; transform-origin: 50% 100%; animation: bob 2.6s ease-in-out infinite; }
  #char svg, #char img { width: 100%; height: 100%; }
  .shadow { width: 44px; height: 7px; margin: -2px auto 0; border-radius: 50%; background: rgba(0,0,0,.12);
            animation: shade 2.6s ease-in-out infinite; }
  #char.talk { animation: hop .5s ease-in-out infinite; }
  #char.talk + .shadow { animation: shade .5s ease-in-out infinite; }
  #char.talk .mouth { animation: mouth .18s ease-in-out infinite alternate; transform-box: fill-box; transform-origin: center; }
  @keyframes bob { 0%,100% { transform: translateY(0) } 50% { transform: translateY(-5px) } }
  @keyframes hop { 0%,100% { transform: translateY(0) scale(1.04,.96) } 45% { transform: translateY(-13px) scale(.96,1.05) } }
  @keyframes shade { 0%,100% { transform: scale(1); opacity: 1 } 45% { transform: scale(.7); opacity: .6 } }
  @keyframes mouth { from { transform: scaleY(.3) } to { transform: scaleY(1.4) } }
  .txt { flex: 1; }
  .name { font-size: 12px; font-weight: 800; color: %PRIMARY%; margin-bottom: 3px; }
  #text { color: %INK%; font-size: 16px; line-height: 1.4; font-weight: 800; letter-spacing: -0.3px; word-break: keep-all; }
  #again { margin-top: 6px; border: 0; background: %BG%; color: %MUTED%; border-radius: 999px;
           padding: 4px 10px; font-size: 12px; font-weight: 600; font-family: inherit; cursor: pointer; }
</style>
<div class="box">
  <div class="who"><div id="char">__CHAR__</div><div class="shadow"></div></div>
  <div class="txt"><div class="name">AI __AI__</div><div id="text"></div><button id="again">🔊 다시 듣기</button></div>
</div>
<script>
const SAY = __SAY__, VOICE = __VOICE__, SAID_KEY = "smartroad_said";
document.getElementById("text").textContent = SAY.text;
const char = document.getElementById("char");
function speak(text) {
  // 화면(부모 창)의 음성합성을 쓴다 → 앞에서 버튼을 누른 적이 있으면 소리가 자동으로 나온다
  let synth = window.speechSynthesis, Utter = window.SpeechSynthesisUtterance;
  try { if (window.parent.speechSynthesis) { synth = window.parent.speechSynthesis; Utter = window.parent.SpeechSynthesisUtterance; } } catch (e) {}
  const u = new Utter(text.replace(/\\p{Extended_Pictographic}/gu, ""));   // 이모지는 읽지 않는다
  u.lang = "ko-KR"; u.rate = 0.95; u.pitch = 1.15;
  char.className = "talk";
  let iv = null;
  const stop = () => { char.className = ""; clearInterval(iv); };
  u.onend = stop; u.onerror = stop;
  synth.cancel(); synth.speak(u);
  const t0 = Date.now();  // onend가 안 오는 브라우저도 있어서 직접 확인한다
  iv = setInterval(() => { if ((Date.now() - t0 > 1200 && !synth.speaking) || Date.now() - t0 > 4000 + text.length * 300) stop(); }, 300);
}
document.getElementById("again").onclick = () => speak(SAY.text);
let said = null;
try { said = localStorage.getItem(SAID_KEY); localStorage.setItem(SAID_KEY, SAY.id); } catch (e) {}
if (VOICE && SAY.text && said !== SAY.id) speak(SAY.text);
</script>
"""


def smart_panel():
    """화면 위쪽의 스마트: 통통 튀며 말풍선의 말을 읽어 준다 (같은 말은 한 번만 소리 낸다)."""
    data = S.say or {"id": "", "text": f"안녕하세요! 저는 {AI}예요."}
    page = themed(SMART_HTML.replace("__SAY__", json.dumps(data, ensure_ascii=False))
                  .replace("__CHAR__", smart_img(70)).replace("__AI__", AI)
                  .replace("__VOICE__", "true" if S.voice else "false"))
    lines = -(-len(data["text"]) // 18)          # 한 줄에 약 18자 → 말이 길면 말풍선을 키운다
    embed(page, height=150 + max(0, lines - 3) * 23)


# ------------------------------------------------------------------ 위치
def picker(label, options, key, value, **kw):
    """segmented_control. 말로 바꾼 값(value)은 화면에 반영하고, 손으로 누른 값은 덮어쓰지 않는다."""
    mark = f"_{key}_shown"
    if key not in st.session_state or st.session_state.get(mark) != value:
        st.session_state[key] = value
    got = st.segmented_control(label, options, key=key, **kw) or value
    st.session_state[mark] = got
    return got


def where_box():
    """시연 위치(세종 5-1생활권) 또는 내 실제 GPS 위치를 고른다."""
    S.where = picker("위치", [WHERE_SEJONG, WHERE_GPS], f"where_{S.page}", S.where,
                     label_visibility="collapsed")
    if S.where == WHERE_GPS and get_geolocation is None:
        st.warning("GPS를 쓰려면 `pip install streamlit-js-eval` 후 다시 실행해 주세요.")


def read_gps():
    """브라우저에서 위치를 읽어 S.gps 에 저장한다 (키를 몇 초마다 바꿔야 새로 읽는다)."""
    if get_geolocation is None:
        return
    loc = get_geolocation(component_key=f"geo_{int(time.time() // GPS_EVERY)}")
    if loc and "coords" in loc:
        S.gps = {"lat": loc["coords"]["latitude"], "lon": loc["coords"]["longitude"],
                 "acc": loc["coords"].get("accuracy") or 999}


def here():
    """지금 위치 {lat, lon, acc, name}. GPS를 아직 못 받았으면 None."""
    if S.where == WHERE_SEJONG:
        return {**SEJONG, "acc": 0}
    return {**S.gps, "name": "현위치"} if S.gps else None


# ------------------------------------------------------------------ 음성 입력 (말로 누르기)
# 계속 듣기: 버튼 없이 스마트 안내가 끝나면 알아서 듣고, 말이 없으면 다시 듣는다 (스마트워치처럼 손 안 쓰고)
HANDSFREE_JS = """new Promise(resolve => {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { resolve("__ERR__unsupported"); return; }
  const P = window.parent, sleep = ms => new Promise(r => setTimeout(r, ms));
  const speaking = () => { try { return P.speechSynthesis.speaking || P.speechSynthesis.pending; } catch (e) { return false; } };
  const quiet = async () => { await sleep(300); while (speaking()) await sleep(250); await sleep(250); };
  let over = false;
  const once = async () => {
    if (over) return;
    await quiet();                                   // 스마트가 말하는 동안은 듣지 않는다 (제 목소리를 듣지 않게)
    const r = new SR(); r.lang = "ko-KR"; r.interimResults = false; r.maxAlternatives = 1;
    let got = null, err = null;
    r.onresult = e => { got = e.results[0][0].transcript; };
    r.onerror = e => { err = e.error; };
    r.onend = () => {
      if (got && got.trim() && !speaking()) { over = true; resolve(got); return; }
      if (err && !["no-speech", "aborted", "network"].includes(err)) { over = true; resolve("__ERR__" + err); return; }
      setTimeout(once, 200);                         // 조용했으면 다시 듣기
    };
    try { r.start(); } catch (e) { setTimeout(once, 500); }
  };
  setTimeout(once, 600);                             // 새 화면의 안내가 시작될 틈
})"""
VOICE_ERR = {"unsupported": "이 브라우저는 말로 입력하기를 지원하지 않아요. 크롬이나 사파리에서 열어 주세요.",
             "not-allowed": "마이크 권한을 허용해 주세요. 주소창 왼쪽 자물쇠를 눌러 마이크를 허용하면 돼요.",
             "service-not-allowed": "마이크 권한을 허용해 주세요.",
             "no-speech": "잘 듣지 못했어요. '음성으로 진행'을 누르고 다시 말씀해 주세요.",
             "audio-capture": "마이크를 찾지 못했어요."}


def voice_box():
    """🎙️ 음성으로 진행 버튼 + 아래 글 입력창. 들은(적은) 문장을 한 번만 돌려준다. 없으면 None."""
    heard = None
    with st.container(key="voicebox"):   # 화면 위치가 바뀌지 않게 상자 하나로 (지도가 다시 만들어지지 않도록)
        heard = _mic()
    typed = st.chat_input("말 대신 글로 입력해도 돼요")
    text = typed or heard
    if text:
        S.last_heard = text
    return text


def _mic():
    if streamlit_js_eval is None:
        st.caption("말로 진행하려면 `pip install streamlit-js-eval` 후 다시 실행해 주세요.")
        return None
    if S.handsfree:
        return _handsfree()
    if button("🎙️  음성으로 진행", key=f"mic_{S.page}", help="버튼 없이 말만으로 다음 화면까지 진행해요"):
        S.handsfree = True
        S.listen_n += 1
        st.rerun()
    return None


def _handsfree():
    """음성으로 진행(계속 듣기): 들은 말을 돌려주고, 다음 실행에서 새로 듣기 시작한다."""
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown('<div class="listening"><span class="pulse"></span>계속 듣는 중 · 그냥 말씀하세요</div>',
                    unsafe_allow_html=True)
    with c2:
        if button("⏸ 멈추기", key=f"hf_off_{S.page}"):
            S.handsfree = False
            st.rerun()
    text = streamlit_js_eval(js_expressions=HANDSFREE_JS, key=f"hf_{S.listen_n}")
    if text is None:
        return None
    S.listen_n += 1          # 다음 말은 새 듣기로
    S.kick = True            # 화면을 다 그린 뒤 한 번 더 실행해서 바로 다시 듣는다
    if text.startswith("__ERR__"):
        S.handsfree = False
        say(VOICE_ERR.get(text[7:], "잘 듣지 못했어요. 다시 말씀해 주세요."))
        st.rerun()
    if re.search(r"(그만|멈춰|중지)\s*(들어|듣기)?", text) and len(norm(text)) <= 8:
        S.handsfree = False
        say("계속 듣기를 멈췄어요. 다시 켜려면 '음성으로 진행' 버튼을 눌러 주세요.")
        st.rerun()
    return text


def josa(word, pair):
    """받침에 맞는 조사: josa('로봇', '을/를') → '을',  josa('병원', '으로/로') → '으로'."""
    ch = word.strip()[-1:] or " "
    code = ord(ch) - 0xAC00 if "가" <= ch <= "힣" else -1
    has, rieul = code >= 0 and code % 28 != 0, code >= 0 and code % 28 == 8
    a, b = pair.split("/")
    if pair == "으로/로":
        return a if has and not rieul else b
    return a if has else b


def norm(text):
    return re.sub(r"[\s.,!?~]", "", text or "")


def best_match(text, options):
    """options: {이름: [비슷한 말…]} 중 말한 것과 가장 가까운 이름. 없으면 None.
    말 속에 들어 있는 낱말 중 가장 긴 것을 고르고, 없으면 발음이 비슷한 것을 고른다."""
    t = norm(text)
    found = [(len(w), name) for name, words in options.items() for w in words if w in t]
    if found:
        return max(found)[1]
    score, name = max((difflib.SequenceMatcher(None, t, w).ratio(), name)
                      for name, words in options.items() for w in words)
    return name if score >= 0.6 else None


# ------------------------------------------------------------------ 1. 로그인 화면
WHO = ["장애인", "고령자", "임산부", "기타 교통약자"]
WHO_DOC = {"장애인": "장애인등록증(복지카드)으로 인증",
           "고령자": "신분증으로 만 65세 이상 확인",
           "임산부": "임신확인서 또는 출산 후 유모차 이용 임시증(2~3년)으로 인증",
           "기타 교통약자": "관련 기관에서 발급한 임시증으로 인증"}
WHO_WORDS = {"장애인": ["장애"], "고령자": ["고령", "노인", "어르신", "65세"], "임산부": ["임산", "임신", "임산부"],
             "기타 교통약자": ["기타"]}
NO_RE = re.compile(r"안\s*(써|쓰|타|사용)|아니|없어|안\s*해")


def login_next():
    """로그인에서 아직 안 한 것을 스마트가 안내한다."""
    if not S.nickname:
        return "이름을 말씀해 주세요. '음성으로 진행'을 누르고 '김민지'처럼 말하면 돼요."
    if not S.verified:
        return f"{S.nickname}님, 반가워요. '인증하기'라고 말씀해 주세요."
    return "준비됐어요. '시작'이라고 말씀해 주세요."


def verify():
    S.verified = True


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
    if "인증" in t:
        verify()
        did = True
    if re.search(r"시작|출발|들어가", t):
        if S.verified and S.nickname:
            go_home()
        say(login_next())
        return
    if not did:
        name = extract_name(text)
        if name:
            S.nickname = name
    say(login_next())


def page_login():
    st.markdown(f'<div class="hero">{logo_img(60)}<div class="kicker">국가시범도시 · 세종 5-1생활권</div>'
                f'<h1>{APP}</h1><p>교통약자의 이동권 보장을 위한<br>AI 이동 지원 서비스</p></div>',
                unsafe_allow_html=True)
    if S.say is None:
        say(f"안녕하세요! 저는 {AI}예요. " + login_next())
    smart_panel()
    text = voice_box()
    if text:
        login_voice(text)
        st.rerun()

    S.nickname = st.text_input("이름", S.nickname, placeholder="이름을 말하거나 입력해 주세요").strip()

    S.who = picker("교통약자 인증", WHO, "who_pick", S.who)
    if S.verified:
        st.markdown(f'<div class="card green" style="padding:12px 16px"><b>✓ 교통약자 인증 완료</b>'
                    f'<div class="sub">{html.escape(S.who)}</div></div>', unsafe_allow_html=True)
    elif button(f"인증하기 · {WHO_DOC[S.who]}"):
        with st.spinner("인증하는 중…"):
            time.sleep(1.0)
        verify()
        say(login_next())
        st.rerun()
    st.caption("시연용 화면이에요. 실제 인증 없이 버튼만 누르면 통과돼요.")

    S.wheelchair = st.toggle("♿ 휠체어를 사용해요", S.wheelchair)
    S.stroller = st.toggle("👶 유모차를 사용해요", S.stroller)
    S.voice = st.toggle(f"🔊 {AI} 목소리로 안내 받기", S.voice)

    ready = S.verified and S.nickname
    if button("시작하기", type="primary", disabled=not ready):
        go_home()
    if not ready:
        st.caption("이름을 적고 인증하면 시작할 수 있어요.")


def go_home(first=""):
    """첫 화면으로. first: 인사 앞에 붙일 말 (예: '이용해주셔서 감사합니다.')"""
    say(f"{first} 안녕하세요? {S.nickname}님, 무엇을 도와드릴까요? 버튼을 누르거나 말로 골라 주세요.")
    S.bus_booking, S.bus_lit, S.dest, S.start, S.edit = None, False, None, None, None
    S.results, S.query, S.cmd, S.trip_phase = [], "", None, "setup"
    go("home")


# ------------------------------------------------------------------ 2. 첫 화면 (버튼 3개)
MENU_WORDS = {"bus": ["저상버스", "저상", "버스", "버스예약", "저상버스예약", "정류장"],
              "robot": ["로봇", "로보트", "휠체어로봇", "휠체어운반로봇", "운반로봇", "휠체어전용로봇", "운반"],
              "chair": ["전동휠체어", "자율주행", "자율주행휠체어", "전동", "휠체어불러"],
              "settings": ["설정", "이름바꿔", "인증바꿔"]}


def best_service():
    if S.wheelchair:
        return "robot"
    if S.stroller:
        return "bus"
    return "chair"


def open_menu(kind):
    if kind == "bus":
        say("저상버스 예약이에요. 버스정류장 10미터 안으로 가면 예약 버튼에 불이 들어와요. '예약'이라고 말해도 돼요.")
        go("bus")
    if kind in SERVICES:
        S.service = kind
        S.trip_phase = "setup"
        name = SERVICES[kind]["name"]
        say(f"{name}{josa(name, '을/를')} 부를게요. 어디로 갈까요? 도착지를 말하거나 지도에서 눌러 주세요. "
            f"출발지는 지금 위치예요. 바꾸려면 '출발지 수정'이라고 말씀해 주세요.")
        go("call")
    if kind == "settings":
        say(login_next())
        go("login")


def page_home():
    topbar()
    smart_panel()
    text = voice_box()
    if text:
        kind = best_match(text, MENU_WORDS)
        if kind:
            open_menu(kind)
        say("저상버스 예약, 휠체어 운반 로봇, 자율주행 전동휠체어 중에서 골라 주세요.")
        st.rerun()

    best = best_service()
    tag = lambda k: "  :red[추천]" if k == best else ""  # noqa: E731
    if button(f"🚌   저상버스 예약{tag('bus')}", key="menu_best" if best == "bus" else "menu_bus"):
        open_menu("bus")
    st.markdown('<div class="menu-desc">정류장 10m 앞에서 예약하면 안전요원님께 바로 알려요</div>',
                unsafe_allow_html=True)
    for kind in ("robot", "chair"):
        sv = SERVICES[kind]
        if button(f"{sv['icon']}   {sv['name']}{tag(kind)}", key="menu_best" if kind == best else f"menu_{kind}"):
            open_menu(kind)
        st.markdown(f'<div class="menu-desc">{sv["desc"]}</div>', unsafe_allow_html=True)
    if button("설정 · 이름과 인증 바꾸기", key="settings"):
        open_menu("settings")


# ------------------------------------------------------------------ 3-1. 저상버스 예약
def arrivals_html(arr):
    """곧 오는 버스 목록 (저상버스는 초록 표시)."""
    if arr is None:
        return '<div class="sub" style="margin-top:8px">실시간 도착 정보가 없는 정류장이에요.</div>'
    if not arr:
        return '<div class="sub" style="margin-top:8px">지금 곧 도착하는 버스가 없어요.</div>'
    rows = []
    for a in arr[:5]:
        low = '<span class="tag low">♿ 저상</span>' if a["low"] else ""
        when = "곧 도착" if a["min"] <= 1 else f'{a["min"]}분'
        soon = " soon" if a["min"] <= 3 else ""
        rows.append(f'<div class="arr"><b>{html.escape(a["route"])}</b>{low}'
                    f'<span class="sub">{a["left"]}정거장 전</span><span class="when{soon}">{when}</span></div>')
    return f'<div style="margin-top:12px">{"".join(rows)}</div>'


def reserve_bus():
    """지금 정류장에서 저상버스 예약 (정류장 정보는 bus_panel이 S.bus_now 에 넣어 둔다)."""
    now = S.bus_now
    low = now["low"]
    S.bus_booking = {"stop": now["name"], "at": dt.datetime.now(KST).strftime("%H:%M"),
                     "route": low["route"] if low else None, "min": low["min"] if low else None}
    bus = f"{low['route']}번 저상버스를" if low else "다음 저상버스를"
    say(f"{now['name']}에서 {bus} 예약했어요. 자율주행버스 안전요원님께 단말기로 전달했어요. 버스가 오면 안전요원님이 탑승을 도와드릴 거예요.")


@st.fragment(run_every=GPS_EVERY)
def bus_panel():
    """몇 초마다 위치를 확인해서, 가장 가까운 정류장 10m 안이면 예약 버튼에 불을 켠다."""
    if S.where == WHERE_GPS:
        read_gps()
    pos = here()
    if not pos:
        st.info("📍 내 위치를 찾는 중이에요… (브라우저 위치 권한을 허용해 주세요)")
        return
    near = stops.nearby(pos["lat"], pos["lon"])
    if not near:
        st.warning("주변 정류장 정보를 찾지 못했어요.")
        return
    stop = near[0]
    dist = 0.0 if S.bus_demo else stop["dist"]
    lit = dist <= BUS_NEAR_M
    name = "가까운 정류장" if stop["name"] == "이름 없는 정류장" else stop["name"]
    arr = stops.arrivals(stop)
    S.bus_now = {"name": name, "lit": lit, "low": next((a for a in arr or [] if a["low"]), None)}
    status = "예약할 수 있어요" if lit else f"{BUS_NEAR_M}m 안으로 가면 버튼에 불이 들어와요"
    st.markdown(f'<div class="card{" green" if lit else ""}"><div class="label">가장 가까운 정류장</div>'
                f'<h3>🚏 {html.escape(name)}</h3><div class="big">{round(dist)}<small>m</small></div>'
                f'<div class="sub">{status} · 정확도 ±{round(pos["acc"])}m</div></div>', unsafe_allow_html=True)
    if lit and not S.bus_lit:  # 막 들어왔으면 스마트가 알려 준다
        S.bus_lit = True
        say("정류장에 도착했어요. 저상버스 예약 버튼을 누르거나 '예약'이라고 말씀해 주세요.")
        st.rerun(scope="app")
    S.bus_lit = lit
    with st.container(key="bus_lit" if lit else "bus_dark"):
        if button("🚌  저상버스 예약", key="bus_reserve", disabled=not lit):
            reserve_bus()
            st.rerun(scope="app")
    st.markdown(f'<div class="card"><div class="label">곧 도착하는 버스 · 실시간</div>{arrivals_html(arr)}</div>',
                unsafe_allow_html=True)


def bus_voice(text):
    t = norm(text)
    if re.search(r"처음|홈|메인|첫화면|돌아가", t):
        go_home()
    if S.bus_booking:
        if "취소" in t:
            S.bus_booking, S.bus_lit = None, False
            say("예약을 취소했어요.")
        else:
            say("예약이 끝났어요. '처음으로' 또는 '예약 취소'라고 말씀해 주세요.")
        return
    if "시연" in t:
        S.bus_demo = not NO_RE.search(text) and "끄" not in t
        say("시연 모드를 켰어요. 정류장 바로 앞에 있다고 가정할게요." if S.bus_demo else "시연 모드를 껐어요.")
    elif "예약" in t:
        if S.bus_now and S.bus_now["lit"]:
            reserve_bus()
        else:
            say(f"정류장 {BUS_NEAR_M}미터 안에서만 예약할 수 있어요. 정류장 가까이 가 주세요.")
    elif re.search(r"내위치|GPS|지피에스", t, re.I):
        S.where = WHERE_GPS
        say("내 실제 위치로 정류장을 찾을게요.")
    elif "세종" in t:
        S.where = WHERE_SEJONG
        say("세종 5-1생활권 시연 위치로 바꿨어요.")
    else:
        say("'예약', '시연', '처음으로' 중에서 말씀해 주세요.")


def page_bus():
    topbar()
    smart_panel()
    text = voice_box()
    if text:
        bus_voice(text)
        st.rerun()
    b = S.bus_booking
    if b:
        stop = html.escape(b["stop"])
        bus = f"{html.escape(b['route'])}번 저상버스" if b["route"] else "다음 저상버스"
        when = f" · 약 {b['min']}분 후 도착" if b["min"] is not None else ""
        st.markdown(f'<div class="card green"><div class="label">예약 완료 · {b["at"]}</div>'
                    f'<h3>✓ {bus}</h3><div class="sub">{stop}{when}</div></div>'
                    f'<div class="card"><div class="label">이렇게 진행돼요</div><ul class="steps">'
                    f'<li>{bus}에 예약됐어요</li><li>자율주행버스 안전요원님 단말기로 전달됐어요</li>'
                    f'<li>버스가 서면 안전요원님이 경사판을 내려 탑승을 도와드려요</li></ul>'
                    f'<div class="notify"><small>🚌 자율주행버스 안전요원 단말기 (예시)</small>'
                    f'🔔 "{stop}, 예약자가 있습니다. 탑승을 도와주세요."</div>'
                    f'<div class="demo">시연용 화면이에요. 실제로 예약되지는 않아요.</div></div>',
                    unsafe_allow_html=True)
        if button("처음으로", type="primary"):
            go_home()
        if button("예약 취소"):
            S.bus_booking, S.bus_lit = None, False
            say("예약을 취소했어요.")
            st.rerun()
        return
    where_box()
    S.bus_demo = st.toggle("🧪 시연: 정류장 바로 앞에 서 있다고 가정", S.bus_demo)
    bus_panel()
    if button("처음으로"):
        go_home()


# ------------------------------------------------------------------ 3-2. 로봇 · 전동휠체어 부르기 (택시처럼)
PLACE_TAIL = re.compile(r"\s*(으로|로|까지|에|에서)?\s*(가\s*줘|가\s*주세요|가고\s*싶어(요)?|갈래(요)?|가자|해\s*줘|해\s*주세요|"
                        r"바꿔\s*줘|정해\s*줘|이야|야|요|입니다|이에요|예요)?\s*$")
PLACE_HEAD = re.compile(r"^\s*(도착지|목적지|출발지|출발|도착)\s*(는|은|를|을|가|이)?\s*")


def place_words(text):
    """'도착지는 세종충남대병원으로 가 줘' → '세종충남대병원'"""
    t = PLACE_HEAD.sub("", text.strip())
    t = PLACE_TAIL.sub("", t).strip()
    return t


def start_point():
    """출발지: '출발지 수정'으로 정한 곳이 없으면 지금 위치 (기본)."""
    if S.start:
        return S.start
    pos = here()
    if pos:
        name = "현위치" if S.where == WHERE_GPS else "세종 5-1생활권 (시연 위치)"
        return {"lat": pos["lat"], "lon": pos["lon"], "name": name}
    return {"lat": SEJONG["lat"], "lon": SEJONG["lon"], "name": "현위치를 찾는 중…"}


def set_place(which, place):
    """도착지(dest) 또는 출발지(start)를 정하고 스마트가 알려 준다."""
    p = {"lat": place["lat"], "lon": place["lon"], "name": place["name"]}
    sv = SERVICES[S.service]
    if which == "start":
        S.start, S.edit = p, None
        nxt = "이제 도착지를 말씀해 주세요." if not S.dest else f"'{sv['vehicle']} 불러줘'라고 말씀해 주세요."
        say(f"출발지를 {p['name']}{josa(p['name'], '으로/로')} 정했어요. {nxt}")
    else:
        S.dest = p
        say(f"도착지를 {p['name']}{josa(p['name'], '으로/로')} 정했어요. '{sv['vehicle']} 불러줘'라고 말하거나 아래 버튼을 눌러 주세요.")
    S.results = []


def send_map(action):
    S.cmd = {"n": (S.cmd or {"n": 0})["n"] + 1, "action": action}


def call_voice(text):
    t = norm(text)
    sv = SERVICES[S.service]
    phase = S.trip_phase
    if re.search(r"처음|홈|메인|첫화면", t):
        go_home()
    if phase == "setup":
        if re.search(r"출발지?(를|을)?(수정|변경|바꾸|바꿔|다시)", t):
            S.edit = "start"
            say("출발지를 말씀하시거나 지도에서 눌러 주세요.")
            return
        if S.edit == "start" and re.search(r"현위치|지금위치|내위치|여기", t):
            S.start, S.edit = None, None
            say("출발지를 지금 위치로 했어요.")
            return
        if re.search(r"부르|불러|호출|와줘|오라", t):
            if S.dest and not S.edit:
                send_map("call")
                say(f"{sv['vehicle']}{josa(sv['vehicle'], '을/를')} 부를게요.")
            else:
                say("먼저 도착지를 말씀해 주세요.")
            return
        if re.search(r"내위치|GPS|지피에스", t, re.I) and not place_words(text).replace("내위치", ""):
            S.where = WHERE_GPS
            say("내 실제 위치를 출발지로 할게요.")
            return
        words = place_words(text)
        start = start_point()
        found = places.find_place(words, start["lat"], start["lon"]) if words else None
        if found:
            set_place("start" if S.edit == "start" else "dest", found)
        else:
            say(f"'{words or text}'(이)라는 곳을 찾지 못했어요. 건물 이름이나 주소로 다시 말씀해 주세요.")
    elif phase == "coming" and "취소" in t:
        send_map("cancel")
    elif phase == "board" and re.search(r"출발|가자|가줘|타", t):
        send_map("ride")
    elif phase == "ride" and "도착" in t:
        send_map("arrive")
    else:
        say({"coming": f"{sv['vehicle']}{josa(sv['vehicle'], '이/가')} 오고 있어요. 취소하려면 '취소'라고 말씀해 주세요.",
             "board": "준비되면 '출발'이라고 말씀해 주세요.",
             "ride": "가는 중이에요. 시연할 때는 '도착'이라고 말해도 돼요."}.get(phase, "잠시만 기다려 주세요."))


def page_call():
    sv = SERVICES[S.service]
    topbar()
    smart_panel()
    text = voice_box()
    if text:
        call_voice(text)
        st.rerun()
    with st.container(key="setup"):
        if S.trip_phase == "setup":
            setup_controls()

    cfg = {"start": start_point(), "dest": S.dest, "edit": S.edit, "cmd": S.cmd, "gps": S.where == WHERE_GPS,
           "icon": sv["icon"], "vehicle": sv["vehicle"], "name": sv["name"], "board": sv["board"], "voice": S.voice,
           "vi": sv["vehicle"] + josa(sv["vehicle"], "이/가"), "vn": sv["vehicle"] + josa(sv["vehicle"], "은/는")}
    ev = callmap(cfg=cfg, key="callmap", default=None)
    handle_map_event(ev)
    if S.trip_phase == "setup" and button("처음으로"):
        go_home()


def setup_controls():
    """위치 고르기 · 장소 검색 · 출발지 수정 (부르기 전에만 보인다)."""
    if True:
        where_box()
        if S.where == WHERE_GPS:
            read_gps()
        editing = S.edit == "start"
        c1, c2 = st.columns([3, 2])
        with c1:   # 도착지(출발지 수정 중이면 출발지) 검색
            q = st.text_input("장소 검색", S.query, label_visibility="collapsed",
                              placeholder="🔍  출발지 검색" if editing else "🔍  도착지 검색 (예: 세종충남대병원)").strip()
        with c2:
            if editing:
                if button("현위치로", key="start_here"):
                    S.start, S.edit = None, None
                    say("출발지를 지금 위치로 했어요.")
                    st.rerun()
            elif button("출발지 수정", key="edit_start"):
                S.edit = "start"
                say("출발지를 말씀하시거나 지도에서 눌러 주세요.")
                st.rerun()
        if q != S.query:
            S.query = q
            start = start_point()
            S.results = places.kakao_near(q, start["lat"], start["lon"]) if q else []
        if S.query and not S.results and not S.dest:
            st.info("검색 결과가 없어요. 지도를 눌러 정해도 돼요.")
        for i, r in enumerate(S.results):
            km = f"{r['dist'] / 1000:.1f}km · " if r.get("dist") else ""
            if button(f"📍 {r['name']}  ·  {km}{r['address']}", key=f"res{i}"):
                set_place("start" if editing else "dest", r)
                S.query = ""
                st.rerun()


def handle_map_event(ev):
    """지도에서 일어난 일 (누른 곳, 진행 단계, 도착·취소)을 한 번만 처리한다."""
    if ev and ev.get("n") != S.map_ev:
        S.map_ev = ev["n"]
        if ev["kind"] == "pick":
            name = places.address_of(round(ev["lat"], 5), round(ev["lon"], 5)) or "지도에서 고른 곳"
            set_place(ev["which"], {"lat": ev["lat"], "lon": ev["lon"], "name": name})
            st.rerun()
        elif ev["kind"] == "phase":
            S.trip_phase = ev["phase"]
            if ev["phase"] in ("coming", "board"):
                st.rerun()   # 검색창 등을 숨긴다
        elif ev["kind"] == "done":
            go_home("이용해주셔서 감사합니다.")
        elif ev["kind"] == "cancel":
            go_home("호출을 취소했어요.")


# ------------------------------------------------------------------ 시작
if S.page != "login" and not S.verified:
    S.page = "login"
{"login": page_login, "home": page_home, "bus": page_bus, "call": page_call}[S.page]()
if S.kick:   # 계속 듣기: 들은 말을 처리했으면 바로 다음 듣기를 시작
    S.kick = False
    st.rerun()
