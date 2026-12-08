"""재사용 UI 컴포넌트: 최소 CSS, 칩·카드, 상단 내비, 알림 시간 테스트 패널, 알림 배너, 약 카드, 음식 판정 카드."""
import html
import json

import streamlit as st
import streamlit.components.v1 as components

import dose_log as DL
from data import DETAIL_FIELDS, TAG_LABELS, TIME_PRESETS
from engine import allergy_conflicts, filter_foods, is_severe
from utils import (EXPIRE_OPTS, SPEEDS, all_slots, alert_text, app_now, apply_reset_hour, apply_speed, day_now, expire_left, fmt_gap,
                   go_to, next_slot, now_min, on_nav, parse_times, price_txt, real_now, remaining, request_slot_click,
                   resolve_slot_confirm, slot_taken_time, ss, start_test, stop_test, time_action)

esc = html.escape
PAGES = {"홈": "home", "복약": "medication", "상담": "forum", "알레르기": "health_and_safety", "촬영": "photo_camera",
         "약국": "local_pharmacy", "내 정보": "person"}

# 레이아웃은 Streamlit 기본 흐름 + flex gap만 사용 (absolute·음수 margin·고정 height 없음)
CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css');
.stApp, .stApp button, .stApp input, .stApp textarea {font-family:'Pretendard',-apple-system,'Segoe UI',sans-serif;}
.block-container {max-width:760px; padding-top:4rem; padding-bottom:3rem;}
.stApp h3 {font-size:1.05rem; color:#1F4D43;}
.box {border-radius:14px; padding:10px 14px; line-height:1.6; font-size:14px; border:1px solid #E3ECE8; background:#fff;}
.box.warn {background:#FFF5EA; border-color:#F6DFCC; color:#6F4226;}
.box.ok {background:#EDF7F2; border-color:#D2E8DD; color:#245E4C;}
.box.danger {background:#FFF0EE; border-color:#F2CFCA; color:#83352E;}
.box.v3 {border-left:5px solid #E05A4B;} .box.v2 {border-left:5px solid #F0A06A;} .box.v1, .box.v0 {border-left:5px solid #4FB89A;}
.row {display:flex; flex-wrap:wrap; align-items:center; gap:6px 10px;}
.chips {display:flex; flex-wrap:wrap; gap:6px; margin-top:4px;}
.chip {display:inline-flex; align-items:center; gap:4px; white-space:nowrap; line-height:1.4;
       border-radius:999px; padding:2px 10px; font-size:12px; font-weight:600; background:#E4F3EC; color:#2F7B63;}
.chip.warn {background:#FFEBDD; color:#A65A28;} .chip.red {background:#FFE1DD; color:#A8342A;}
.chip.blue {background:#E3EDFC; color:#3C64B1;} .chip.gray {background:#EEF1F0; color:#5E716A;}
.title {font-size:1.3rem; font-weight:800; color:#1F4D43; line-height:1.4;}
.sub {color:#6F857D; font-size:13px; line-height:1.5;}
.thumb {width:48px; max-width:48px; border-radius:10px; border:1px solid #E3ECE8;}
.muted {color:#82948D; font-size:12px;}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def chips(items):
    """items: [(텍스트, 종류)] → 줄바꿈 가능한 칩 묶음 HTML."""
    return '<div class="chips">' + "".join(f'<span class="chip {k}">{esc(t)}</span>' for t, k in items if t) + "</div>"


def box(body_html, kind=""):
    st.markdown(f'<div class="box {kind}">{body_html}</div>', unsafe_allow_html=True)


def page_header(title, sub=""):
    st.markdown(f'<div class="title">{esc(title)}</div>' + (f'<div class="sub">{esc(sub)}</div>' if sub else ""), unsafe_allow_html=True)


def med_chips(m, tags=False):
    items = [(m.get("category"), "blue"), ("졸음" if m.get("drowsy") else "", "warn"), ("카페인" if m.get("caffeine") else "", "warn"),
             ("e약은요" if "e약은요" in (m.get("source") or "") else "", "gray")]
    items += [(TAG_LABELS.get(t, t), "") for t in m.get("tags", [])[:4]] if tags else []
    items += [("알레르기 확인", "red")] if allergy_conflicts([m]) else []
    return chips(items)


def med_title(m, extra=""):
    img = f'<img class="thumb" src="{esc(m["image"])}" alt="낱알 이미지">' if m.get("image") else ""
    return (f'<div class="row">{img}<div><b>{esc(m["name"])}</b> <span class="muted">{esc(extra)}</span>'
            f'{med_chips(m)}</div></div>')


def entry_details(e, label="성분·주의사항·음식 궁합", key=None):
    """key가 있으면(=이미 접힘 영역 안) 토글로 펼친다. Streamlit 1.40대는 expander 중첩을 허용하지 않기 때문."""
    if key and not st.toggle(label, key=key):
        return
    with st.container(border=True) if key else st.expander(label):
        st.markdown(f"**업체** {e.get('company') or '-'} · **성분** {e['ingredients']} · **예상 가격** {price_txt(e['price'])}")
        for key, _, lab in DETAIL_FIELDS:
            if e.get(key):
                st.markdown(f"**{lab}** · {e[key]}")
        good, removed = filter_foods(e.get("good_foods") or [])
        st.markdown(f"**함께 먹으면 좋은 음식** {', '.join(good) or '-'}" + (f" (알레르기로 제외: {', '.join(removed)})" if removed else "") +
                    f"  \n**기피 음식** {', '.join(e.get('avoid_foods') or []) or '-'}")


def time_picker(kp, current):
    """복용 시각 입력: '고르기'(자주 쓰는 시각) 또는 '직접 적기'(07:15, 오후 9시 등). 정렬된 HH:MM 목록 반환."""
    mode = st.segmented_control("복용 시각 입력 방식", ["고르기", "직접 적기"], key=f"{kp}_mode", default="고르기") or "고르기"
    if mode == "직접 적기":
        txt = st.text_input("복용 시각 (쉼표로 구분)", ", ".join(current), key=f"{kp}_txt",
                            placeholder="예: 07:15, 13:30, 오후 9시, 2130")
        times, bad = parse_times(txt)
        if bad:
            st.warning(f"알아보지 못한 값: {', '.join(bad)} — 07:15, 2130, 오후 9시처럼 적어 주세요.")
        st.caption("인식된 시각: " + (" · ".join(times) if times else "없음"))
        return times
    opts = sorted(set(TIME_PRESETS) | set(current))
    return sorted(st.multiselect("복용 시각 고르기", opts, default=list(current), key=f"{kp}_sel"))


# ---------------- 설정 위젯 바인딩 ----------------
def _sync_setting(name, key, after):
    value = ss.get(key)  # 위젯 값은 읽기만 한다
    if value is None:  # 선택 해제 → 위젯을 새로 만들어 저장된 값을 다시 표시
        ss.bind_ver += 1
        return
    ss.settings[name] = value
    if after:
        after()


def bind(widget, label, name, param="value", options=None, after=None, **kw):
    """설정 위젯: 값은 ss.settings[name]에 보관하고 위젯 key에는 절대 대입하지 않는다.
    param: 초기값을 넘길 인자 이름(value / index / default)."""
    key = f"wg_set_{name}_{ss.bind_ver}"
    cur = ss.settings[name]
    kw[param] = options.index(cur) if param == "index" else cur
    pos = (label, options) if options is not None else (label,)
    return widget(*pos, key=key, on_change=_sync_setting, args=(name, key, after), **kw)


# ---------------- 내비게이션 ----------------
def nav():
    key = f"wg_nav_{ss.nav_ver}"  # 코드가 화면을 바꾸면 버전이 올라가 새 위젯으로 그려짐
    st.pills("메뉴", list(PAGES), key=key, default=ss.page, on_change=on_nav, args=(key,), label_visibility="collapsed",
             format_func=lambda p: f":material/{PAGES[p]}: {p}")


# ---------------- 알림 시간 테스트 패널 (기본 접힘) ----------------
def _chip_action(key):
    action = ss.get(key)
    ss.ui_ver += 1  # 칩 선택 표시는 새 위젯으로 초기화(위젯 key에는 대입하지 않음)
    if action:
        time_action(action)


def _sim_toggle(key):
    start_test(real_now()) if ss.get(key) else stop_test()
    ss.ui_ver += 1


def time_panel():
    now = app_now()
    if ss.sim_on:
        left = expire_left()
        st.caption(f"🧪 테스트 시각 {now:%m/%d %H:%M}" + (f" · {int(left // 60)}분 {int(left % 60):02d}초 뒤 실시간 자동 복귀" if left else ""))
    with st.expander("알림 시간 테스트", icon=":material/schedule:", expanded=False):
        tkey = f"wg_simtog_{int(ss.sim_on)}_{ss.ui_ver}"
        st.toggle("테스트 시각 사용", value=ss.sim_on, key=tkey, on_change=_sim_toggle, args=(tkey,))
        t_move, t_set = st.tabs(["시각 이동", "자동 초기화·설정"])
        with t_move:
            slots = all_slots()
            if slots:
                opts = [f"{s['mid']}|{s['idx']}" for s in slots]
                labels = {f"{s['mid']}|{s['idx']}": f"{s['time']} {s['name']}{' (완료)' if s['done'] else ''}" for s in slots}
                n = next_slot()
                key = f"wg_target_{abs(hash(tuple(opts)))}"
                ss.target_key = key  # 일반 상태에 '어느 위젯을 읽을지'만 기록
                st.selectbox("기준 복용 일정", opts, index=opts.index(f"{n['mid']}|{n['idx']}"), format_func=labels.get, key=key,
                             help=f"현재 {now:%H:%M} · 다음 복용 {n['name']} {n['time']} ({fmt_gap(n['mins'] - now_min())})")
            jkey = f"wg_jump_{ss.ui_ver}"
            st.pills("누르면 바로 그 시각으로 이동해요", ["10분 전", "5분 전", "정각", "3분 지남", "−5분", "−1분", "+1분", "+5분"],
                     key=jkey, on_change=_chip_action, args=(jkey,))
            bind(st.segmented_control, "시계 속도", "speed", "default", options=list(SPEEDS), after=apply_speed)
            c1, c2 = st.columns(2, vertical_alignment="bottom")
            bind(c1.time_input, "직접 지정", "direct", step=60)
            c2.button("이 시각으로 이동", on_click=time_action, args=("직접 지정",), use_container_width=True)
        with t_set:
            akey = f"wg_act_{ss.ui_ver}"
            st.pills("빠른 관리", ["실시간 복귀", "오늘 체크 초기화", "알림 다시", "다음날 07:50"], key=akey,
                     on_change=_chip_action, args=(akey,))
            c1, c2 = st.columns(2)
            bind(c1.selectbox, "실시간 자동 복귀", "expire", "index", options=list(EXPIRE_OPTS))
            bind(c2.selectbox, "하루 기준 시각", "reset_hour", "index", options=list(range(6)), after=apply_reset_hour,
                 format_func=lambda h: f"매일 {h:02d}:00")
            bind(st.checkbox, "복귀 시 테스트 기록(복용 체크·포인트·잔여량) 자동 원복", "restore")
            c1, c2 = st.columns(2)
            bind(c1.toggle, "브라우저 알림", "notif")
            bind(c2.toggle, "자동 갱신", "live")
            st.caption(f"매일 {ss.settings['reset_hour']:02d}:00에 복용 체크·알림이 자동 초기화돼요(테스트 시계로 날짜를 넘겨도 동작). "
                       "시각을 바꾸면 알림 기록도 비워져 10분 전·5분 전·미복용 알림이 다시 울려요.")


# ---------------- 알림 ----------------
def notify(alerts):
    """새 알림만 토스트·브라우저 알림으로 1회 발송."""
    fresh = [a for a in alerts if a["key"] not in ss.toasted]
    for a in fresh:
        ss.toasted.append(a["key"])
        head, body = alert_text(a)
        st.toast(f"{head} · {body}", icon="💊")
    if fresh and ss.settings["notif"]:
        payload = json.dumps([" · ".join(alert_text(a)) for a in fresh], ensure_ascii=False).replace("</", "<\\/")
        components.html(f"""<script>(function(){{var t={payload};function f(){{t.forEach(function(b){{try{{new Notification('💊 복약 알림',{{body:b}});}}catch(e){{}}}});}}
try{{if(!('Notification' in window))return;if(Notification.permission==='granted')f();else if(Notification.permission!=='denied')Notification.requestPermission().then(function(p){{if(p==='granted')f();}});}}catch(e){{}}}})();</script>""", height=0)


def alert_banner(alerts):
    """홈 이외 화면: 요약 한 줄 + 홈으로 가는 단일 버튼(복용 체크는 홈 한 곳에서)."""
    if not alerts:
        return
    over = sum(a["level"] == "over" for a in alerts)
    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    with c1:
        box(f"<b>{'미복용 ' + str(over) + '건' if over else ''}{' · ' if over and len(alerts) > over else ''}"
            f"{'곧 복용 ' + str(len(alerts) - over) + '건' if len(alerts) > over else ''}</b> · "
            + esc(", ".join(f"{a['med']} {a['time']}" for a in alerts[:3])), "danger" if over else "warn")
    c2.button("복용 체크", type="primary", on_click=go_to, args=("홈",), use_container_width=True)


def slot_state(m, i, alerts_by_slot):
    if m["done"][i]:
        return f"{m['times'][i]} 완료", ""
    a = alerts_by_slot.get((m["id"], i))
    if not a:
        return f"{m['times'][i]} 예정", "gray"
    return f"{m['times'][i]} {alert_text(a)[0]}", "red" if a["level"] == "over" else "warn"


def slot_controls(m, scope):
    """슬롯(복용 시각)마다 '시간 · 상태 · 버튼' 한 줄씩. 버튼 key는 scope+약id+slot_id(+시각목록 버전)로 슬롯마다 고유하다.
    누른 슬롯의 상태만 보고 처리하므로 08:00을 눌러도 20:00에는 어떤 영향도 없다."""
    now = now_min()
    for slot in m["times"]:
        taken = DL.is_taken(ss.dose_log, day_now(), m["id"], slot)
        status = DL.slot_status(taken, slot, now)
        at = slot_taken_time(m["id"], slot)
        c1, c2 = st.columns([3, 2], vertical_alignment="center")
        kind = {DL.TAKEN: "", DL.PENDING: "red" if DL.slot_minutes(slot) < now else "warn", DL.SCHEDULED: "gray"}[status]
        c1.markdown(f"**{slot}** " + chips([(DL.LABELS[status] + (f" · {at} 체크" if taken and at else ""), kind)]), unsafe_allow_html=True)
        c2.button("취소" if taken else "복용 체크", key=f"slot_{scope}_{m['id']}_{slot}_{m['tver']}",
                  icon=":material/undo:" if taken else ":material/check:", type="secondary" if taken or status == DL.SCHEDULED else "primary",
                  on_click=request_slot_click, args=(m["id"], slot), use_container_width=True)
    c = ss.get("slot_confirm")
    if c and c["mid"] == m["id"] and c["slot"] in m["times"]:
        box(esc(DL.confirm_text(c["kind"], c["slot"])), "warn")
        y, n = st.columns(2)
        y.button("네, 취소할게요" if c["kind"] == "ask_cancel" else "네, 미리 체크할게요", key=f"cf_yes_{scope}_{m['id']}", type="primary",
                 on_click=resolve_slot_confirm, args=(True,), use_container_width=True)
        n.button("아니요", key=f"cf_no_{scope}_{m['id']}", on_click=resolve_slot_confirm, args=(False,), use_container_width=True)


def med_today_card(m, alerts_by_slot, pick_pharm):
    """홈 약 카드: 약 정보 + 슬롯별 독립 복용 체크."""
    with st.container(border=True):
        st.markdown(med_title(m, f"잔여 {remaining(m)}개"), unsafe_allow_html=True)
        slot_controls(m, "home")
        if remaining(m) <= 5:
            st.button("재구매", key=f"low_{m['id']}", on_click=pick_pharm, args=(m["name"],), use_container_width=True,
                      help="잔여 5개 이하 · 최저가 약국 보기")


def verdict_card(r, limit=3):
    body = "".join(f"<div>{esc(t.replace('**', ''))}</div>" for t in r["lines"][:limit])
    alg = f"<div><b>음식 알레르기: {esc(', '.join(a['name'] for a in r['allergy']))}</b> — 섭취하지 마세요.</div>" if r["allergy"] else ""
    tip = f'<div class="muted">팁: {esc(r["tips"][0])}</div>' if r["tips"] else ""
    box(f"<b>{r['emoji']} {esc(r['label'])} · {esc(r['verdict'])}</b>{alg}{body}{tip}", f"v{min(r['level'], 3)}")


def food_cards(meds):
    good_rows, avoid_rows, removed_all = [], [], []
    for m in meds:
        kept, removed = filter_foods(m.get("good_foods") or [])
        removed_all += removed
        good_rows.append(f"<div class='muted'>{esc(m['name'])}</div>" + chips([(f, "") for f in kept] or [("-", "gray")]))
        avoid_rows.append(f"<div class='muted'>{esc(m['name'])}</div>" + chips([(f, "warn") for f in m.get("avoid_foods") or []] or [("-", "gray")]))
    c1, c2 = st.columns(2)
    with c1:
        box("<b>함께 먹으면 좋은 음식</b>" + "".join(good_rows) +
            (f"<div class='muted'>알레르기로 제외: {esc(', '.join(dict.fromkeys(removed_all)))}</div>" if removed_all else ""), "ok")
    with c2:
        box("<b>피하면 좋은 음식</b>" + "".join(avoid_rows), "warn")


def allergy_banner(meds):
    if not ss.allergies:
        return
    conf = allergy_conflicts(meds)
    severe = any(is_severe(a) for a in ss.allergies)
    lines = "".join(f"<div>{esc(a)} ↔ {esc(m)}: {esc(n)}</div>" for a, m, n in conf)
    box("<b>알레르기 주의</b> · 새 약·음식 전 의사·약사에게 알리세요" +
        chips([(f"{a['name']} · {a.get('reaction') or '반응 미기재'}", "red" if is_severe(a) else "warn") for a in ss.allergies]) + lines +
        ("<div>심한 반응 이력이 있어요. 의심 증상 시 즉시 119.</div>" if severe else ""), "danger" if conf or severe else "warn")


def show_flash():
    for k in ("flash", "flash_ok"):
        if ss.get(k):
            (st.success if k == "flash_ok" else st.info)(ss.pop(k))
