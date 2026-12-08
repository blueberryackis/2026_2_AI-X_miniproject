"""나만의 주치의 AI 에이전트 v4 — 메인 라우팅과 7개 화면 흐름.
실행: streamlit run app.py  (모듈: data · utils · engine · ui_components)
주의: 내장 의약품·약국 정보와 AI 응답은 시연용 참고 정보이며 진단·처방을 대신하지 않습니다."""
import re
import zlib

import streamlit as st

st.set_page_config(page_title="나만의 주치의 AI 에이전트", page_icon="💚", layout="centered")

import engine as E  # noqa: E402
import ui_components as U  # noqa: E402
from data import (BUILTIN_DB, CATEGORIES, CAT_PRICE, CAT_TIMES, COMMON_ALLERGENS, COURSES, DETAIL_FIELDS, DRUG_KEY_NAMES,  # noqa: E402
                  FOOD_QUICK, ONSETS, PROVIDERS, QUICK_PROMPTS, REACTIONS, SEVERITIES, SYMPTOMS, SYNCABLE, TAG_INTRC, TAG_LABELS)
from utils import (DrugApiError, add_med, ask_ai, auto_tags, cache_items, catalog, check_sim_expire, clear_cache,  # noqa: E402
                   compute_alerts, drug_api_key, easy_drug_search, ensure_daily_reset, entry_from_api, expire_left, get_entry, init_state,
                   make_med, pick_pharm, price_txt, remaining, resolve_key, save_cache_items, set_times, short, ss,
                   sync_builtin, tag_foods, today_stats, app_now, won)
import config  # noqa: E402
from drug_store import SRC_LABEL, hybrid_search, load_static  # noqa: E402

U.inject_css()
init_state()
check_sim_expire()
ensure_daily_reset()
ss.rendered_minute = app_now().strftime("%Y%m%d%H%M")
CAT, CAT_BY = catalog()


def register_form(entry, kp):
    """복용 시간·수량 입력 + 등록 버튼 (DB·직접 입력 공통)."""
    conf = E.allergy_conflicts([entry])
    if conf:
        st.error("알레르기 확인 필요 — " + " / ".join(f"{a}: {n}" for a, _, n in conf))
    new = [c for c in E.all_checks(ss.meds + [make_med(entry, entry["default_times"], 30, "", -1)]) if c not in E.all_checks(ss.meds)]
    if new:
        st.warning("지금 등록된 약과 함께 복용 시 주의\n\n" + "\n\n".join(new))
    times = U.time_picker(kp, entry["default_times"])
    total = st.number_input("전체 수량(알·포)", 1, 1000, 30, key=f"{kp}_tt")
    if st.button("이 약 등록", type="primary", icon=":material/add:", use_container_width=True, key=f"{kp}_add"):
        if not entry["name"] or not times:
            st.error("약품명과 복용 시각을 입력해 주세요.")
        else:
            add_med(entry, times, total)
            ss.flash_ok, ss.form_ver = f"{entry['name']} 등록 완료 — 홈 알림·음식 판정·상담에 바로 반영돼요.", ss.form_ver + 1
            st.rerun()


# =========================================================
# 화면
# =========================================================
def page_home(alerts):
    meds, (done, total) = ss.meds, today_stats()
    U.page_header("오늘도 함께 챙겨요 👋", f"{app_now():%m월 %d일 %H:%M}{' (테스트 시각)' if ss.sim_on else ''} · 리워드 {ss.points}P")
    U.allergy_banner(meds)
    st.progress(done / total if total else 0.0, text=f"오늘 복약 {done}/{total}회" + (" · 모두 완료!" if total and done == total else ""))
    st.subheader("오늘 복용")
    if not meds:
        st.info("등록된 약이 없어요. 복약 탭에서 등록해 주세요.")
    by_slot = {(a["mid"], a["idx"]): a for a in alerts}
    for m in meds:
        U.med_today_card(m, by_slot, pick_pharm)
    notes = E.all_checks(meds) + [f"🟠 **{m['name']}**은(는) 졸음을 유발할 수 있어 운전·기계 조작 전 주의하세요." for m in meds if m.get("drowsy")]
    if notes:
        with st.expander(f"복용 주의 {len(notes)}건", icon=":material/warning:"):
            st.markdown("\n\n".join(notes))
    st.subheader("이 음식 먹어도 될까?")
    food = st.pills("음식 선택", list(FOOD_QUICK), key="home_food", label_visibility="collapsed")
    if food:
        U.verdict_card(E.analyze_food(FOOD_QUICK[food], meds))
        st.button(f"'{food}' 자세히 상담하기", icon=":material/forum:", on_click=ask_ai, args=(f"{food} 먹어도 돼?",), use_container_width=True)
    with st.expander("함께 먹으면 좋은 음식 · 피할 음식", icon=":material/restaurant:"):
        U.food_cards(meds or [get_entry("타이레놀정500mg")])
    st.progress(min(ss.points / 500, 1.0), text=f"리워드 {ss.points} / 500P (커피 쿠폰 교환은 내 정보에서)")


def page_med(alerts):
    U.page_header("복약 관리", "약 등록 · 복용 체크 · 복용 시각 설정")
    U.alert_banner(alerts)
    v = ss.form_ver
    with st.expander("약 추가", icon=":material/add_circle:", expanded=not ss.meds):
        t_db, t_api, t_man = st.tabs([f"DB {len(CAT)}종", "e약은요 검색", "직접 입력"])
        with t_db:
            cats = [c for c in CATEGORIES if any(d["category"] == c for d in CAT)]
            fcat = st.pills("분류", cats, key=f"dbcat_{v}", label_visibility="collapsed")
            kw = st.text_input("이름·성분 검색", key=f"dbkw_{v}", placeholder="예: 이부프로펜, 비타민D")
            pool = [d["name"] for d in CAT if (not fcat or d["category"] == fcat) and kw.lower() in (d["name"] + d["ingredients"]).lower()]
            if pool:
                flagged = {n for n in pool if E.allergy_conflicts([CAT_BY[n]])}
                name = st.selectbox(f"약품 ({len(pool)}종)", pool, key=f"dbsel_{v}_{fcat}_{kw}",
                                    format_func=lambda n: ("⚠ " if n in flagged else "") + n)
                entry = get_entry(name)
                st.markdown(U.med_title(entry, entry.get("company") or ""), unsafe_allow_html=True)
                U.entry_details(entry, "상세 정보 보기", key=f"dbd_{v}")
                register_form(entry, f"db_{v}_{zlib.crc32(name.encode())}")
            else:
                st.info("검색 결과가 없어요. e약은요 검색이나 직접 입력을 이용해 주세요.")
        with t_api:
            n_static = len(load_static())
            st.caption(f"조회 순서: 정적 데이터({n_static}건) → 로컬 캐시 → 실시간 API(없을 때만)" +
                       ("" if drug_api_key() else " · ServiceKey가 없어 API는 쉬는 중"))
            c1, c2 = st.columns(2)
            q_item = c1.text_input("제품명", key=f"api_item_{v}", placeholder="예: 타이레놀")
            q_entp = c2.text_input("업체명", key=f"api_entp_{v}")
            b1, b2 = st.columns(2)
            go, live = b1.button("검색", icon=":material/search:", key=f"api_go_{v}", use_container_width=True), \
                b2.button("최신 정보로 다시 확인", icon=":material/cloud_sync:", key=f"api_live_{v}", use_container_width=True,
                          disabled=not drug_api_key(), help="로컬 데이터를 건너뛰고 e약은요 API를 직접 호출해요.")
            if go or live:
                try:
                    ss.api_results = hybrid_search(q_item, q_entp, force_live=live)
                except DrugApiError as e:
                    ss.api_results = None
                    st.warning(f"{e} 내장 DB에서 찾아보세요.")
            res = ss.get("api_results")
            if res:
                st.markdown(U.chips([(f"출처: {SRC_LABEL[res['source']]}", "blue" if res["source"] == "api" else "")]), unsafe_allow_html=True)
                st.caption(res["note"])
            for i, it in enumerate((ss.get("api_results") or {}).get("items", [])):
                e = entry_from_api(it)
                with st.container(border=True):
                    st.markdown(U.med_title(e, it.get("entpName", "")) + f"<div class='muted'>{U.esc(short(it['efcyQesitm'], 100))}</div>", unsafe_allow_html=True)
                    U.entry_details(e, "e약은요 상세 보기", key=f"apid_{v}_{i}")
                    c1, c2 = st.columns(2)
                    if c1.button("복약 등록", type="primary", key=f"api_add_{v}_{i}", use_container_width=True):
                        save_cache_items({it["itemSeq"] or it["itemName"]: {"link": None, "api": it}})
                        add_med(e, e["default_times"], 30, "e약은요 검색으로 등록")
                        ss.flash_ok, ss.form_ver = f"{e['name']} 등록 완료(e약은요 정보 포함).", v + 1
                        st.rerun()
                    if c2.button("DB에만 저장", key=f"api_save_{v}_{i}", use_container_width=True):
                        saved = save_cache_items({it["itemSeq"] or it["itemName"]: {"link": None, "api": it}})
                        ss.flash_ok = f"{e['name']} 저장 완료" + ("(drugs_cache.json)" if saved else "(세션 메모리)")
                        st.rerun()
        with t_man:
            c1, c2 = st.columns(2)
            name = c1.text_input("약품명", key=f"nm_{v}")
            cat = c2.selectbox("분류", CATEGORIES, key=f"cg_{v}")
            ing = st.text_input("유효성분(쉼표 구분)", key=f"ing_{v}", placeholder="예: 아세트아미노펜, 카페인무수물")
            tags = st.multiselect("약 계열(성분 기반 자동 제안)", list(TAG_LABELS), default=auto_tags(ing), format_func=TAG_LABELS.get,
                                  key=f"tags_{v}_{zlib.crc32(ing.encode())}")
            c1, c2 = st.columns(2)
            drowsy = c1.checkbox("졸음 유발", value=bool({"antihistamine", "sedative", "antitussive"} & set(tags)), key=f"dr_{v}")
            caffeine = c2.checkbox("카페인 포함", value="카페인" in ing, key=f"cf_{v}")
            good, avoid = tag_foods(tags)
            entry = {"name": name.strip(), "company": "사용자 입력", "category": cat, "ingredients": ing.strip() or "성분 미입력",
                     "effect": "", "usage": "", "atpn_warn": "", "caution": "", "side_effects": "", "deposit": "",
                     "intrc": " ".join(TAG_INTRC[t] for t in tags if t in TAG_INTRC), "drowsy": drowsy, "caffeine": caffeine,
                     "tags": tags, "good_foods": good, "avoid_foods": avoid, "price": CAT_PRICE.get(cat, (3000, 8000)),
                     "default_times": CAT_TIMES.get(cat, ["08:00"]), "source": "사용자 입력", "image": ""}
            register_form(entry, f"man_{v}")
    checks = E.all_checks(ss.meds)
    if checks:
        with st.expander(f"성분 중복·상호작용 {len(checks)}건", icon=":material/warning:"):
            st.markdown("\n\n".join(checks))
    st.subheader("내 복약 리스트")
    for m in list(ss.meds):
        with st.container(border=True):
            st.markdown(U.med_title(m, f"잔여 {remaining(m)}/{m['total']}개"), unsafe_allow_html=True)
            U.slot_controls(m, "med")
            if remaining(m) <= 5:
                st.caption("잔여 5개 이하 — 재처방 일정을 확인하거나 재구매를 준비하세요.")
            with st.expander("복용 시각·상세 설정"):
                new_times = U.time_picker(f"mt_{m['id']}_{m['tver']}", m["times"])
                st.button("복용 시각 저장", key=f"mt_save_{m['id']}_{m['tver']}", type="primary", icon=":material/alarm:",
                          on_click=set_times, args=(m["id"], new_times), disabled=not new_times or new_times == m["times"],
                          use_container_width=True)
                st.caption("10분 전·5분 전 알림, 복용 버튼을 누를 때까지 미복용 알림이 유지돼요.")
                c1, c2 = st.columns(2)
                m["drowsy"] = c1.toggle("졸음 유발", value=m["drowsy"], key=f"drowsy_{m['id']}")
                m["caffeine"] = c2.toggle("카페인 포함", value=m["caffeine"], key=f"caf_{m['id']}")
                for key_, _, lab in DETAIL_FIELDS:
                    if m.get(key_):
                        st.markdown(f"**{lab}** · {m[key_]}")
                c1, c2 = st.columns(2)
                c1.button("최저가 약국", key=f"pp_{m['id']}", on_click=pick_pharm, args=(m["name"],), use_container_width=True)
                if c2.button("약 삭제", key=f"del_{m['id']}", use_container_width=True):
                    ss.meds = [x for x in ss.meds if x["id"] != m["id"]]
                    st.rerun()
    st.caption("잔여량은 복용 체크로 계산한 값이라 실제 수량과 다를 수 있어요.")


def page_ai(alerts):
    U.page_header("AI 건강 상담", "등록 약 성분 · e약은요 정보 · 알레르기를 근거로 답해요")
    U.alert_banner(alerts)
    cfg, reason = E.llm_config()
    st.markdown(U.chips([(f"AI: {ss.settings['provider']} · {cfg['model']}" if cfg else f"규칙 기반 · {reason}", "" if cfg else "warn"),
                         (f"알레르기 {len(ss.allergies)}건 반영", "red" if ss.allergies else "gray")]), unsafe_allow_html=True)
    if ss.allergies:
        U.box(f"등록된 알레르기(<b>{U.esc(', '.join(a['name'] for a in ss.allergies))}</b>)가 있어요. 답변과 관계없이 "
              f"<b>의사·약사·처방병원({U.esc(ss.hospital['name'])})에 반드시 알리고 상담</b>하세요.", "warn")
    if ss.get("pending_q"):
        E.handle_question(ss.pop("pending_q"))
    qv = ss.get("quick_ver", 0)
    qp = st.pills("빠른 질문", list(QUICK_PROMPTS), key=f"wg_quick_{qv}")
    if qp:
        E.handle_question(QUICK_PROMPTS[qp])
        ss.quick_ver = qv + 1
        st.rerun()
    hist = ss.chat_history
    if len(hist) > 7:
        with st.expander(f"이전 대화 {len(hist) - 6}개"):
            st.markdown("\n\n---\n\n".join(m["content"] for m in hist[:-6]))
    for msg in hist[-6:]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("source"):
                st.caption(msg["source"])
    if len(hist) > 1:
        st.button("대화 지우기", icon=":material/delete_sweep:", on_click=lambda: ss.update(chat_history=ss.chat_history[:1]))
    q = st.chat_input("예: 귤 먹어도 돼? / 약 먹고 커피 마셔도 돼?")
    if q:
        E.handle_question(q)
        st.rerun()
    with st.expander("진료 준비 도우미", icon=":material/stethoscope:", expanded=bool(ss.visit_plan)):
        text = st.text_area("증상·궁금한 점", key="visit_text", height=80, placeholder="예: 약을 먹은 뒤 속쓰림이 있고 오후에 졸려요.")
        syms = st.pills("해당 증상", list(SYMPTOMS), selection_mode="multi", key="visit_syms")
        c1, c2 = st.columns(2)
        onset, course = c1.selectbox("시작 시점", ONSETS), c2.selectbox("복용 경과", list(COURSES))
        if st.button("질문 리스트·대본 만들기", type="primary", use_container_width=True):
            chosen = list(dict.fromkeys(list(syms or []) + E.detect_symptoms(text)))
            if chosen or text.strip():
                ss.visit_plan = E.visit_plan(chosen, text, ss.meds, onset, course)
            else:
                st.warning("증상을 입력하거나 선택해 주세요.")
        plan = ss.visit_plan
        if plan:
            if plan["alert"]:
                U.box("호흡곤란, 입술·혀·얼굴 부종, 의식 저하, 심한 흉통이 있으면 즉시 119 또는 응급실로 가세요.", "danger")
            t1, t2, t3 = st.tabs(["질문", "확인·검사", "대본"])
            t1.markdown("\n".join(f"{i}. {x}" for i, x in enumerate(plan["questions"], 1)))
            t2.markdown("\n".join(f"- {x}" for x in plan["checks"]) + "\n\n필요 여부와 진단은 의료진이 결정해요.")
            t3.text_area("그대로 읽거나 화면을 보여주세요", plan["script"], height=200)
            st.download_button("진료 요약 내려받기", E.plan_text(plan), "진료_준비_요약.txt", use_container_width=True)
            st.caption(plan["source"])
    with st.expander("안전·개인정보 안내 · AI 컨텍스트", icon=":material/info:"):
        st.markdown("- 시연용 참고 상담이며 진단·처방이 아니에요. 복용 변경은 의사·약사와 상의하세요.\n"
                    "- 실명·주민번호·연락처·처방전 원문은 입력하지 마세요(주민번호·전화번호 패턴은 자동으로 가려져요).")
        st.code(E.build_context("귤 먹어도 돼?"), language="text")


def page_allergy(alerts):
    U.page_header("알레르기 관리", "등록하면 홈 배너·추천 필터·병원 메모·AI 상담에 바로 반영돼요")
    algs, av = ss.allergies, ss.alg_ver
    conf, db_conf = E.allergy_conflicts(ss.meds), [d for d in CAT if E.allergy_conflicts([d])]
    removed = list(dict.fromkeys(f for m in ss.meds for f in E.filter_foods(m.get("good_foods") or [])[1]))
    U.box(f"<b>등록 {len(algs)}건</b> · 심한 반응 {sum(E.is_severe(a) for a in algs)}건 · 복용 약 충돌 {len(conf)}건" +
          U.chips([(a["name"], "red" if E.is_severe(a) else "warn") for a in algs] or [("등록 없음", "gray")]),
          "danger" if conf else "")
    for a, m, n in conf:
        st.error(f"{a} ↔ {m}: {n} — 복용 전 처방 의료진·약사에게 확인하세요.")

    def on_pick(kind, key):
        sel, names = set(ss.get(key) or []), set(COMMON_ALLERGENS[kind])
        cur = {a["name"] for a in ss.allergies if a["name"] in names}
        rx = ", ".join(ss.get(f"qk_rx_{av}") or []) or "반응 미기재"
        for n in sorted(sel - cur):
            ss.allergies.append({"id": ss.alg_next_id, "name": n, "kind": kind, "reaction": rx,
                                 "severity": ss.get(f"qk_sev_{av}") or "보통", "memo": ""})
            ss.alg_next_id += 1
        ss.allergies = [a for a in ss.allergies if a["name"] not in cur - sel]

    def on_add():
        name = (ss.get(f"aw_nm_{av}") or "").strip()
        if not name or name.lower() in {a["name"].lower() for a in ss.allergies}:
            ss.flash = "이름을 입력해 주세요. 이미 있는 항목은 '내 목록'에서 수정할 수 있어요."
            return
        rx = [*(ss.get(f"aw_rxp_{av}") or []), *([ss[f"aw_rx_{av}"].strip()] if (ss.get(f"aw_rx_{av}") or "").strip() else [])]
        ss.allergies.append({"id": ss.alg_next_id, "name": name, "kind": ss.get(f"aw_kind_{av}") or "기타",
                             "severity": ss.get(f"aw_sev_{av}") or "보통", "reaction": ", ".join(rx) or "반응 미기재",
                             "memo": (ss.get(f"aw_memo_{av}") or "").strip()})
        ss.alg_next_id, ss.alg_ver, ss.flash_ok = ss.alg_next_id + 1, av + 1, f"'{name}' 알레르기를 등록했어요."

    def on_save(a):
        i = a["id"]
        rx = [*(ss.get(f"ed_rx_{i}") or []), *([ss[f"ed_rxt_{i}"].strip()] if (ss.get(f"ed_rxt_{i}") or "").strip() else [])]
        a.update(name=(ss.get(f"ed_nm_{i}") or a["name"]).strip(), reaction=", ".join(rx) or "반응 미기재",
                 severity=ss.get(f"ed_sev_{i}") or "보통", memo=(ss.get(f"ed_memo_{i}") or "").strip())
        ss.alg_ver += 1
        ss.flash_ok = f"'{a['name']}' 수정 내용을 저장했어요."

    def on_delete(aid):
        ss.allergies = [a for a in ss.allergies if a["id"] != aid]
        ss.alg_ver += 1

    t_list, t_pick, t_write, t_memo = st.tabs([f"내 목록 {len(algs)}", "고르기", "직접 적기", "병원 메모"])
    with t_list:
        if not algs:
            st.info("등록된 알레르기가 없어요. '고르기'나 '직접 적기' 탭에서 추가하세요.")
        for a in algs:
            i = a["id"]
            with st.expander(f"[{a['kind']}] {a['name']} · {a.get('severity')}", icon=":material/error:" if E.is_severe(a) else None):
                st.caption(f"반응: {a.get('reaction') or '반응 미기재'}" + (f" · 메모: {a['memo']}" if a.get("memo") else ""))
                st.text_input("이름", a["name"], key=f"ed_nm_{i}")
                cur = [r.strip() for r in (a.get("reaction") or "").split(",")]
                st.pills("반응", REACTIONS, selection_mode="multi", key=f"ed_rx_{i}", default=[r for r in cur if r in REACTIONS])
                st.text_input("기타 반응", ", ".join(r for r in cur if r and r not in REACTIONS and r != "반응 미기재"), key=f"ed_rxt_{i}")
                st.segmented_control("정도", SEVERITIES, key=f"ed_sev_{i}", default=a.get("severity") if a.get("severity") in SEVERITIES else "보통")
                st.text_input("메모", a.get("memo", ""), key=f"ed_memo_{i}")
                c1, c2 = st.columns(2)
                c1.button("저장", type="primary", key=f"ed_save_{i}", on_click=on_save, args=(a,), use_container_width=True)
                c2.button("삭제", key=f"ed_del_{i}", on_click=on_delete, args=(i,), use_container_width=True)
        if db_conf or removed:
            st.markdown(U.chips([(f"DB 약품 주의 표시 {len(db_conf)}종" if db_conf else "", "red"),
                                 (f"음식 추천 제외 {len(removed)}개" if removed else "", "warn")]),
                        unsafe_allow_html=True)
            with st.expander("추천에서 걸러진 항목 보기", icon=":material/filter_alt:"):
                st.markdown("\n".join(f"- {d['name']} — {E.allergy_conflicts([d])[0][2]}" for d in db_conf[:15]) +
                            (f"\n\n**함께 먹으면 좋은 음식에서 제외**: {', '.join(removed)}" if removed else ""))
        st.button("알레르기 기준으로 AI 상담", icon=":material/forum:", use_container_width=True,
                  on_click=ask_ai, args=("내 알레르기 정보와 등록한 약을 비교해서 주의할 점을 알려줘.",))
    with t_pick:
        kind = st.segmented_control("분류", list(COMMON_ALLERGENS), key="alg_group", default="약물") or "약물"
        items = COMMON_ALLERGENS[kind]
        key = f"pk_{kind}_{av}"
        st.pills(f"{kind} 알레르기 (탭하면 등록, 다시 탭하면 해제)", items, selection_mode="multi", key=key, on_change=on_pick,
                 args=(kind, key), default=[a["name"] for a in algs if a["name"] in items])
        with st.container(border=True):
            st.caption("새로 고르는 항목에 함께 저장할 반응·정도 (선택)")
            st.pills("반응", REACTIONS, selection_mode="multi", key=f"qk_rx_{av}")
            st.segmented_control("정도", SEVERITIES, key=f"qk_sev_{av}", default="보통")
    with t_write:
        st.text_input("알레르기 약품·성분·음식", key=f"aw_nm_{av}", placeholder="예: 세프라딘, 망고, 라텍스")
        st.segmented_control("종류", ["약물", "성분", "음식", "기타"], key=f"aw_kind_{av}", default="약물")
        st.segmented_control("정도", SEVERITIES, key=f"aw_sev_{av}", default="보통")
        st.pills("반응·증상", REACTIONS, selection_mode="multi", key=f"aw_rxp_{av}")
        st.text_input("기타 반응", key=f"aw_rx_{av}", placeholder="예: 복용 30분 뒤 눈 주위 부음")
        st.text_input("메모", key=f"aw_memo_{av}", placeholder="예: 어릴 때 응급실 방문")
        st.button("알레르기 등록", type="primary", icon=":material/add:", use_container_width=True, key=f"aw_add_{av}", on_click=on_add)
    with t_memo:
        memo = E.hospital_memo(st.checkbox("복용 약·상호작용 참고사항 포함", value=True, key="memo_meds"))
        st.code(memo, language="text")
        h, digits = ss.hospital, re.sub(r"[^\d+]", "", ss.hospital["phone"])
        c1, c2 = st.columns(2)
        c1.download_button("메모 내려받기", memo, "알레르기_전달_메모.txt", use_container_width=True, icon=":material/download:")
        c2.link_button(f"{h['name']} 전화", f"tel:{digits}", use_container_width=True, icon=":material/call:")
        st.caption("① 복사 아이콘으로 메모를 복사해 접수·문자에 붙여넣기 ② 전화 시 \"처방 전에 알레르기 확인을 부탁드려요\"라고 먼저 말하기 "
                   "③ 처방·조제 때 한 번 더 알리기 · 호흡곤란·입술/얼굴 부종은 즉시 119. 병원 정보는 '내 정보'에서 바꿀 수 있어요.")


def page_camera(alerts):
    U.page_header("약품 촬영 등록", "촬영·업로드·샘플로 약 정보를 확인하고 바로 추가해요")
    U.alert_banner(alerts)
    names = [d["name"] for d in CAT]
    t1, t2, t3 = st.tabs(["촬영", "업로드", "샘플"])
    shot, upload = t1.camera_input("약 포장이나 봉투를 촬영하세요"), t2.file_uploader("사진 업로드", type=["png", "jpg", "jpeg"])
    img = shot or upload
    with t3:
        sample = st.selectbox("샘플 약품", names, key="cam_sample")
        if st.button("샘플 인식", use_container_width=True):
            ss.scan_name, ss.scan_note, ss.scan_ver = sample, "샘플 인식 결과예요.", ss.scan_ver + 1
    if img and st.button("이미지로 인식(시연)", type="primary", use_container_width=True):
        fname = (getattr(img, "name", "") or "").lower().replace(" ", "")
        hit = next((d["name"] for d in CAT if d["name"].split("(")[0].lower().replace(" ", "") in fname), None)
        ss.scan_name, ss.scan_ver = hit or names[zlib.crc32(img.getvalue()) % len(names)], ss.scan_ver + 1
        ss.scan_note = "파일 이름으로 추정한 결과예요." if hit else "실제 판독(OCR) 없이 임의 추정한 결과예요. 맞는 약으로 고쳐 주세요."
    st.caption("현재는 이미지 글자를 판독하지 않는 시연용 인식이에요.")
    if ss.scan_name in names:
        skey = f"wg_scan_{ss.scan_ver}"
        pick = st.selectbox("인식된 약품(다르면 수정)", names, index=names.index(ss.scan_name), key=skey,
                            on_change=lambda: ss.update(scan_name=ss[skey]))
        st.caption(ss.get("scan_note", ""))
        e = get_entry(pick)
        with st.container(border=True):
            st.markdown(U.med_title(e, e.get("company") or ""), unsafe_allow_html=True)
            st.markdown(f"**효능** {short(e['effect'], 120)}  \n**복용법** {short(e['usage'], 100)}  \n**음식·음료** {short(e['intrc'], 120) or '-'}")
            U.entry_details(e)
            register_form(e, f"cam_{zlib.crc32(pick.encode())}")


def page_pharmacy(alerts):
    U.page_header("주변 약국", "재고 · 동일 성분 대체 · 최저가 비교 (샘플 데이터)")
    U.alert_banner(alerts)
    low = [m["name"] for m in ss.meds if remaining(m) <= 5]
    if low:
        U.box("재구매 필요(잔여 5개 이하): " + U.esc(", ".join(low)), "warn")
    reg = [m["name"] for m in ss.meds]
    opts = list(dict.fromkeys(reg + [d["name"] for d in CAT]))
    if ss.pharm_med not in opts:
        ss.pharm_med = opts[0]
    pkey = f"wg_pharm_{ss.pharm_ver}"
    sel = st.selectbox("비교할 약품", opts, index=opts.index(ss.pharm_med), key=pkey, format_func=lambda n: ("★ " if n in reg else "") + n,
                       on_change=lambda: ss.update(pharm_med=ss[pkey]))
    info = next((m for m in ss.meds if m["name"] == sel), None) or get_entry(sel)
    st.caption(f"성분: {info['ingredients']} · 예상 {price_txt(info['price'])}")
    for i, (name, dist, price, phone, stock) in enumerate(E.pharmacy_rows(info)):
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.markdown(f"**{name}** {'· 최저가' if i == 0 else ''}  \n{dist} · 예상 {won(price)} · {stock}")
        c2.link_button("전화", f"tel:{phone.replace('-', '')}", use_container_width=True)
    same, similar = E.substitutes(info)
    with st.expander(f"동일 성분·대체 후보 {len(same) + len(similar)}개", icon=":material/swap_horiz:"):
        st.markdown("\n".join(f"- {'[같은 성분] ' if d in same else ''}{d['name']} — {short(d['ingredients'], 36)} ({price_txt(d['price'])})"
                              + (" ⚠ 알레르기 주의" if E.allergy_conflicts([d]) else "") for d in same + similar) or "후보가 없어요.")
        st.caption("성분이 같아도 함량·제형이 다르고 중복 복용이 될 수 있어요. 대체는 약사에게 확인하세요.")


def page_me(alerts):
    U.page_header("내 정보", "처방 병원 · 리워드 · 데이터")
    U.alert_banner(alerts)
    with st.container(border=True):
        h = ss.hospital
        c1, c2 = st.columns(2)
        h["name"], h["phone"] = c1.text_input("처방 병원", h["name"]), c2.text_input("전화번호", h["phone"])
        h["memo"] = st.text_input("진료 메모", h["memo"])
    with st.container(border=True):
        st.progress(min(ss.points / 500, 1.0), text=f"리워드 {ss.points}P · 500P 모으면 커피 쿠폰 교환(시연)")
        if st.button("커피 쿠폰 교환", use_container_width=True, disabled=ss.points < 500):
            ss.points -= 500
            ss.flash_ok = "시연용 쿠폰 교환 완료 — 실제 쿠폰은 발급되지 않아요."
            st.rerun()
    with st.container(border=True):
        st.caption("데이터는 세션 메모리에만 있고, e약은요 조회 결과만 drugs_cache.json에 저장돼요(개인정보 미포함).")
        if st.button("프로토타입 데이터 초기화", use_container_width=True):
            ss.clear()
            st.rerun()


# =========================================================
# 라우팅
# =========================================================
U.nav()
U.time_panel()
U.show_flash()
ALERTS = compute_alerts()
U.notify(ALERTS)
{"홈": page_home, "복약": page_med, "상담": page_ai, "알레르기": page_allergy, "촬영": page_camera,
 "약국": page_pharmacy, "내 정보": page_me}[ss.page](ALERTS)
st.divider()
st.caption("학습·시연용 프로토타입입니다. 약 복용의 시작·중단·변경과 대체약 선택은 의사·약사와 상의하고, 심각한 증상은 119에 도움을 요청하세요.")

with st.sidebar:
    st.subheader("AI 설정")
    U.bind(st.selectbox, "AI 제공자", "provider", "index", options=list(PROVIDERS))
    pid, envs, models, hint = PROVIDERS[ss.settings["provider"]]
    if pid != "off":
        U.bind(st.selectbox, "모델", f"model_{pid}", "index", options=models + ["직접 입력"])
        if ss.settings[f"model_{pid}"] == "직접 입력":
            U.bind(st.text_input, "모델명", f"custom_{pid}")
        _, origin = resolve_key(envs, ss.settings.get(f"api_key_{pid}", ""))
        limit = config.shared_llm_limit()
        if origin == config.USER:
            st.success("내 API 키로 동작 중 (공용 한도 미적용)")
        elif origin == config.SERVER:
            st.success("공용 AI로 동작 중" + (f" · 이 세션 {ss.llm_shared_calls}/{limit}회" if limit else ""))
        else:
            st.info("공용 키가 설정되지 않았어요. 아래에 내 키를 넣으면 AI 상담을 쓸 수 있어요. 없으면 규칙 기반으로 답해요.")
        with st.expander("내 API 키 사용 (선택)"):
            U.bind(st.text_input, "API 키", f"api_key_{pid}", type="password",
                   help="이 브라우저 탭의 세션 메모리에만 보관돼요. 파일·로그·캐시에 저장하지 않고, 입력칸을 비우면 공용 키로 돌아가요.")
        U.bind(st.checkbox, "실명·주민번호·처방전 원문 없이 익명 정보로 사용합니다.", "consent")
        st.caption(hint)
    st.subheader("e약은요 OpenAPI")
    _, mfds_origin = resolve_key(DRUG_KEY_NAMES, ss.settings.get("api_key_mfds", ""))
    if mfds_origin:
        st.success({config.USER: "내 ServiceKey 사용 중", config.SERVER: "공용(서버) ServiceKey 사용 중"}[mfds_origin])
    else:
        st.info("ServiceKey 없음 → 정적 데이터·캐시·내장 DB로만 조회해요.")
    with st.expander("내 ServiceKey 사용 (선택)"):
        U.bind(st.text_input, "ServiceKey", "api_key_mfds", type="password", help=".env의 MFDS_SERVICE_KEY(서버 설정)가 기본이에요. 이 세션에서만 덮어써요.")
    items = cache_items()
    todo = [n for n in SYNCABLE if f"builtin::{n}" not in items and n not in ss.get("sync_missed", [])]
    st.caption(f"DB {len(CAT)}종 · e약은요 연동 {sum(1 for x in items.values() if x.get('link'))} · 추가 {len(CAT) - len(BUILTIN_DB)}")
    c1, c2 = st.columns(2)
    if c1.button("연결 테스트", use_container_width=True):
        try:
            ss.api_status = f"연결 성공 · 타이레놀 {easy_drug_search('타이레놀', rows=1)['total']}건"
        except DrugApiError as e:
            ss.api_status = f"{e} → 내장 데이터로 동작 중"
    if c2.button("캐시 비우기", use_container_width=True):
        clear_cache()
        ss.api_status = "캐시를 비웠어요."
        st.rerun()
    if st.button(f"내장 약품 동기화 (남은 {len(todo)}종)", use_container_width=True, disabled=not todo):
        bar = st.progress(0.0)
        ok, fail = sync_builtin(todo[:15], lambda p, n: bar.progress(p, text=n))
        ss.setdefault("sync_missed", []).extend(f for f in fail if "(" not in f)
        ss.api_status = f"동기화 {ok}건 성공" + (f" · 실패 {len(fail)}건(예: {fail[0]})" if fail else "")
        st.rerun()
    if ss.get("api_status"):
        st.caption(ss.api_status)
    st.caption("키 미설정·호출 실패 시 내장 데이터로 자동 폴백돼요.")


def ticker():
    """분이 바뀌거나 테스트 자동 복귀 시각이 되면 전체 화면을 새로 그린다."""
    left = expire_left()
    if (left is not None and left <= 0) or app_now().strftime("%Y%m%d%H%M") != ss.rendered_minute:
        st.rerun()


if ss.settings["live"]:
    st.fragment(ticker, run_every=2 if ss.sim_on and ss.sim_speed >= 10 else 10)()
