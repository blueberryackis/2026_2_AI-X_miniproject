"""가족 구성원(친구 추가) + 가족 복약 현황 (v6.0.8)

[설계]
- 로그인·회원가입 없이 닉네임만으로 구성원을 등록한다. 저장 위치는 세션(ss.friends)이며 기존 세션 키·데이터 구조는 건드리지 않는다.
    ss.friends = [{"id": 1, "nickname": "큰딸", "taken_day": None | "2026-12-09"}, ...]
- '오늘 복용 여부'는 taken_day가 오늘(utils.day_now, 기존 하루 초기화 시각 기준)과 같으면 Yes, 아니면 No다.
  하루가 바뀌면 값을 지우지 않아도 자동으로 No가 된다.
- 본인 행은 기존 복용 기록(dose_log)에서 계산한다: 오늘 예정 슬롯이 1개 이상이고 전부 체크했으면 Yes.
- 서버·계정이 없는 시연 앱이라 다른 사람의 복용 여부는 실제로 받아 올 수 없다. 그래서 구성원 행의 스위치로 직접 체크한다.
"""
import streamlit as st

import family_profiles as FP
from utils import day_now, ss

MAX_MEMBERS = 10
MAX_LEN = 12
TABS = ["내 복약", "가족 복약 현황"]


# ---------------- 데이터 (Streamlit 화면과 분리) ----------------
def init():
    ss.setdefault("friends", [])
    ss.setdefault("friend_next_id", 1)
    ss.setdefault("med_tab", TABS[0])


def clean_name(raw):
    """앞뒤 공백 제거 + 연속 공백 하나로."""
    return " ".join(str(raw or "").split())


def add(raw):
    """닉네임으로 구성원 추가. (성공 여부, 안내 문구) 반환."""
    name = clean_name(raw)
    if not name:
        return False, "닉네임을 입력해 주세요."
    if len(name) > MAX_LEN:
        return False, f"닉네임은 {MAX_LEN}자 이내로 입력해 주세요."
    if len(ss.friends) >= MAX_MEMBERS:
        return False, f"구성원은 최대 {MAX_MEMBERS}명까지 추가할 수 있어요."
    taken_names = {f["nickname"].casefold() for f in ss.friends} | {FP.label().casefold()}
    if name.casefold() in taken_names:
        return False, f"'{name}' 닉네임은 이미 있어요. 다른 닉네임을 입력해 주세요."
    ss.friends.append({"id": ss.friend_next_id, "nickname": name, "taken_day": None})
    ss.friend_next_id += 1
    return True, f"'{name}'님을 가족 구성원으로 추가했어요."


def remove(fid):
    ss.friends = [f for f in ss.friends if f["id"] != fid]


def is_taken(f):
    return f.get("taken_day") == day_now()


def set_taken(fid, value):
    for f in ss.friends:
        if f["id"] == fid:
            f["taken_day"] = day_now() if value else None


def my_row():
    v = FP.view(ss.active_profile)
    taken = v["total"] > 0 and v["done"] == v["total"]
    detail = f"오늘 {v['done']}/{v['total']}회 복용" if v["total"] else "등록된 약이 없어요"
    return {"name": f"{v['name']} (나)", "taken": taken, "detail": detail}


def rows():
    """[본인] + [추가한 구성원] 순서의 오늘 복약 현황."""
    out = [dict(my_row(), id=None, mine=True)]
    out += [{"id": f["id"], "name": f["nickname"], "taken": is_taken(f), "detail": "직접 체크(시연)", "mine": False} for f in ss.friends]
    return out


# ---------------- 화면 ----------------
def _on_toggle(fid, key):
    set_taken(fid, bool(ss.get(key)))


def _on_remove(fid):
    remove(fid)


def render():
    """복약 탭의 '가족 복약 현황' 하위 화면: 구성원 추가 → 오늘 복용 여부(Yes/No) 목록."""
    import ui_components as U  # 지연 임포트(순환 참조 방지)
    esc = U.esc

    U.section("구성원 추가", "닉네임만으로 등록해요 · 로그인 없이 바로 사용")
    with st.form("friend_add_form", clear_on_submit=True, border=True):
        c1, c2 = st.columns([3, 1.4], vertical_alignment="bottom")
        nick = c1.text_input("닉네임(또는 이름)", max_chars=MAX_LEN, placeholder="예: 큰딸, 엄마, 짝꿍")
        sent = c2.form_submit_button("친구 추가", icon=":material/person_add:", type="primary", use_container_width=True)
    if sent:
        ok, msg = add(nick)
        if ok:
            ss.flash_ok = msg
            st.rerun()
        st.error(msg)
    st.caption("실명 대신 닉네임을 권장해요. 구성원은 이 브라우저 세션에만 저장돼요.")

    data = rows()
    yes = sum(r["taken"] for r in data)
    U.section("오늘의 가족 복약 현황", f"{yes}/{len(data)}명 복용 완료")
    for r in data:
        key = f"card_fam_{'me' if r['mine'] else r['id']}"
        with st.container(key=key):
            c1, c2 = st.columns([3, 1.3], vertical_alignment="center")
            c1.markdown(f"<div class='fam-name'>{esc(r['name'])}</div><div class='muted'>{esc(r['detail'])}</div>", unsafe_allow_html=True)
            c2.markdown(f"<div class='fam-yn {'yes' if r['taken'] else 'no'}'>{'Yes' if r['taken'] else 'No'}</div>", unsafe_allow_html=True)
            if not r["mine"]:
                t1, t2 = st.columns([2.2, 1], vertical_alignment="center")
                tkey = f"fam_tg_{r['id']}_{day_now()}"  # 날짜가 키에 들어 있어 하루가 바뀌면 스위치도 No로 새로 그려진다
                t1.toggle("오늘 복용함", value=r["taken"], key=tkey, on_change=_on_toggle, args=(r["id"], tkey))
                t2.button("삭제", key=f"fam_del_{r['id']}", icon=":material/delete:", on_click=_on_remove, args=(r["id"],), use_container_width=True)
    if not ss.friends:
        st.info("아직 추가한 구성원이 없어요. 위에서 닉네임을 입력해 추가해 보세요.")
    st.caption("Yes = 오늘 예정된 복용을 모두 마침 · No = 아직 남았거나 기록 없음. 하루 기준이 바뀌면 자동으로 No로 돌아가요. "
               "로그인·서버 연동이 없는 시연이라 다른 구성원의 복용 여부는 스위치로 직접 체크해요.")
