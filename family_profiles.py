"""가족 프로필 (v6.0.7 → v6.1.2) — 기본 프로필은 '익명' 하나이며 아빠·엄마·자녀 프리셋은 없다.
[v6.1.2] 프리셋 제거: 최초 실행 시 1번 프로필 이름은 '익명', 닉네임은 내 정보에서 바꿀 수 있다.
슬롯 2~4는 데이터 구조(FAMILY_IDS)만 남겨 두었고, 실제로 존재하는 프로필(present_ids)만 화면·계산에 쓴다.

[설계]
- 활성 프로필의 데이터는 기존 세션 키(ss.meds, ss.allergies, ss.dose_log, ss.points, ss.alg_next_id)에 그대로 둔다.
  그래서 engine·utils·화면 코드는 바꾸지 않고, '지금 선택된 가족 구성원의 데이터'를 그대로 사용한다.
- 프로필을 바꿀 때만 현재 키 값을 ss.family_profiles[현재]에 저장(stash)하고, 목표 프로필 값을 기존 키로 옮긴다.
- 저장 구조(ss.family_profiles):
    {"1": {"name": "아빠", "role": "보호자", "shared_group": None,
           "watch_connected": False, "meds": [...], "allergies": [...],
           "alg_next_id": 1, "dose_log": {...}, "points": 0}, "2": ..., "3": ..., "4": ...}
  shared_group이 같은 프로필(예: "children")은 상태 카드에서 그룹 합계로 함께 보여 준다. 데이터는 각자 분리된다.
- 세션 안에서만 유지된다(기존 앱과 같은 저장 범위).
"""
import streamlit as st

import dose_log as DL
from utils import add_med, day_now, get_entry, sync_done_from_log, ss

FAMILY_IDS = ["1", "2", "3", "4"]
LIVE_KEYS = ("meds", "allergies", "alg_next_id", "dose_log", "points")  # 활성 프로필과 주고받는 기존 세션 키
DEFAULT_PROFILES = {"1": ("익명", "본인", None)}  # v6.1.2: 프리셋(아빠·엄마·자녀) 제거, 기본 이름 '익명'
NICK_MAX = 12
GROUP_LABEL = {"children": "자녀 그룹"}
GROUP_CHOICES = ["없음", "children"]
SAMPLE_MEDS = [("타이레놀정500mg", ["08:00", "20:00"], 20, 3), ("지르텍정10mg", ["20:00"], 10, 6),
               ("훼마틴에이연질캡슐", ["08:00"], 30, 8)]


def _blank(name, role, group):
    return {"name": name, "role": role, "shared_group": group, "watch_connected": False,
            "meds": [], "allergies": [], "alg_next_id": 1, "dose_log": {}, "points": 0}


def init():
    """utils.init_state() 다음에 한 번 호출. 1번 프로필은 지금의 기존 세션 데이터를 물려받는다."""
    if "family_profiles" not in ss:
        ss.family_profiles = {pid: _blank(*v) for pid, v in DEFAULT_PROFILES.items()}
        ss.family_profiles["1"].update({k: ss[k] for k in LIVE_KEYS})
    ss.setdefault("active_profile", "1")
    ss.setdefault("fam_ver", 0)


def present_ids():
    """실제로 존재하는 프로필 번호 목록(기본은 ['1'])."""
    return [pid for pid in FAMILY_IDS if pid in ss.family_profiles]


def label():
    """화면 부제에 붙이는 현재 프로필 이름 (기본: '익명')."""
    return ss.family_profiles[ss.active_profile]["name"]


def view(pid):
    """프로필 하나의 요약. 활성 프로필은 기존 세션 키를, 나머지는 저장본을 읽는다."""
    p = ss.family_profiles[pid]
    live = pid == ss.active_profile
    meds = ss.meds if live else p["meds"]
    log = ss.dose_log if live else p["dose_log"]
    day = day_now()
    total = sum(len(m["times"]) for m in meds)
    done = sum(DL.is_taken(log, day, m["id"], t) for m in meds for t in m["times"])
    return {"pid": pid, "name": p["name"], "role": p["role"], "watch": p["watch_connected"], "done": done, "total": total,
            "n_meds": len(meds), "points": ss.points if live else p["points"],
            "allergies": ss.allergies if live else p["allergies"]}


def group_view(pid):
    """같은 shared_group 구성원의 합계. 그룹이 없으면 None."""
    g = ss.family_profiles[pid]["shared_group"]
    if not g:
        return None
    members = [view(x) for x in present_ids() if ss.family_profiles[x]["shared_group"] == g]
    return {"label": GROUP_LABEL.get(g, g), "done": sum(v["done"] for v in members),
            "total": sum(v["total"] for v in members), "n": len(members)}


def switch(pid):
    """프로필 전환: 현재 값을 저장하고 목표 프로필 값을 기존 키로 옮긴 뒤, 화면 위젯·확인 상자 상태를 맞춘다."""
    if not pid or pid not in present_ids() or pid == ss.active_profile:
        return
    cur = ss.family_profiles[ss.active_profile]               # 1) 현재 활성 값을 저장(stash)
    for k in LIVE_KEYS:
        cur[k] = ss[k]
    tgt = ss.family_profiles[pid]                             # 2) 목표 프로필 값을 기존 키로 복사
    for k in LIVE_KEYS:
        ss[k] = tgt[k]
    ss.active_profile = pid
    ss.fam_switch = pid                                       # 스위처 위젯 값도 같이 맞춘다
    ss.slot_confirm, ss.group_confirm, ss.toasted = None, None, []   # 3) 프로필별 임시 상태 초기화
    ss.form_ver += 1
    ss.alg_ver += 1
    sync_done_from_log()                                      # 4) 오늘 체크 상태를 새 프로필 기준으로 다시 계산


def switcher():
    """[상태 카드 헤더 우측] 1·2·3·4 번호형 세그먼트. 선택은 'fam_switch' 위젯 값이고, 바뀌면 switch()가 데이터를 옮긴다."""
    with st.container(key="famsw"):
        st.segmented_control("가족 프로필", FAMILY_IDS, key="fam_switch", default=ss.active_profile,
                             label_visibility="collapsed", on_change=lambda: switch(ss.get("fam_switch")))


def reset(pid):
    """프로필 비우기(빈 상태). 활성 프로필이면 기존 키를, 아니면 저장본을 비운다."""
    if pid == ss.active_profile:
        ss.meds, ss.allergies, ss.alg_next_id, ss.dose_log, ss.points = [], [], 1, {}, 0
    else:
        ss.family_profiles[pid].update(meds=[], allergies=[], alg_next_id=1, dose_log={}, points=0)
    ss.fam_ver += 1


def fill_sample(pid):
    """데모 데이터 채우기: 해당 프로필로 바꾼 뒤 샘플 약·알레르기를 넣는다(기존 샘플과 같은 값)."""
    switch(pid)
    for name, times, total, taken in SAMPLE_MEDS:
        add_med(get_entry(name), times, total, "샘플")
        ss.meds[-1]["taken"] = taken
    ss.allergies.append({"id": ss.alg_next_id, "name": "페니실린계 항생제", "kind": "약물", "reaction": "두드러기",
                         "severity": "보통", "memo": "샘플"})
    ss.alg_next_id += 1
    ss.fam_ver += 1


def set_nickname(raw):
    """활성 프로필의 닉네임을 바꾼다. (성공 여부, 안내 문구). 홈·복약·알레르기·워치 등 부제에 즉시 반영된다."""
    name = " ".join(str(raw or "").split())
    if not name:
        return False, "닉네임을 입력해 주세요."
    if len(name) > NICK_MAX:
        return False, f"닉네임은 {NICK_MAX}자 이내로 입력해 주세요."
    ss.family_profiles[ss.active_profile]["name"] = name
    return True, f"닉네임을 '{name}'(으)로 바꿨어요."


def render_nickname():
    """[내 정보] 닉네임 변경 폼. 현재 닉네임을 보여 주고, 원하는 이름으로 바꿔 저장한다."""
    with st.container(key="card_nick"):  # v6.1.5: 안내 제목 없이 '닉네임 변경' 입력·버튼만
        with st.form("nick_form", clear_on_submit=False, border=False):
            c1, c2 = st.columns([3, 1.4], vertical_alignment="bottom")
            new = c1.text_input("닉네임 변경", value=label(), max_chars=NICK_MAX, placeholder="닉네임을 입력하세요")
            sent = c2.form_submit_button("닉네임 변경", type="primary", use_container_width=True, icon=":material/edit:")
        if sent:
            ok, msg = set_nickname(new)
            if ok:
                ss.flash_ok = msg
                st.rerun()
            st.error(msg)


def render_manage():
    """[내 정보] 가족 프로필 관리: 역할·샘플 채우기·비우기. 닉네임은 render_nickname에서 바꾼다."""
    with st.expander("프로필 관리 · 역할·샘플·초기화", icon=":material/manage_accounts:"):
        for pid in present_ids():
            p = ss.family_profiles[pid]
            v = ss.fam_ver  # 초기화 뒤 위젯을 새로 그리기 위한 버전
            st.markdown(f"**{p['name']}**" + (" · 현재 보는 중" if pid == ss.active_profile else ""))
            p["role"] = st.text_input("역할", value=p["role"], key=f"fam_role_{pid}_{v}", max_chars=12)
            c5, c6 = st.columns(2)
            c5.button("샘플 채우기", key=f"fam_sample_{pid}", on_click=fill_sample, args=(pid,), use_container_width=True)
            c6.button("비우기(빈 상태)", key=f"fam_reset_{pid}", on_click=reset, args=(pid,), use_container_width=True)
        st.caption("프로필마다 약·알레르기·복용 기록이 따로 저장돼요.")
