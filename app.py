"""PaceGuide - 교통약자도 편한 대중교통 길안내 (Streamlit)"""
import hashlib
import html
import json
import time

import streamlit as st
import streamlit.components.v1 as components

import nlu
import places
import realtime
import routing
import transit

try:  # 브라우저 GPS 위치 읽기 (pip install streamlit-js-eval). 없으면 GPS 출발 기능만 꺼진다.
    from streamlit_js_eval import get_geolocation
except ImportError:
    get_geolocation = None

st.set_page_config(page_title="PaceGuide", page_icon="🚇", layout="centered")

# ------------------------------------------------------------------ 디자인
CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css');
html, body, [class*="css"], .stApp { font-family: 'Pretendard', sans-serif; }
.stApp { background: #E6DFF6; }
.block-container { max-width: 460px; padding: 1rem 1rem 6rem; }
#MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
.topbar { background: #4B1F8C; color: #fff; border-radius: 18px; padding: 14px 18px;
          display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.topbar b { font-size: 1.15rem; letter-spacing: -0.2px; }
.chip { background: rgba(255,255,255,.18); border-radius: 999px; padding: 3px 11px; font-size: .8rem; }
.rc { background: #fff; border-radius: 18px; padding: 14px 16px; margin: 8px 0 4px;
      box-shadow: 0 2px 10px rgba(75,31,140,.10); }
.rc-top { display: flex; justify-content: space-between; align-items: baseline; }
.rc-min { font-size: 1.7rem; font-weight: 800; color: #2B1A4A; }
.rc-min small { font-size: .9rem; font-weight: 600; margin-left: 2px; }
.rc-tag { background: #4B1F8C; color: #fff; border-radius: 8px; padding: 2px 9px; font-size: .75rem; }
.rc-mid { margin: 8px 0 4px; }
.bd { display: inline-block; min-width: 26px; text-align: center; color: #fff; font-weight: 700;
      border-radius: 7px; padding: 2px 7px; margin-right: 6px; font-size: .85rem; background: #7A6F95; }
.rc-sub { color: #7A6F95; font-size: .85rem; }
.step { background: #fff; border-radius: 18px; padding: 18px; margin: 10px 0;
        box-shadow: 0 2px 10px rgba(75,31,140,.10); }
.step .n { color: #7A6F95; font-size: .85rem; }
.step .t { color: #2B1A4A; font-size: 1.35rem; font-weight: 700; line-height: 1.45; margin-top: 4px; }
.rt { background: #F4F0FB; border-radius: 12px; padding: 10px 12px; margin-top: 10px; font-size: .92rem; color: #2B1A4A; }
.stButton > button { border-radius: 14px; font-weight: 600; min-height: 3rem; width: 100%; }
.stButton > button[kind="primary"] { background: #4B1F8C; border-color: #4B1F8C; color: #fff; }
.hero { text-align: center; padding: 28px 8px 10px; color: #2B1A4A; }
.hero h1 { font-size: 2rem; margin: 0 0 6px; }
.hero p { color: #5d5278; margin: 0; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

# ------------------------------------------------------------------ 상태
DEFAULTS = {"page": "login", "user_type": "일반", "wheelchair": False, "voice": True,
            "nickname": "", "messages": [], "pending": {}, "options": [],
            "route": None, "step": 0, "speak_auto": False, "farewell": "",
            "last_audio": "", "gps": None, "use_gps": False}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
S = st.session_state


def mode():
    return "휠체어" if S.wheelchair else S.user_type


def go(page):
    S.page = page
    st.rerun()


def embed(page, height):
    """HTML 조각을 화면에 넣는다 (새 버전은 st.iframe, 옛 버전은 components.html)."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:
        components.html(page, height=height)


# ------------------------------------------------------------------ 음성 안내 (브라우저 읽어주기)
def speak_widget(text, auto):
    """브라우저의 음성합성으로 읽어 준다. 스마트폰은 버튼을 눌러야 소리가 나는 경우가 있어요."""
    t = json.dumps(text, ensure_ascii=False)
    auto_js = "go();" if auto and S.voice else ""
    embed(f"""
    <button onclick="go()" style="width:100%;padding:10px;border-radius:12px;border:1px solid #4B1F8C;
      background:#fff;color:#4B1F8C;font-size:15px;font-weight:600;font-family:sans-serif">🔊 다시 듣기</button>
    <script>
      function go() {{
        const u = new SpeechSynthesisUtterance({t});
        u.lang = 'ko-KR'; u.rate = 0.95;
        speechSynthesis.cancel(); speechSynthesis.speak(u);
      }}
      {auto_js}
    </script>""", height=52)


# ------------------------------------------------------------------ 화면 조각
def topbar():
    chip = S.user_type + (" · 휠체어" if S.wheelchair else "")
    st.markdown(f'<div class="topbar"><b>PaceGuide</b><span class="chip">{chip}</span></div>',
                unsafe_allow_html=True)


def route_card(o, recommended):
    if "badges" in o:  # 서울 전체 길찾기(transit.py) 결과
        badges = "".join(f'<span class="bd" style="background:{c}">{html.escape(str(n))}</span>'
                         for n, c in o["badges"])
        sub = o["sub"]
    elif o["kind"] == "walk":
        badges = '<span class="bd">도보</span>'
        sub = f"걸어서 {round(o['meters'])}m"
    else:
        badges = "".join(
            f'<span class="bd" style="background:{routing.LINE_COLOR[l]}">{l[0]}</span>'
            for l in o["lines"])
        sub = (f"{o['board']}역 승차 → {o['alight']}역 하차 · 도보 {round(o['meters'])}m"
               f" · 환승 {o['transfers']}회")
    tag = '<span class="rc-tag">추천</span>' if recommended else ""
    st.markdown(f"""<div class="rc"><div class="rc-top">
      <span class="rc-min">{o['minutes']}<small>분</small></span>{tag}</div>
      <div class="rc-mid">{badges}</div><div class="rc-sub">{sub}</div></div>""",
                unsafe_allow_html=True)


def add(role, text):
    S.messages.append({"role": role, "content": text})


def handle(text):
    """사용자 말을 해석해서 답하고, 필요하면 경로를 찾는다."""
    add("user", text)
    o_name, d_name = nlu.parse(text, S.pending)
    S.options = []
    # 도착지만 말했고 GPS 위치를 알고 있으면 현재 위치에서 출발 (네이버 지도처럼)
    if d_name and not o_name and S.gps:
        o_name = nlu.HERE

    def resolve(name):
        if name == nlu.HERE:
            return S.gps
        return places.resolve(name)  # 앱 데이터에 없으면 카카오 장소 검색

    origin, dest = resolve(o_name), resolve(d_name)
    missing = [n for n, p in ((o_name, origin), (d_name, dest)) if n and not p]
    S.pending = {"origin": o_name if origin else None, "dest": d_name if dest else None}

    def label(p):
        return f"{p['name']} ({p['address']})" if p.get("address") else p["name"]

    if nlu.HERE in missing:
        add("assistant", "현재 위치를 아직 몰라요. 위의 **📍 내 위치 사용**을 켜고 위치 권한을 허용해 주세요. "
                         "또는 출발지 이름을 알려 주세요.")
    elif missing:
        add("assistant", f"'{missing[0]}'(이)라는 장소를 찾지 못했어요. 가게·건물 이름이나 주소로 다시 알려 주세요.")
    elif not origin and not dest:
        add("assistant", "출발지와 도착지를 알려 주세요.\n\n"
                         "예: 혜화역에서 광화문까지 / 서울대병원에서 명동교자까지 가고 싶어")
    elif not origin:
        add("assistant", f"{label(dest)}까지 가시는군요. 어디에서 출발하시나요?")
    elif not dest:
        add("assistant", f"{label(origin)}에서 출발하시는군요. 어디로 가시나요?")
    elif (origin["lat"], origin["lon"]) == (dest["lat"], dest["lon"]):
        add("assistant", "출발지와 도착지가 같아요. 다시 알려 주세요.")
        S.pending = {}
    else:
        S.pending = {}
        both_in_area = (routing.in_area(origin["lat"], origin["lon"])
                        and routing.in_area(dest["lat"], dest["lon"]))
        try:  # 서울 전체: 도보·버스·지하철 (ODsay)
            options = transit.search(origin, dest, mode())
        except transit.TransitError as e:
            # ODsay를 못 쓰면 종로·중구 안에서는 자체 엔진(도보·지하철)으로
            options = routing.plan(origin, dest, mode()) if both_in_area else []
            if not options:
                add("assistant", f"출발 {label(origin)}\n\n도착 {label(dest)}\n\n"
                                 f"경로를 찾지 못했어요. ({e})")
                return
        if not options:
            add("assistant", f"{origin['name']}에서 {dest['name']}까지 갈 수 있는 경로를 찾지 못했어요.")
        else:
            S.options = options
            who = {"일반": "", "교통약자": " (걷는 거리와 환승을 줄인 순서)",
                   "휠체어": " (육교·지하도를 피하고 환승을 줄인 순서)"}[mode()]
            add("assistant", f"출발 {label(origin)}\n\n도착 {label(dest)}\n\n"
                             f"경로를 찾았어요{who}. 아래에서 고르면 안내를 시작합니다.")


def start_guide(option):
    S.route = {**option, "id": int(time.time())}  # id: 지도에 이번 안내의 이동 동선을 따로 저장하려고
    S.step = 0
    S.speak_auto = True
    go("guide")


# ------------------------------------------------------------------ 1. 설정(로그인) 화면
def page_login():
    st.markdown('<div class="hero"><h1>🚇 PaceGuide</h1>'
                '<p>나에게 맞는 속도로 가는 대중교통 길안내</p></div>', unsafe_allow_html=True)
    S.nickname = st.text_input("이름 (선택)", S.nickname, placeholder="예: 민지")
    S.user_type = st.radio("이용 유형", ["일반", "교통약자"],
                           index=["일반", "교통약자"].index(S.user_type), horizontal=True)
    if S.user_type == "교통약자":
        S.wheelchair = st.checkbox("휠체어를 사용해요", S.wheelchair)
        st.caption("걷는 거리와 환승을 줄이고, 계단이 있을 수 있는 육교·지하도를 피해서 안내해요.")
    else:
        S.wheelchair = False
    S.voice = st.toggle("음성 안내 사용", S.voice)
    if st.button("시작하기", type="primary"):
        if not S.messages:
            who = f"{S.nickname}님, " if S.nickname else ""
            add("assistant", f"{who}안녕하세요! 어디에서 어디로 가시나요?\n\n"
                             "예: “혜화역에서 명동교자까지 가고 싶어”")
        go("home")


# ------------------------------------------------------------------ 2. 채팅 화면
def gps_box():
    """📍 내 위치 사용: 켜면 브라우저에 위치를 물어보고, 받은 좌표를 출발지로 쓸 수 있게 저장한다."""
    if get_geolocation is None:
        st.caption("📍 내 위치 기능을 쓰려면 `pip install streamlit-js-eval` 후 다시 실행해 주세요.")
        return
    S.use_gps = st.toggle("📍 내 위치 사용", S.use_gps)
    if not S.use_gps:
        S.gps = None
        return
    # 컴포넌트 이름이 S.gps와 같으면 브라우저 응답이 S.gps를 덮어써서 다른 이름을 쓴다
    loc = get_geolocation(component_key="geo_reader")
    if loc and "coords" in loc:
        lat, lon = loc["coords"]["latitude"], loc["coords"]["longitude"]
        old = S.gps if isinstance(S.gps, dict) and "lat" in S.gps else None
        if not old or (round(old["lat"], 4), round(old["lon"], 4)) != (round(lat, 4), round(lon, 4)):
            S.gps = {"name": nlu.HERE, "lat": lat, "lon": lon,
                     "address": places.address_of(round(lat, 5), round(lon, 5))}
    elif loc and "error" in loc:
        st.warning("위치를 가져오지 못했어요. 브라우저 위치 권한을 허용했는지 확인해 주세요.")
    if S.gps:
        st.caption(f"📍 {S.gps['address'] or '현재 위치'} — 도착지만 말하면 여기서 출발해요.")
    else:
        st.caption("위치를 찾는 중이에요… (처음에는 브라우저가 위치 권한을 물어봐요)")


def tab_chat():
    gps_box()
    for m in S.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])
    if S.farewell:
        with st.chat_message("assistant"):
            st.write(S.farewell)
        speak_widget(S.farewell, auto=True)
        S.farewell = ""
    for i, o in enumerate(S.options):
        route_card(o, recommended=(i == 0))
        if st.button("이 경로로 안내 시작", key=f"go{i}", type="primary" if i == 0 else "secondary"):
            start_guide(o)

    with st.expander("🎤 음성으로 말하기"):
        audio = st.audio_input("마이크를 누르고 말한 뒤 멈춤을 눌러 주세요")
        if audio is not None:
            h = hashlib.md5(audio.getvalue()).hexdigest()
            if h != S.last_audio:
                S.last_audio = h
                text = realtime.transcribe(audio)
                if text:
                    handle(text)
                    st.rerun()
                else:
                    st.warning("잘 알아듣지 못했어요. 다시 말하거나 글로 입력해 주세요.")

    text = st.chat_input("출발지와 도착지를 알려 주세요")
    if text:
        handle(text)
        st.rerun()


def tab_realtime():
    st.subheader("지하철 실시간")
    station = st.text_input("역 이름", placeholder="예: 종로3가").strip().removesuffix("역")
    if station:
        rows, err = realtime.subway_arrivals(station)
        if err:
            st.info(err)
        for r in rows:
            st.markdown(f"**{r['방면']}**  \n{r['도착']}")
    st.subheader("버스 실시간")
    if not realtime.secret("DATA_GO_KEY"):
        st.info("버스 인증키가 없어 실시간 정보를 건너뛰었어요.")
        return
    q = st.text_input("정류소 이름 (일부만)", placeholder="예: 혜화역").strip()
    if not q:
        return
    try:
        found = realtime.find_bus_stops(q)
    except Exception as e:
        st.error(f"버스 정보를 불러오지 못했어요: {e}")
        return
    if not found:
        st.info("해당 이름의 정류소가 없어요.")
        return
    # 같은 이름의 정류소가 길 양쪽에 있어서 정류소 번호를 같이 보여 준다
    labels = [f"{n} ({ars})" for n, ars in found]
    name, ars = found[labels.index(st.selectbox("정류소", labels))]
    low_only = st.checkbox("저상버스만 보기", value=mode() != "일반")
    try:
        buses = realtime.stop_arrivals(ars)
    except Exception as e:
        st.error(f"도착 정보를 불러오지 못했어요: {e}")
        return
    if buses:
        st.caption(f"다음 정류장: {buses[0]['다음정류장']}  (길 건너편 정류소는 번호가 달라요)")
    shown = 0
    for b in buses:
        arrivals = [a for a in b["도착"] if a[1] or not low_only]
        if not arrivals:
            continue
        shown += 1
        lines = "  \n".join(
            f"{msg}{' · ♿ 저상' if low else ''}{f' · {busy}' if busy else ''}"
            for msg, low, busy in arrivals)
        st.markdown(f"**{b['버스']}** <span style='color:#7A6F95'>{b['방면']} 방면</span>  \n{lines}",
                    unsafe_allow_html=True)
    if not shown:
        st.info("곧 오는 저상버스가 없어요." if low_only else "도착 예정인 버스가 없어요.")


def page_home():
    topbar()
    c1, c2 = st.columns([3, 1])
    with c2:
        if st.button("설정"):
            go("login")
    t1, t2 = st.tabs(["길찾기", "실시간 도착"])
    with t1:
        tab_chat()
    with t2:
        tab_realtime()


# ------------------------------------------------------------------ 3. 길안내 화면
STEP_ICON = {"walk": "🚶", "board": "🚇", "ride": "🚇", "transfer": "🔄",
             "arrive": "📍", "info": "ℹ️", "lift": "🛗", "bus_board": "🚌", "bus_ride": "🚌"}


MAP_HTML = """
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  body { margin: 0; font-family: sans-serif; }
  #map { height: 330px; border-radius: 18px; }
  #bar { display: flex; gap: 8px; align-items: center; margin-top: 6px; font-size: 13px; color: #5d5278; }
  #bar span { flex: 1; }
  #bar button { border: 1px solid #4B1F8C; background: #fff; color: #4B1F8C; border-radius: 10px;
                padding: 6px 10px; font-weight: 600; font-size: 13px; }
</style>
<div id="map"></div>
<div id="bar"><span id="info">📍 내 위치를 찾는 중…</span>
  <button id="follow">내 위치 따라가기</button><button id="clear">동선 지우기</button></div>
<script>
const STEPS = __STEPS__, IDX = __IDX__, KEY = "paceguide_trail___RID__";
const map = L.map("map");
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            {maxZoom: 19, attribution: "© OpenStreetMap"}).addTo(map);
const ll = c => [c[1], c[0]];
STEPS.forEach((s, i) => {
  if (s.coords.length < 2) return;
  const now = i === IDX, ride = s.kind.includes("ride");
  L.polyline(s.coords.map(ll), {
    color: now ? "#FF5A5F" : (s.color || (ride ? "#4B1F8C" : "#9682BE")),
    weight: now ? 8 : (ride ? 6 : 4), opacity: now ? 1 : 0.75,
    dashArray: s.kind === "walk" && !now ? "2 8" : null, lineCap: "round"}).addTo(map);
});
const cur = STEPS[IDX].coords.map(ll), target = cur[cur.length - 1];
const end = STEPS[STEPS.length - 1].coords[0];
L.circleMarker(ll(end), {radius: 7, color: "#fff", weight: 2, fillColor: "#2B1A4A", fillOpacity: 1})
  .addTo(map).bindTooltip("도착");
L.circleMarker(cur[0], {radius: 9, color: "#fff", weight: 3, fillColor: "#FF5A5F", fillOpacity: 1}).addTo(map);
if (cur.length > 1) map.fitBounds(cur, {padding: [30, 30], maxZoom: 17}); else map.setView(cur[0], 17);

// ---- 실시간 내 위치 + 지나온 동선 (브라우저에 저장되어 다음 단계로 넘어가도 유지돼요)
function meters(a, b) {
  const r = 6371000, p = Math.PI / 180, dp = (b[0] - a[0]) * p, dl = (b[1] - a[1]) * p;
  const h = Math.sin(dp / 2) ** 2 + Math.cos(a[0] * p) * Math.cos(b[0] * p) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(h));
}
let trail = [];
try { trail = JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) {}
const trailLine = L.polyline(trail, {color: "#1E88E5", weight: 5, opacity: 0.6}).addTo(map);
let me = null, ring = null, follow = false;
const info = document.getElementById("info");
document.getElementById("follow").onclick = e => {
  follow = !follow; e.target.textContent = follow ? "따라가기 끄기" : "내 위치 따라가기";
  if (follow && me) map.setView(me.getLatLng(), 17);
};
document.getElementById("clear").onclick = () => {
  trail = []; trailLine.setLatLngs([]); try { localStorage.removeItem(KEY); } catch (e) {}
};
function onPos(p) {
  const pos = [p.coords.latitude, p.coords.longitude], acc = p.coords.accuracy;
  if (!me) {
    ring = L.circle(pos, {radius: acc, color: "#1E88E5", weight: 1, fillOpacity: 0.08}).addTo(map);
    me = L.circleMarker(pos, {radius: 8, color: "#fff", weight: 3, fillColor: "#1E88E5", fillOpacity: 1}).addTo(map);
  } else { me.setLatLng(pos); ring.setLatLng(pos).setRadius(acc); }
  const last = trail[trail.length - 1];
  if (acc < 60 && (!last || meters(last, pos) > 5)) {   // 부정확한 위치는 동선에 넣지 않는다
    trail.push(pos); if (trail.length > 3000) trail.shift();
    trailLine.setLatLngs(trail);
    try { localStorage.setItem(KEY, JSON.stringify(trail)); } catch (e) {}
  }
  info.textContent = `📍 이번 안내 끝 지점까지 약 ${Math.round(meters(pos, target))}m · 정확도 ±${Math.round(acc)}m`;
  if (follow) map.panTo(pos);
}
if (navigator.geolocation) {
  navigator.geolocation.watchPosition(onPos,
    err => { info.textContent = "📍 위치를 가져올 수 없어요 (위치 권한 · https 접속 확인)"; },
    {enableHighAccuracy: true, maximumAge: 3000, timeout: 20000});
} else { info.textContent = "📍 이 브라우저는 위치 기능을 지원하지 않아요"; }
</script>
"""


def draw_map(steps, idx):
    """경로 + 현재 단계(빨강) + 실시간 내 위치(파랑 점) + 지나온 동선(파랑 선). 지도 키 필요 없음."""
    slim = [{"kind": s["kind"], "color": s.get("color"),
             "coords": [[float(a), float(b)] for a, b in s["coords"]]} for s in steps]
    page = (MAP_HTML.replace("__STEPS__", json.dumps(slim))
            .replace("__IDX__", str(idx)).replace("__RID__", str(S.route.get("id", 0))))
    embed(page, height=380)


def page_guide():
    o = S.route
    steps = o["steps"]
    idx = min(S.step, len(steps) - 1)
    cur = steps[idx]
    topbar()

    if idx == 0:
        st.markdown("""<div class="step"><div class="t">경로안내를 시작합니다.</div></div>""",
                    unsafe_allow_html=True)
    draw_map(steps, idx)

    mins = f" · 약 {cur['minutes']}분" if cur["minutes"] else ""
    st.markdown(f"""<div class="step"><div class="n">{idx + 1} / {len(steps)}{mins}</div>
      <div class="t">{STEP_ICON.get(cur['kind'], '')} {cur['text']}</div></div>""",
                unsafe_allow_html=True)

    if cur["kind"] == "board":  # 승차 안내 때 실시간 열차 정보를 붙인다
        rows, err = realtime.subway_arrivals(cur["station"], cur["line"], cur["next"])
        body = "<br>".join(f"{r['방면']} · {r['도착']}" for r in rows) if rows else err
        st.markdown(f'<div class="rt"><b>실시간 열차</b><br>{body}</div>', unsafe_allow_html=True)
    elif cur["kind"] == "bus_board" and cur.get("ars"):  # 버스: 탈 노선의 도착·저상버스 정보
        try:
            rows = [b for b in realtime.stop_arrivals(cur["ars"]) if b["버스"] in cur["buses"]]
            body = "<br>".join(
                f"<b>{b['버스']}</b> " + " / ".join(
                    f"{msg}{' ♿저상' if low else ''}" for msg, low, _ in b["도착"]) for b in rows
            ) or "도착 정보가 없어요."
        except Exception:
            body = "실시간 버스 정보를 불러오지 못했어요."
        st.markdown(f'<div class="rt"><b>실시간 버스</b><br>{body}</div>', unsafe_allow_html=True)

    speak_widget(cur["text"], auto=S.speak_auto)
    S.speak_auto = False

    last = idx == len(steps) - 1
    c1, c2 = st.columns(2)
    with c1:
        if st.button("◀ 이전", disabled=idx == 0):
            S.step = idx - 1
            S.speak_auto = True
            st.rerun()
    with c2:
        if last:
            if st.button("안내 종료", type="primary"):
                finish()
        elif st.button("다음 ▶", type="primary"):
            S.step = idx + 1
            S.speak_auto = True
            st.rerun()
    if not last and st.button("안내 중단"):
        finish(arrived=False)


def finish(arrived=True):
    S.route, S.step, S.options = None, 0, []
    S.messages = []
    S.farewell = "경로안내를 종료합니다." if arrived else "안내를 중단했어요."
    who = f"{S.nickname}님, " if S.nickname else ""
    add("assistant", f"{who}어디로 가시나요? 출발지와 도착지를 알려 주세요.")
    go("home")


# ------------------------------------------------------------------ 시작
{"login": page_login, "home": page_home, "guide": page_guide}[S.page]()



