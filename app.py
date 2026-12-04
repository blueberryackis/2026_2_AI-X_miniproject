"""스마트로드 - 국가시범도시(세종 5-1생활권) 교통약자 이동 지원 서비스 (Streamlit)

기획서 흐름
1. 이름 + 교통약자 인증 (시연용 가버튼)
2. AI '스마트'가 "안녕하세요? OO님, 무엇을 도와드릴까요?" 하고 버튼 3개를 보여 준다
   - 저상버스 예약: GPS로 정류장 10m 안에 들어오면 예약 버튼에 불이 들어온다 → 버스 기사님께 알림
   - 휠체어 전용 로봇: 주차로봇처럼 휠체어 밑으로 들어가 목적지까지 자율주행 (택시처럼 호출)
   - 자율주행 전동휠체어: 휠체어가 없는 교통약자를 태우고 목적지까지 자율주행 (택시처럼 호출)
3. 도착하면 "이용해주셔서 감사합니다" → 로봇은 자리로 돌아가고, 앱은 첫 화면으로
로봇·전동휠체어·예약 알림은 아직 없는 서비스라 화면에서 가상으로 보여 준다.

디자인: 흰 바탕 + 초록 포인트 + 검정 버튼, 지도 중심 (유니버설 디자인 길찾기 앱 느낌)
"""
import base64
import datetime as dt
import html
import json
import re
import secrets
import time
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import places
import stops

try:  # 브라우저 GPS 위치 읽기 (pip install streamlit-js-eval)
    from streamlit_js_eval import get_geolocation
except ImportError:
    get_geolocation = None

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
    "robot": {"icon": "🤖", "name": "휠체어 전용 로봇", "vehicle": "로봇",
              "desc": "휠체어 밑으로 들어가 휠체어째 목적지까지 자율주행해요",
              "board": "로봇이 도착했어요. 휠체어를 로봇 위로 올려 주세요. 로봇이 휠체어를 고정해요."},
    "chair": {"icon": "🦽", "name": "자율주행 전동휠체어", "vehicle": "전동휠체어",
              "desc": "휠체어가 없어도 괜찮아요. 태우고 목적지까지 자율주행해요",
              "board": "전동휠체어가 도착했어요. 앉으신 뒤 안전벨트를 매 주세요."},
}

# 디자인 색 (흰 바탕 + 초록 포인트 + 검정 버튼)
P = {"primary": "#1FB35A", "deep": "#148A43", "soft": "#E6F7EC", "ink": "#14171C",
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
.block-container { max-width: 460px; padding: 1rem 1rem 5rem; }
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
.menu-desc { color: %MUTED%; font-size: .85rem; margin: -6px 6px 12px; }

/* 저상버스 예약 버튼: 정류장 10m 안이면 초록 불이 들어온다 */
.st-key-bus_lit button { background: %PRIMARY% !important; border: 0 !important; color: #fff !important;
    min-height: 4.6rem; animation: glow 1s ease-in-out infinite alternate; }
.st-key-bus_lit button p, .st-key-bus_dark button p { font-size: 1.3rem; font-weight: 800; }
.st-key-bus_dark button { min-height: 4.6rem; }
@keyframes glow { from { box-shadow: 0 0 4px 2px rgba(31,179,90,.35) } to { box-shadow: 0 0 22px 8px rgba(31,179,90,.75) } }

/* 로봇 지도 화면이 대신 눌러 주는 숨은 버튼 */
.st-key-trip_done, .st-key-trip_cancel { display: none; }
[data-testid="stToggle"] p { font-weight: 600 !important; }
</style>
"""), unsafe_allow_html=True)

# ------------------------------------------------------------------ 상태
DEFAULTS = {"page": "login", "nickname": "", "verified": False, "who": "장애인", "wheelchair": True,
            "voice": True, "say": None, "say_id": 0, "sid": secrets.token_hex(4),
            "where": WHERE_SEJONG, "gps": None, "bus_demo": False, "bus_lit": False, "bus_booking": None,
            "service": "robot", "dest": None, "results": [], "query": ""}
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
    chip = (f"{S.nickname}님 · " if S.nickname else "") + ("♿ 휠체어" if S.wheelchair else S.who)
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
  #text { color: %INK%; font-size: 17px; line-height: 1.4; font-weight: 800; letter-spacing: -0.3px; word-break: keep-all; }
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
  const u = new Utter(text);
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
    embed(page, height=125)


# ------------------------------------------------------------------ 위치
def where_box():
    """시연 위치(세종 5-1생활권) 또는 내 실제 GPS 위치를 고른다."""
    picked = st.segmented_control("위치", [WHERE_SEJONG, WHERE_GPS], default=S.where,
                                  label_visibility="collapsed", key=f"where_{S.page}")
    S.where = picked or S.where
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


# ------------------------------------------------------------------ 1. 로그인 화면
WHO = ["장애인", "고령자", "임산부", "기타 교통약자"]


def page_login():
    st.markdown(f'<div class="hero">{logo_img(60)}<div class="kicker">국가시범도시 · 세종 5-1생활권</div>'
                f'<h1>{APP}</h1><p>교통약자의 이동권 보장을 위한<br>AI 이동 지원 서비스</p>'
                f'<div class="en">Smart Mobility for Everyone</div></div>', unsafe_allow_html=True)
    S.nickname = st.text_input("이름", S.nickname, placeholder="이름을 입력해 주세요").strip()

    who = st.segmented_control("교통약자 인증", WHO, default=S.who, key="who_pick")
    S.who = who or S.who
    if S.verified:
        st.markdown(f'<div class="card green" style="padding:12px 16px"><b>✓ 교통약자 인증 완료</b>'
                    f'<div class="sub">{html.escape(S.who)}</div></div>', unsafe_allow_html=True)
    elif button("인증하기 · 장애인등록증 / 신분증 확인"):
        with st.spinner("인증하는 중…"):
            time.sleep(1.0)
        S.verified = True
        st.rerun()
    st.caption("시연용 화면이에요. 실제 인증 없이 버튼만 누르면 통과돼요.")

    S.wheelchair = st.toggle("휠체어를 사용해요", S.wheelchair)
    S.voice = st.toggle(f"{AI} 목소리로 안내 받기", S.voice)

    ready = S.verified and S.nickname
    if button("시작하기", type="primary", disabled=not ready):
        go_home()
    if not ready:
        st.caption("이름을 적고 인증하면 시작할 수 있어요.")


def go_home(first=""):
    """첫 화면으로. first: 인사 앞에 붙일 말 (예: '이용해주셔서 감사합니다.')"""
    say(f"{first} 안녕하세요? {S.nickname}님, 무엇을 도와드릴까요?")
    S.bus_booking, S.bus_lit, S.dest, S.results, S.query = None, False, None, [], ""
    go("home")


# ------------------------------------------------------------------ 2. 첫 화면 (버튼 3개)
def page_home():
    topbar()
    smart_panel()
    best = "robot" if S.wheelchair else "chair"
    if button("🚌   저상버스 예약", key="menu_bus"):
        say("저상버스 예약이에요. 버스정류장 10미터 안으로 가면 예약 버튼에 불이 들어와요.")
        go("bus")
    st.markdown('<div class="menu-desc">정류장 10m 앞에서 예약하면 기사님께 바로 알려요</div>',
                unsafe_allow_html=True)
    for kind in ("robot", "chair"):
        sv = SERVICES[kind]
        tag = "   ·  추천" if kind == best else ""
        if button(f"{sv['icon']}   {sv['name']}{tag}", key="menu_best" if kind == best else f"menu_{kind}"):
            S.service = kind
            say(f"{sv['name']}를 부를게요. 어디로 갈까요? 도착지를 검색하거나 지도에서 눌러 주세요.")
            go("call")
        st.markdown(f'<div class="menu-desc">{sv["desc"]}</div>', unsafe_allow_html=True)
    if button("설정 · 이름과 인증 바꾸기", key="settings"):
        go("login")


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
    low = next((a for a in arr or [] if a["low"]), None)
    status = "예약할 수 있어요" if lit else f"{BUS_NEAR_M}m 안으로 가면 버튼에 불이 들어와요"
    st.markdown(f'<div class="card{" green" if lit else ""}"><div class="label">가장 가까운 정류장</div>'
                f'<h3>🚏 {html.escape(name)}</h3><div class="big">{round(dist)}<small>m</small></div>'
                f'<div class="sub">{status} · 정확도 ±{round(pos["acc"])}m</div></div>', unsafe_allow_html=True)
    if lit and not S.bus_lit:  # 막 들어왔으면 스마트가 알려 준다
        S.bus_lit = True
        say("정류장에 도착했어요. 저상버스 예약 버튼을 눌러 주세요.")
        st.rerun(scope="app")
    S.bus_lit = lit
    with st.container(key="bus_lit" if lit else "bus_dark"):
        if button("🚌  저상버스 예약", key="bus_reserve", disabled=not lit):
            S.bus_booking = {"stop": name, "at": dt.datetime.now(KST).strftime("%H:%M"),
                             "route": low["route"] if low else None, "min": low["min"] if low else None}
            bus = f"{low['route']}번 저상버스를" if low else "다음 저상버스를"
            say(f"{name}에서 {bus} 예약했어요. 버스 기사님께 알렸어요. 버스가 오면 탑승을 도와드릴 거예요.")
            st.rerun(scope="app")
    st.markdown(f'<div class="card"><div class="label">곧 도착하는 버스 · 실시간</div>{arrivals_html(arr)}</div>',
                unsafe_allow_html=True)


def page_bus():
    topbar()
    smart_panel()
    b = S.bus_booking
    if b:
        stop = html.escape(b["stop"])
        bus = f"{html.escape(b['route'])}번 저상버스" if b["route"] else "다음 저상버스"
        when = f" · 약 {b['min']}분 후 도착" if b["min"] is not None else ""
        st.markdown(f'<div class="card green"><div class="label">예약 완료 · {b["at"]}</div>'
                    f'<h3>✓ {bus}</h3><div class="sub">{stop}{when}</div></div>'
                    f'<div class="card"><div class="label">이렇게 진행돼요</div><ul class="steps">'
                    f'<li>{bus}에 예약됐어요</li><li>버스 기사님께 알림이 갔어요</li>'
                    f'<li>버스가 서면 기사님이 경사판을 내려 탑승을 도와드려요</li></ul>'
                    f'<div class="notify"><small>🚌 버스 기사님 단말기 (예시)</small>'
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
CALL_HTML = """
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  body { margin: 0; font-family: 'Pretendard', -apple-system, sans-serif; color: %INK%; }
  .phone { position: relative; border-radius: 22px; overflow: hidden; background: #fff; box-shadow: 0 4px 18px rgba(20,23,28,.08); }
  #map { height: 420px; }
  .leaflet-tile-pane { filter: grayscale(.85) brightness(1.04); }   /* 회색 지도 위에 초록 경로가 잘 보이게 */
  .top { position: absolute; z-index: 1000; left: 12px; right: 12px; top: 12px; background: #fff; border-radius: 16px;
         box-shadow: 0 4px 16px rgba(0,0,0,.12); padding: 6px 12px; }
  .row { display: flex; align-items: center; gap: 10px; padding: 8px 0; font-size: 15px; }
  .row + .row { border-top: 1px solid %LINE%; }
  .dot { width: 9px; height: 9px; border-radius: 50%; flex: none; }
  .row b { flex: 1; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row b.empty { color: #aab; font-weight: 500; }
  .row button { border: 0; background: %BG%; border-radius: 8px; padding: 4px 9px; font-size: 12px; font-weight: 600;
                color: %INK%; font-family: inherit; }
  .sheet { padding: 16px 16px 0; }
  .grab { width: 40px; height: 4px; border-radius: 4px; background: #dfe2e6; margin: -6px auto 12px; }
  #title { font-size: 19px; font-weight: 800; letter-spacing: -0.4px; line-height: 1.35; word-break: keep-all; }
  #sub { font-size: 14px; color: %MUTED%; margin-top: 4px; min-height: 18px; }
  .stats { display: flex; gap: 8px; margin-top: 12px; }
  .stat { flex: 1; background: %BG%; border-radius: 14px; padding: 10px 12px; }
  .stat.on { background: %PRIMARY%; color: #fff; }
  .stat small { display: block; font-size: 12px; opacity: .8; font-weight: 600; }
  .stat b { font-size: 24px; font-weight: 800; } .stat span { font-size: 13px; font-weight: 700; }
  .bar { height: 6px; background: %BG%; border-radius: 9px; margin: 14px 0 0; overflow: hidden; }
  .bar i { display: block; height: 100%; width: 0; background: %PRIMARY%; border-radius: 9px; transition: width .3s; }
  .hint { font-size: 12px; color: %MUTED%; margin: 10px 0 0; min-height: 15px; }
  .cta { display: block; width: 100%; border: 0; margin-top: 14px; padding: 18px; font-size: 17px; font-weight: 800;
         font-family: inherit; background: %INK%; color: #fff; cursor: pointer; }
  .cta:disabled { background: #d5d8dd; color: #fff; cursor: default; }
  .cta.green { background: %PRIMARY%; }
  .cta.light { background: %BG%; color: %INK%; }
  .veh { font-size: 22px; line-height: 38px; width: 38px; height: 38px; text-align: center; background: %INK%;
         border-radius: 50%; border: 3px solid %PRIMARY%; box-shadow: 0 3px 10px rgba(0,0,0,.3); }
  .lbl { font-size: 11px; font-weight: 800; color: #fff; padding: 3px 7px; border-radius: 7px; white-space: nowrap;
         background: %INK%; box-shadow: 0 1px 4px rgba(0,0,0,.25); position: absolute; transform: translate(-50%, -46px); }
</style>
<div class="phone">
  <div id="map"></div>
  <div class="top" id="top">
    <div class="row"><span class="dot" style="background:%INK%"></span><b id="from"></b><button id="editFrom">변경</button></div>
    <div class="row"><span class="dot" style="background:%PRIMARY%"></span><b id="to"></b></div>
  </div>
  <div class="sheet">
    <div class="grab"></div>
    <div id="title"></div><div id="sub"></div>
    <div class="stats" id="stats"></div>
    <div class="bar" id="barWrap" style="display:none"><i id="prog"></i></div>
    <div class="hint" id="hint"></div>
  </div>
  <button class="cta" id="cta"></button>
</div>
<script>
const CFG = __CFG__;
const $ = id => document.getElementById(id);
const map = L.map("map", {zoomControl: false, attributionControl: true}).setView([CFG.start.lat, CFG.start.lon], 16);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: "© OpenStreetMap"}).addTo(map);
// 검정 핀 (+ 글씨 꼬리표)
const pinSvg = c => `<svg width="30" height="40" viewBox="0 0 30 40"><path d="M15 39C15 39 2 23 2 14a13 13 0 0 1 26 0c0 9-13 25-13 25z" fill="${c}"/><circle cx="15" cy="14" r="5" fill="#fff"/></svg>`;
const pin = (text, color) => L.divIcon({className: "", iconSize: [30, 40], iconAnchor: [15, 39],
  html: `<div style="position:relative">${pinSvg(color)}${text ? `<span class="lbl" style="left:15px;top:0">${text}</span>` : ""}</div>`});
const vehIcon = L.divIcon({className: "", html: `<div class="veh">${CFG.icon}</div>`, iconSize: [38, 38], iconAnchor: [19, 19]});

function meters(a, b) {
  const r = 6371000, p = Math.PI / 180, dp = (b[0] - a[0]) * p, dl = (b[1] - a[1]) * p;
  const h = Math.sin(dp / 2) ** 2 + Math.cos(a[0] * p) * Math.cos(b[0] * p) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(h));
}
function speak(text) {
  if (!CFG.voice) return;
  let synth = window.speechSynthesis, Utter = window.SpeechSynthesisUtterance;
  try { if (window.parent.speechSynthesis) { synth = window.parent.speechSynthesis; Utter = window.parent.SpeechSynthesisUtterance; } } catch (e) {}
  const u = new Utter(text); u.lang = "ko-KR"; u.rate = 0.95; u.pitch = 1.1;
  synth.cancel(); synth.speak(u);
}
function cta(text, cls, onclick, disabled) {
  const b = $("cta"); b.textContent = text; b.className = "cta " + (cls || ""); b.disabled = !!disabled; b.onclick = onclick;
}
function stats(items) {   // [[이름, 숫자, 단위, 강조]]
  $("stats").innerHTML = items.map(([n, v, u, on]) => `<div class="stat${on ? " on" : ""}"><small>${n}</small><b>${v}</b><span>${u}</span></div>`).join("");
}

// ---- 실제 이동 속도 (시연에서는 빠르게 보여 준다)
const SPEED = 1.1;        // m/초 (약 4km/h)
const DEMO_FAST = 12;
const mins = m => Math.max(1, Math.round(m / SPEED / 60));

// ---- 출발지 · 도착지 정하기
let start = [CFG.start.lat, CFG.start.lon], startName = CFG.start.name;
let dest = CFG.dest ? [CFG.dest.lat, CFG.dest.lon] : null, destName = CFG.dest ? CFG.dest.name : "";
let picking = null, phase = "setup";
const startMk = L.marker(start, {icon: pin("", "%INK%")}).addTo(map);
let destMk = null, preview = null;
function paintSetup() {
  $("from").textContent = startName;
  $("to").textContent = dest ? destName : "어디로 갈까요?";
  $("to").className = dest ? "" : "empty";
  startMk.setLatLng(start);
  if (preview) { map.removeLayer(preview); preview = null; }
  if (dest) {
    if (!destMk) destMk = L.marker(dest, {icon: pin("도착", "%PRIMARY%")}).addTo(map); else destMk.setLatLng(dest);
    preview = L.polyline([start, dest], {color: "%PRIMARY%", weight: 7, opacity: .9, lineCap: "round"}).addTo(map);
    map.fitBounds([start, dest], {paddingTopLeft: [40, 140], paddingBottomRight: [40, 30], maxZoom: 17});
    const d = meters(start, dest);
    $("title").textContent = `${CFG.vehicle} 타고 이동`;
    $("sub").textContent = `${CFG.name} · 계단·턱 없는 길로 자율주행`;
    stats([["예상 시간", mins(d), "분", true], ["거리", d >= 1000 ? (d / 1000).toFixed(1) : Math.round(d), d >= 1000 ? "km" : "m"]]);
  } else {
    $("title").textContent = picking === "from" ? "출발할 곳을 지도에서 눌러 주세요" : "도착지를 정해 주세요";
    $("sub").textContent = "위 검색창에서 찾거나 지도를 눌러 주세요.";
    stats([]);
  }
  $("hint").textContent = picking === "from" ? "지도에서 출발할 곳을 눌러 주세요." : dest ? "지도를 누르면 도착지를 바꿀 수 있어요." : "";
  cta(`${CFG.icon}  ${CFG.vehicle} 부르기`, "", callVehicle, !dest);
}
$("editFrom").onclick = () => { if (phase === "setup") { picking = "from"; paintSetup(); } };
map.on("click", e => {
  if (phase !== "setup") return;
  const p = [e.latlng.lat, e.latlng.lng];
  if (picking === "from") { start = p; startName = "지도에서 고른 곳"; picking = null; }
  else { dest = p; destName = "지도에서 고른 곳"; }
  paintSetup();
});
// 실제 GPS 모드면 출발지를 내 위치로 맞춘다 (출발지를 직접 고르지 않았을 때만)
if (CFG.gps && navigator.geolocation) {
  navigator.geolocation.getCurrentPosition(p => {
    if (phase === "setup" && startName === CFG.start.name) {
      start = [p.coords.latitude, p.coords.longitude]; startName = "현위치"; paintSetup();
      if (!dest) map.setView(start, 16);
    }
  }, () => {}, {enableHighAccuracy: true, timeout: 15000});
}
paintSetup();

// ---- 호출 → 로봇이 오고 → 태우고 → 도착 (가상으로 움직인다)
let veh = null, line = null, timer = null, home = null;
function moveAlong(from, to, onTick, onDone) {
  const total = meters(from, to), dur = Math.max(4000, Math.min(25000, total / SPEED / DEMO_FAST * 1000));
  const t0 = Date.now();
  clearInterval(timer);
  timer = setInterval(() => {
    const k = Math.min(1, (Date.now() - t0) / dur);
    const p = [from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k];
    veh.setLatLng(p); onTick && onTick(p, k, total * (1 - k));
    if (k >= 1) { clearInterval(timer); onDone && onDone(); }
  }, 200);
}
function callVehicle() {
  phase = "coming";
  $("editFrom").style.display = "none";
  // 가장 가까운 로봇 대기소 (가상): 출발지에서 300~500m 떨어진 곳
  const ang = Math.random() * 2 * Math.PI, d = 300 + Math.random() * 200;
  home = [start[0] + d * Math.cos(ang) / 111320, start[1] + d * Math.sin(ang) / (111320 * Math.cos(start[0] * Math.PI / 180))];
  L.marker(home, {icon: pin("대기소", "#8A919B")}).addTo(map);
  veh = L.marker(home, {icon: vehIcon, zIndexOffset: 1000}).addTo(map);
  line = L.polyline([home, start], {color: "%INK%", weight: 4, dashArray: "2 9", lineCap: "round"}).addTo(map);
  map.fitBounds([home, start, dest], {paddingTopLeft: [40, 140], paddingBottomRight: [40, 30]});
  const msg = `지금, ${CFG.vehicle}이 출발했습니다. 잠시 기다려주세요.`;
  speak(msg);
  $("title").textContent = msg; $("sub").textContent = "";
  $("barWrap").style.display = "";
  $("hint").textContent = "시연이라 실제보다 빠르게 움직여요.";
  cta("호출 취소", "light", () => { clearInterval(timer); finish(false); });
  moveAlong(home, start, (p, k, left) => {
    stats([[`${CFG.vehicle} 도착까지`, mins(left), "분", true], ["남은 거리", Math.round(left), "m"]]);
    $("prog").style.width = (k * 100) + "%";
  }, pickedUp);
}
function pickedUp() {
  phase = "board";
  speak(CFG.board);
  $("title").textContent = CFG.board; $("sub").textContent = "준비되면 아래 출발하기를 눌러 주세요.";
  stats([]); $("prog").style.width = "0%"; $("hint").textContent = "";
  cta("출발하기", "green", ride);
}
function ride() {
  phase = "ride";
  map.removeLayer(line); if (preview) map.removeLayer(preview);
  line = L.polyline([start, dest], {color: "%PRIMARY%", weight: 8, opacity: .95, lineCap: "round"}).addTo(map);
  startMk.setOpacity(.4);
  const where = destName === "지도에서 고른 곳" ? "도착지" : destName;
  speak(`${where}까지 출발합니다.`);
  $("title").textContent = `${where}까지 가는 중`; $("sub").textContent = "";
  $("hint").textContent = "도착지에 가까워지면 저절로 끝나요. 시연할 때는 아래 버튼을 눌러도 돼요.";
  cta("도착 (시연)", "", () => { clearInterval(timer); veh.setLatLng(dest); arrived(); });
  moveAlong(start, dest, (p, k, left) => {
    stats([["도착까지", mins(left), "분", true], ["남은 거리", Math.round(left), "m"]]);
    $("prog").style.width = (k * 100) + "%";
    map.panTo(p, {animate: false});
  }, arrived);
}
// 실제 GPS로 도착지 15m 안에 들어와도 도착으로 본다
if (CFG.gps && navigator.geolocation) {
  navigator.geolocation.watchPosition(p => {
    if (phase === "ride" && p.coords.accuracy < 50 && meters([p.coords.latitude, p.coords.longitude], dest) <= 15) {
      clearInterval(timer); veh.setLatLng(dest); arrived();
    }
  }, () => {}, {enableHighAccuracy: true, maximumAge: 3000});
}
function arrived() {
  if (phase === "done") return;
  phase = "done";
  const msg = "도착했습니다. 이용해주셔서 감사합니다.";
  speak(msg);
  $("title").textContent = "🎉 " + msg;
  $("sub").textContent = `${CFG.vehicle}은 대기소로 돌아가요. 잠시 뒤 첫 화면으로 돌아갑니다.`;
  stats([]); $("prog").style.width = "100%"; $("hint").textContent = "";
  cta("첫 화면으로", "green", () => finish(true));
  map.removeLayer(line);
  setTimeout(() => moveAlong(dest, home, null, null), 1500);   // 알아서 자리로 돌아간다
  setTimeout(() => finish(true), 6500);
}
let finished = false;
function finish(done) {
  if (finished) return;
  finished = true;
  // 화면의 숨은 버튼을 눌러 파이썬 쪽을 첫 화면으로 돌린다
  try {
    const label = done ? "이용 완료" : "호출 취소";
    const b = [...window.parent.document.querySelectorAll("button")].find(x => x.innerText.trim() === label);
    if (b) b.click();
  } catch (e) {}
}
</script>
"""


def call_map():
    sv = SERVICES[S.service]
    pos = here() or {**SEJONG, "acc": 0}
    cfg = {"start": {"lat": pos["lat"], "lon": pos["lon"],
                     "name": "세종 5-1생활권 (시연 위치)" if S.where == WHERE_SEJONG else "현위치"},
           "dest": S.dest, "gps": S.where == WHERE_GPS, "icon": sv["icon"], "vehicle": sv["vehicle"],
           "name": sv["name"], "board": sv["board"], "voice": S.voice}
    embed(themed(CALL_HTML.replace("__CFG__", json.dumps(cfg, ensure_ascii=False))), height=750)


def page_call():
    sv = SERVICES[S.service]
    topbar()
    smart_panel()
    where_box()
    if S.where == WHERE_GPS:
        read_gps()

    # 도착지 검색 (카카오 장소 검색, 출발 위치에서 가까운 곳 위주)
    q = st.text_input("도착지 검색", S.query, placeholder="🔍  도착지 검색 (예: 세종충남대병원)",
                      label_visibility="collapsed").strip()
    if q != S.query:
        S.query = q
        pos = here() or SEJONG
        S.results = places.kakao_near(q, pos["lat"], pos["lon"]) if q else []
    if S.query and not S.results and not S.dest:
        st.info("검색 결과가 없어요. 지도를 눌러 도착지를 정해도 돼요.")
    for i, r in enumerate(S.results):
        km = f"{r['dist'] / 1000:.1f}km · " if r.get("dist") else ""
        if button(f"📍 {r['name']}  ·  {km}{r['address']}", key=f"res{i}"):
            S.dest = {"lat": r["lat"], "lon": r["lon"], "name": r["name"]}
            S.results = []
            say(f"도착지는 {r['name']}이에요. {sv['vehicle']} 부르기를 눌러 주세요.")
            st.rerun()

    call_map()
    if button("처음으로"):
        go_home()
    # 지도 화면이 도착·취소하면 대신 눌러 주는 버튼 (화면에는 안 보임)
    if button("이용 완료", key="trip_done"):
        go_home("이용해주셔서 감사합니다.")
    if button("호출 취소", key="trip_cancel"):
        go_home("호출을 취소했어요.")


# ------------------------------------------------------------------ 시작
if S.page != "login" and not S.verified:
    S.page = "login"
{"login": page_login, "home": page_home, "bus": page_bus, "call": page_call}[S.page]()
