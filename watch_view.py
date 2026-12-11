"""스마트워치 연동 (v6.0.9) — 홈의 '오늘의 건강 상태' 카드(시안의 빨간 네모) + 내 정보의 워치 설정

[설계]
- 홈 카드는 본인 데이터만 4칸: 워치 연결 · 체온 · 심박수 · 활동량. 가족 번호 스위처·복용 수·리워드 타일은 없다.
- 워치가 연결되어 있지 않으면 4칸 대신 "스마트기기가 등록되어 있지 않습니다."만 보여 준다.
- 연결·해제·동기화는 내 정보 › 스마트워치 설정에서만 한다. 연결하면 홈 카드가 그 값으로 바로 바뀐다.
- 연결 여부는 기존 프로필의 watch_connected, 측정값은 프로필 안의 'watch' 딕셔너리(세션 메모리)에 둔다.
- 이 시연 앱은 실제 기기(블루투스·헬스 앱)와 통신하지 않는다. 값을 읽어 오는 곳은 read_device() 한 군데뿐이라,
  나중에 실제 연동(헬스 API 등)을 붙일 때 이 함수만 바꾸면 홈·설정 화면은 그대로 동작한다.
- 상태 문구(정상 등)는 화면용 참고 표시이며 진단이 아니다.
"""
import random

import streamlit as st

import family_profiles as FP
from utils import app_now, go_to, ss

NOT_REGISTERED = "스마트기기가 등록되어 있지 않습니다."
DEFAULT_WATCH = {"device": "내 스마트워치", "temp": 36.5, "hr": 72, "steps": 4250, "battery": 100, "synced": ""}


# ---------------- 데이터 (Streamlit 화면과 분리) ----------------
def _profile(pid=None):
    return ss.family_profiles[pid or ss.active_profile]


def registered(pid=None):
    return bool(_profile(pid)["watch_connected"])


def data(pid=None):
    d = _profile(pid).setdefault("watch", dict(DEFAULT_WATCH))
    for k, v in DEFAULT_WATCH.items():
        d.setdefault(k, v)
    return d


def read_device(prev=None):
    """워치에서 최신 값을 읽어 온다. 시연용: 처음엔 시안 값, 이후엔 정상 범위 안에서 조금씩 달라진다.
    실제 기기 연동을 붙일 때 이 함수만 바꾸면 된다(반환 형식: temp·hr·steps·battery)."""
    if not prev:
        return {k: DEFAULT_WATCH[k] for k in ("temp", "hr", "steps", "battery")}
    return {"temp": round(random.uniform(36.2, 36.9), 1), "hr": random.randint(62, 88),
            "steps": int(prev["steps"]) + random.randint(50, 600), "battery": max(5, int(prev["battery"]) - random.randint(0, 2))}


def sync(pid=None):
    d = data(pid)
    d.update(read_device(d if d["synced"] else None))
    d["synced"] = f"{app_now():%H:%M}"


def connect(pid=None):
    _profile(pid)["watch_connected"] = True
    d = data(pid)
    d["synced"] = ""
    sync(pid)


def disconnect(pid=None):
    _profile(pid)["watch_connected"] = False


def temp_status(t):
    if t < 35.5:
        return "낮음", "warn"
    if t < 37.3:
        return "정상", "ok"
    if t < 38.0:
        return "미열", "warn"
    return "발열", "bad"


def hr_status(b):
    if b < 60:
        return "낮음", "warn"
    if b <= 100:
        return "정상", "ok"
    return "높음", "warn"


def steps_status(n):
    if n < 3000:
        return "활동 적음", "warn"
    if n < 8000:
        return "활동 보통", "ok"
    return "활동 많음", "ok"


def tiles(d):
    """[(아이콘, 라벨, 값, 보조 문구, 상태, 점 모양)] 4칸. 워치가 연결돼 있으면 '연결됨'."""
    import ui_components as U  # 지연 임포트(순환 참조 방지)
    t, h, s = temp_status(d["temp"]), hr_status(d["hr"]), steps_status(d["steps"])
    return [(U.SVG["watch"], "워치 연결", "연결됨", "", "ok", ""),
            (U.SVG["temp"], "체온", f"{d['temp']:.1f} °C", t[0], t[1], "●"),
            (U.SVG["heart"], "심박수", f"{int(d['hr'])} bpm", h[0], h[1], "●"),
            (U.SVG["steps"], "활동량", f"{int(d['steps']):,} 걸음", s[0], s[1], "◔")]


# ---------------- 홈 카드 ----------------
def home_card():
    import ui_components as U  # 지연 임포트(순환 참조 방지)
    esc = U.esc
    title = "오늘의 건강 상태"
    with st.container(key="card_home_status"):
        st.markdown(f"<div class='wv-head'><span class='ico-svg'>{U.SVG['watch']}</span><b>{title}</b></div>", unsafe_allow_html=True)
        if not registered():
            st.markdown(f"<div class='wv-empty'><div class='wv-empty-ico'>{U.SVG['watch']}</div><div class='card-title'>{esc(NOT_REGISTERED)}</div>"
                        f"<div class='muted'>내 정보 › 스마트워치에서 연결하면 체온·심박수·활동량이 여기에 나와요.</div></div>", unsafe_allow_html=True)
            st.button("워치 연결하러 가기", key="home_watch_go", icon=":material/watch:", type="tertiary", on_click=go_to, args=("내 정보",))
            return
        d = data()
        cells = "".join(f"<div class='wv-cell'><div class='wv-ico'>{ico}</div><div class='wv-lab'>{esc(lab)}</div>"
                        f"<div class='wv-val'>{esc(val)}</div>"
                        f"<div class='wv-sub {kind}'>{(dot + ' ') if dot and sub else ''}{esc(sub)}</div></div>"
                        for ico, lab, val, sub, kind, dot in tiles(d))
        st.markdown(f"<div class='wv-grid'>{cells}</div>", unsafe_allow_html=True)


# ---------------- 내 정보 › 스마트워치 설정 ----------------
def _set(pid, field, key):
    data(pid)[field] = ss[key]


def render_settings():
    """내 정보의 설정 목록 안에 들어가는 '스마트워치' 항목: 연결·해제·동기화·시연용 값."""
    pid = ss.active_profile
    with st.expander("스마트워치", icon=":material/watch:"):
        st.caption(f"{FP.label()}님의 워치예요. 연결하면 홈의 '오늘의 건강 상태'에 체온·심박수·활동량이 연동돼요.")
        if not registered():
            st.info(NOT_REGISTERED)
            st.button("워치 연결하기", key="watch_connect", icon=":material/link:", type="primary", on_click=connect, args=(pid,),
                      use_container_width=True)
            st.caption("시연 앱이라 실제 기기와 통신하지 않고, 연결하면 예시 값이 연동돼요.")
            return
        d = data(pid)
        st.success(f"연결됨 · {d['device']} · 마지막 동기화 {d['synced'] or '-'} · 배터리 {int(d['battery'])}%")
        c1, c2 = st.columns(2)
        c1.button("지금 동기화", key="watch_sync", icon=":material/sync:", on_click=sync, args=(pid,), use_container_width=True)
        c2.button("연결 해제", key="watch_disconnect", icon=":material/link_off:", on_click=disconnect, args=(pid,), use_container_width=True)
        with st.expander("시연용 값 직접 입력"):
            tk, hk, sk = f"wv_temp_{pid}", f"wv_hr_{pid}", f"wv_steps_{pid}"
            a, b, c = st.columns(3)
            a.number_input("체온(°C)", 34.0, 42.0, float(d["temp"]), 0.1, key=tk, on_change=_set, args=(pid, "temp", tk))
            b.number_input("심박수(bpm)", 30, 220, int(d["hr"]), 1, key=hk, on_change=_set, args=(pid, "hr", hk))
            c.number_input("걸음 수", 0, 50000, int(d["steps"]), 100, key=sk, on_change=_set, args=(pid, "steps", sk))
