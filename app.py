"""약속! 나만의 주치의 AI 에이전트 v6.0 — 모바일 앱 구조 (메인 라우팅과 화면)
실행: streamlit run app.py  (모듈: data · utils · engine · ui_components · app_shell · scan_page · pharmacy_view)
- 로직(engine·utils·data·dose_log·drug_store·vision_ocr·drug_match)은 v5.0/5.1 그대로다.
- v6: 부팅 로고 → 홈 메뉴 카드(복약·상담·알레르기·약국) → 상세 화면 + '다른 메뉴' 바로가기, 촬영은 복약 안의 하위 화면,
  내 정보·설정은 화면에 떠 있는 톱니바퀴 버튼. 색은 ui_components.CSS 하나로 고정(분홍 테마 제거, v6.1.2).
주의: 내장 의약품·약국 정보와 AI 응답은 시연용 참고 정보이며 진단·처방을 대신하지 않습니다."""
import json
import re
import zlib

import streamlit as st

st.set_page_config(page_title="약쏙 · 나만의 주치의", page_icon="assets/logo_sm.png", layout="centered", initial_sidebar_state="collapsed")

import engine as E  # noqa: E402
import ui_components as U  # noqa: E402
import scan_page  # noqa: E402
import app_shell as S  # noqa: E402
import pharmacy_view  # noqa: E402
from data import (BUILTIN_DB, CATEGORIES, CAT_PRICE, CAT_TIMES, COMMON_ALLERGENS, COURSES, DETAIL_FIELDS, DRUG_KEY_NAMES,  # noqa: E402
                  FOOD_QUICK, ONSETS, PROVIDERS, QUICK_PROMPTS, REACTIONS, SEVERITIES, SYMPTOMS, SYNCABLE, TAG_INTRC, TAG_LABELS, VERDICT)
from utils import (DrugApiError, add_med, ask_ai, auto_tags, cache_items, catalog, check_sim_expire, clear_cache,  # noqa: E402
                   compute_alerts, drug_api_key, easy_drug_search, ensure_daily_reset, entry_from_api, expire_left, get_entry, init_state,
                   make_med, pick_pharm, remaining, resolve_key, save_cache_items, set_times, short, ss,
                   sync_builtin, sync_done_from_log, tag_foods, today_stats, app_now)
import config  # noqa: E402
import family_profiles as FP  # noqa: E402  (가족 프로필: 기본 '익명' 1명, v6.1.2)
import gps  # noqa: E402  (v6.1.2: 최초 진입 GPS 팝업 · 현재 위치)
import friends as FRI  # noqa: E402  (v6.0.8: 닉네임으로 구성원 추가 · 가족 복약 현황)
import watch_view  # noqa: E402  (v6.0.9: 홈 건강 상태 카드·워치 설정)
from drug_store import NEW_TARGET, SRC_LABEL, collect_new_drugs, hybrid_search, load_static  # noqa: E402

init_state()
FP.init()  # 가족 프로필 저장소 준비(1번이 기존 세션 데이터를 물려받음)
gps.init()  # GPS 팝업·위치 상태 준비
FRI.init()  # 추가한 가족 구성원(ss.friends) 준비
ss.settings.setdefault("demo", False)  # v5.0 세션에서 넘어온 경우 대비
if "add_panel_open" not in ss:
    ss.add_panel_open = not bool(ss.meds)
# 세션·테마 설정을 준비한 뒤 CSS를 주입해 최초 진입과 페이지 이동 모두 같은 테마 토큰을 사용한다.
U.inject_css()
S.inject()
for _k, _v in {"group_confirm": None, "family": {"name": "", "relation": "자녀", "notify": False},
               "faq_history": [], "faq_ver": 0, "faq_last": None}.items():
    ss.setdefault(_k, _v)
S.splash(warmup=lambda: (catalog(), load_static()))  # 최초 진입 1회만(세션 상태 booted)
gps.run(ss.get("booted"))  # 로고 뒤 GPS 팝업(1회) + 브라우저 위치 수신
check_sim_expire()
ensure_daily_reset()
ss.rendered_minute = app_now().strftime("%Y%m%d%H%M")
CAT, CAT_BY = catalog()

QUICK_ORDER = ["귤 먹어도 돼?", "자몽·바나나", "우유·커피 간격", "어제 술, 오늘 약", "성분 중복", "알레르기 점검", "음식 궁합", "복용 시간표"]
HOME_TIPS = U.TIPS


def go_page(p):
    """버튼으로 다른 화면 열기. 상단 메뉴 위젯을 새로 그려서 선택 표시도 맞춘다."""
    ss.page = p
    ss.nav_ver += 1


def register_form(entry, kp, checks=True):
    """복용 시간·수량 입력 + 등록 버튼 (DB·직접 입력·촬영 공통). checks=False면 경고는 호출한 쪽이 이미 보여 준 것으로 본다."""
    if checks:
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
# 홈
# =========================================================

# [수정 2·3] 홈 직접 등록 유도 콜백: 상태만 바꾸고 해당 화면으로 이동한다(기존 라우팅 그대로)
def _open_add_med():
    """홈 → 복약 화면의 '약 추가' 펼침 (기존 _add_medicine 폼 재사용)."""
    ss.open_add = True
    ss.add_panel_open = True
    ss.med_tab = FRI.TABS[0]  # 가족 현황 화면에 머물러 있어도 약 추가 폼이 보이게
    go_page("복약")


ALG_FOCUS = {"고르기": '.st-key-algpick button', "직접 적기": 'input[aria-label^="알레르기 약품"]'}  # 탭별로 포커스를 줄 첫 요소


def _open_allergy(tab):
    """알레르기 탭('고르기' · '직접 적기' · '내 목록')으로 즉시 이동하고, 선택 영역(#alg-manage)까지 스크롤한 뒤 첫 입력 요소에 포커스를 준다.
    빈 상태 카드는 알레르기 화면 맨 위에 있고 선택 영역은 아래쪽이라, 이동만 하면 눌러도 변화가 없어 보였다 → 스크롤 목표를 함께 남긴다."""
    ss.alg_tab = tab
    ss.scroll_anchor = {"id": "alg-manage", "focus": ALG_FOCUS.get(tab, "")}  # app_shell.scroll_top이 한 번만 소비
    go_page("알레르기")


def page_home(alerts):
    """[수정 2·4] 홈: 워치형 건강 상태 → 오늘 복용할 약 → 빠른 실행(AI 상담·약품 인식) → 음식 판정.
    복용 중인 약·알레르기 등록은 홈에 두지 않고 각 탭(복약·알레르기)에서 설정한다."""
    meds = ss.meds
    done, total = today_stats()
    S.home_head(f"{app_now():%m월 %d일 %H:%M}{' (테스트 시각)' if ss.sim_on else ''}")
    U.status_card(f"{app_now():%m월 %d일}")  # v6.0.9: 워치 연동 카드(연결 유무·체온·심박수·활동량)
    U.today_dose_card()
    S.home_cards()
    notes = E.all_checks(meds) + [f"🟠 **{m['name']}**은(는) 졸음을 유발할 수 있어 운전·기계 조작 전 주의하세요." for m in meds if m.get("drowsy")]
    # [수정 2] 등록한 알레르기와 맞는 복용 약을 '복용 주의'에 함께 표시 (졸음·성분 점검은 그대로, 해당 약이 없거나 오류면 아무것도 더하지 않음)
    try:
        alg_notes = [f"🔴 **{m}** · {a} 알레르기 주의" for a, m, n in E.allergy_conflicts(meds)]  # v6.1.3: 한 줄로 보이도록 짧게(상세는 알레르기 탭)
    except Exception:
        alg_notes = []
    notes = alg_notes + [n for n in notes if n not in alg_notes]
    if notes:
        with st.expander(f"복용 주의 {len(notes)}건", icon=":material/warning:"):
            for n in notes:  # 알레르기 안내는 한 줄(말줄임)로, 나머지는 기존 마크다운 그대로
                if n in alg_notes:
                    st.markdown(f"<div class='one-line'>{U.rich(n)}</div>", unsafe_allow_html=True)
                else:
                    st.markdown(n)
    U.section("이 음식 먹어도 될까?", "음식을 누르면 등록 약 기준으로 바로 판정해요")
    food = st.pills("음식 선택", list(FOOD_QUICK), key="home_food", label_visibility="collapsed")
    if food:
        U.verdict_card(E.analyze_food(FOOD_QUICK[food], meds))
        st.button(f"'{food}' 자세히 상담하기", icon=":material/forum:", on_click=ask_ai, args=(f"{food} 먹어도 돼?",))
    with st.expander("함께 먹으면 좋은 음식 · 피할 음식", icon=":material/eco:"):
        U.food_cards(meds or [get_entry("타이레놀정500mg")])


# =========================================================
# 복약
# =========================================================
def _add_medicine():
    v = ss.form_ver
    if ss.pop("open_add", False):
        ss.add_panel_open = True

    def toggle_add_panel():
        ss.add_panel_open = not ss.add_panel_open

    st.button(
        "약 추가",
        key="toggle_add_panel",
        icon=":material/add_circle:",
        on_click=toggle_add_panel,
        width="stretch",
    )

    if ss.add_panel_open:
        with st.container(border=True):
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
                           ("" if drug_api_key() else " · ServiceKey가 없어 API는 쉬는 중(내장 DB로 자동 폴백)"))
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
                # [수정 4] 기존 DB(내장·정적·캐시)와 겹치지 않는 신규 약 38개를 e약은요에서 모아 사진(itemImage)과 함께 보여 준다
                if st.button(f"신규 약 {NEW_TARGET}개 수집 (기존 DB 중복 제외)", icon=":material/download:", key=f"api_collect_{v}",
                             use_container_width=True, disabled=not drug_api_key(),
                             help="e약은요 목록을 페이지 순서로 읽으며, 이미 있는 약은 건너뛰고 새 약만 모아요."):
                    try:
                        r = collect_new_drugs(NEW_TARGET)
                        ss.api_results = {"items": r["items"], "total": len(r["items"]), "source": "api" if r["items"] else "none",
                                          "note": r["note"] + " 결과는 로컬 캐시에 저장됐어요."}
                    except DrugApiError as e:
                        ss.api_results = None
                        st.warning(f"{e} 잠시 뒤 다시 시도해 주세요.")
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
                drowsy = bool({"antihistamine", "sedative", "antitussive"} & set(tags))
                caffeine = "카페인" in ing
                good, avoid = tag_foods(tags)
                entry = {"name": name.strip(), "company": "사용자 입력", "category": cat, "ingredients": ing.strip() or "성분 미입력",
                         "effect": "", "usage": "", "atpn_warn": "", "caution": "", "side_effects": "", "deposit": "",
                         "intrc": " ".join(TAG_INTRC[t] for t in tags if t in TAG_INTRC), "drowsy": drowsy, "caffeine": caffeine,
                         "tags": tags, "good_foods": good, "avoid_foods": avoid, "price": CAT_PRICE.get(cat, (3000, 8000)),
                         "default_times": CAT_TIMES.get(cat, ["08:00"]), "source": "사용자 입력", "image": ""}
                if name.strip():
                    U.drowsy_notice(entry)
                register_form(entry, f"man_{v}")


def _med_list():
    """약별 관리 카드(복용 시각 변경·상세·삭제). 복용 체크는 위 타임라인 한 곳에서 한다."""
    U.section("내 약 관리", "복용 시각 변경 · 상세 정보 · 삭제")
    for m in list(ss.meds):
        left = remaining(m)
        with st.container(key=f"card_med_{m['id']}"):
            # [수정 1] 각 약품 항목 오른쪽의 [재구매] 버튼
            c1, c2 = st.columns([3.2, 1.2], vertical_alignment="center")
            with c1:
                # [수정 3] 잔여 5알 이하일 때만 '재구매 필요' 배지 표시 (6알 이상이면 숨김)
                # [v6.2.1] 배지를 같은 줄(한 칩 행)에 함께 그린다. 별도 markdown으로 내보내면 한 줄 아래로 떨어진다.
                restock = [("재구매 필요", "todo")] if left <= 5 else []
                st.markdown(U.med_title(m, "· " + " / ".join(m["times"]), extra_items=restock), unsafe_allow_html=True)
            # [수정 3] [재구매] 버튼은 재고와 관계없이 항상 노출 (클릭 시 최저가·재고 파악으로 이동)
            # [수정 1] 재구매 클릭 → 약품명을 넘기고 '최저가 · 재고 파악'(약국) 화면으로 즉시 이동
            #   utils.pick_pharm(name): ss.pharm_med = 약품명 → ss.pharm_ver 증가(선택 상자 새로 그림) → go_to("약국")
            c2.button("재구매", key=f"restock_{m['id']}", icon=":material/shopping_cart:", type="secondary",
                      on_click=pick_pharm, args=(m["name"],), use_container_width=True)
            st.progress(left / m["total"] if m["total"] else 0.0, text=f"잔여 {left}/{m['total']}알")
            with st.expander("복용 시각·상세 설정"):
                new_times = U.time_picker(f"mt_{m['id']}_{m['tver']}", m["times"])
                st.button("복용 시각 저장", key=f"mt_save_{m['id']}_{m['tver']}", type="primary", icon=":material/alarm:",
                          on_click=set_times, args=(m["id"], new_times), disabled=not new_times or new_times == m["times"],
                          use_container_width=True)
                st.caption("10분 전·5분 전 알림, 복용 버튼을 누를 때까지 미복용 알림이 유지돼요.")
                U.drowsy_notice(m)  # v6: 졸음은 약품 정보 기반 안내(수정 불가), '카페인 포함' 설정은 제거
                for key_, _, lab in DETAIL_FIELDS:
                    if m.get(key_):
                        st.markdown(f"**{lab}** · {m[key_]}")
                c1, c2 = st.columns(2)
                c1.button("최저가 약국", key=f"pp_{m['id']}", on_click=pick_pharm, args=(m["name"],), use_container_width=True)
                if c2.button("약 삭제", key=f"del_{m['id']}", use_container_width=True):
                    ss.meds = [x for x in ss.meds if x["id"] != m["id"]]
                    st.rerun()
    st.caption("잔여량은 복용 체크로 계산한 값이라 실제 수량과 다를 수 있어요.")


def page_med(alerts):
    done, total = today_stats()
    U.page_header("복약 관리", f"{FP.label()} · 오늘 {done}/{total}회 복용 · 시간대별로 체크하세요")  # 활성 가족 구성원 표시
    # v6.0.8: 복약 탭 하위 메뉴 [내 복약 | 가족 복약 현황]. st.tabs는 재실행 때 첫 탭으로 돌아가므로 알레르기 화면처럼 세션에 저장하는 분할 버튼을 쓴다.
    tab = st.segmented_control("복약 화면 선택", FRI.TABS, key=f"wg_med_tab_{ss.nav_ver}", default=ss.get("med_tab", FRI.TABS[0]),
                               label_visibility="collapsed",
                               on_change=lambda: ss.update(med_tab=ss.get(f"wg_med_tab_{ss.nav_ver}") or ss.get("med_tab", FRI.TABS[0])))
    tab = tab or ss.get("med_tab", FRI.TABS[0])
    if tab == FRI.TABS[1]:
        FRI.render()
        return
    if not ss.meds:
        # [수정 2] 복용 중인 약 빈 상태 — 등록 유도(홈이 아니라 이 탭에서 설정)
        with st.container(key="card_med_empty"):
            st.markdown("<div class='card-title'>복용 중인 약을 고르거나 촬영으로 추가해주세요</div>"
                        "<div class='muted'>등록하면 오늘 복용 알림과 음식·성분 판정에 바로 반영돼요.</div>", unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            c1.button("약 목록/검색에서 고르기", key="med_empty_pick", icon=":material/manage_search:",
                      on_click=_open_add_med, use_container_width=True)
            c2.button("촬영으로 추가하기", key="med_empty_cam", icon=":material/photo_camera:",
                      on_click=go_page, args=("촬영",), use_container_width=True)
    checks = E.all_checks(ss.meds)
    if checks:
        U.card("".join(f"<div>{U.rich(c)}</div>" for c in checks), "danger" if any(c.startswith("🔴") for c in checks) else "warn",
               f"성분 중복·상호작용 {len(checks)}건")
    if ss.meds:
        U.section("오늘의 복약 타임라인")
        U.timeline(ss.meds)
        _med_list()
    U.section("약 추가하기")
    st.button("카메라로 약 추가하기", key="cam_link", type="tertiary", icon=":material/photo_camera:", on_click=go_page, args=("촬영",))
    st.caption("약 봉투·포장을 찍거나 사진을 올리면 기존 판독 기능으로 약을 찾아 등록해요.")
    _add_medicine()


# =========================================================
# 상담: 질문 칩 → 구조화 답변 카드
# =========================================================
LV_BADGE = {3: ("🔴 주의 필요", "danger"), 2: ("🟠 간격·양 조절", "todo"), 1: ("🟢 괜찮아요", "done"), 0: ("🟢 괜찮아요", "done")}


def build_report(q):
    """질문 시점의 등록 약·알레르기로 '핵심 요약 → 성분 중복 → 음식·음주 → 권장 행동' 근거를 만든다(엔진 함수만 사용)."""
    q, _ = E.mask_pii(q)
    meds = ss.meds
    checks, foods, conf = E.all_checks(meds), E.food_results(q.lower(), meds), E.allergy_conflicts(meds)
    level = max([3 if c.startswith("🔴") else 2 for c in checks] + [r["level"] for r in foods] + [3 if conf else 0, 1 if meds else 0])
    if foods:
        summary = " / ".join(f"{r['emoji']} {r['label']}: {VERDICT[min(r['level'], 3)]}" for r in foods)
    elif conf:
        summary = f"등록 약 중 알레르기와 겹치는 항목 {len(conf)}건 — 복용 전 의료진 확인이 필요해요."
    elif checks:
        summary = f"등록 약 {len(meds)}종에서 확인할 조합 {len(checks)}건이 있어요."
    else:
        summary = "등록 약 기준으로 겹치는 성분이나 주의 조합은 발견되지 않았어요."
    actions = [t for r in foods for t in r["tips"][:2]]
    if any(c.startswith("🔴") for c in checks):
        actions.append("성분이 겹치는 약은 함께 먹지 말고, 어느 약을 먹을지 약사에게 먼저 확인하세요.")
    if ss.allergies:
        actions.append(f"처방·조제 전 의료진({ss.hospital['name']})·약사에게 알레르기({', '.join(a['name'] for a in ss.allergies)})를 먼저 알리세요.")
    drowsy = [m["name"] for m in meds if m.get("drowsy")]
    if drowsy and (E.ALCOHOL_RE.search(q) or "운전" in q or any(r["key"] == "alcohol" for r in foods)):
        actions.append(f"졸음 유발 약({', '.join(drowsy)})은 음주·운전과 겹치지 않게 하세요.")
    actions.append("복용 중단·변경·간격 조정은 의사·약사와 상의하세요. 호흡곤란·얼굴 부종은 즉시 119.")
    return {"level": level, "summary": summary, "checks": checks, "conf": [f"**{a}** ↔ **{m}**: {n}" for a, m, n in conf],
            "foods": [{"head": f"{r['emoji']} {r['label']} — {r['verdict']}", "lines": r["lines"][:3], "allergy": bool(r["allergy"])} for r in foods],
            "alcohol": bool(E.ALCOHOL_RE.search(q)), "actions": list(dict.fromkeys(actions))}


def ask(q):
    """직접 입력한 질문: 기존처럼 ss.chat_history에 계속 쌓인다(이전 대화가 AI 문맥으로도 쓰임)."""
    E.handle_question(q)
    if ss.chat_history and ss.chat_history[-1]["role"] == "assistant" and q.strip():
        ss.chat_history[-1]["report"] = build_report(q)


def ask_faq(q):
    """자주 묻는 질문: 매번 독립 질문. 같은 E.handle_question을 쓰되 잠시 인사말만 남긴 빈 대화로 실행하고,
    결과 한 쌍(질문·답변)만 ss.faq_history에 덮어쓴다. 직접 상담 기록(ss.chat_history)은 건드리지 않는다."""
    saved = ss.chat_history
    ss.chat_history = saved[:1]
    try:
        E.handle_question(q)
        pair = ss.chat_history[1:]
    finally:
        ss.chat_history = saved
    if pair and pair[-1]["role"] == "assistant":
        pair[-1]["report"] = build_report(q)
    ss.faq_history = pair


def close_faq():
    ss.faq_history, ss.faq_last = [], None
    ss.faq_ver += 1  # 칩 선택 표시도 새 위젯으로 초기화


def msg_mode(msg):
    """응답이 어느 경로로 만들어졌는지: 'llm'(실제 LLM) / 'rule'(규칙 기반 폴백). 예전 기록은 출처 문구로 추정한다."""
    return msg.get("mode") or ("rule" if "규칙" in (msg.get("source") or "") else "llm")


def source_chip(msg):
    """응답 출처를 칩으로 표시: LLM = 기본색, 규칙 기반 폴백 = 주의색(이유 포함)."""
    if msg.get("source"):
        st.markdown(U.chips([(msg["source"], "" if msg_mode(msg) == "llm" else "warn")]), unsafe_allow_html=True)


def _report_body(i, rep, kp):
    """앱의 규칙 기반 점검 카드(성분 중복·음식 상호작용·권장 행동). LLM 답변과는 별개의 참고 자료다."""
    label, kind = LV_BADGE[min(rep["level"], 3)]
    with st.container(key=f"{kp}{i}"):
        st.markdown(f"<div class='row'><span class='card-title' style='margin:0'>핵심 요약</span>{U.badge(label, kind)}</div>"
                    f"<div style='margin:6px 0 10px;font-size:1.02rem;color:var(--ink)'>{U.esc(rep['summary'])}</div>", unsafe_allow_html=True)
        if rep["conf"]:
            U.card("".join(f"<div>{U.rich(c)}</div>" for c in rep["conf"]), "danger", "알레르기 충돌")
        st.markdown("**① 성분 중복 분석**")  # v6: 좁은 화면에 맞춰 세로로 쌓는다
        st.markdown("\n\n".join(rep["checks"]) or "🟢 등록 약 사이에 겹치는 성분이 없어요.")
        st.markdown("**② 음식·음주 상호작용**")
        if rep["foods"]:
            for f in rep["foods"]:
                st.markdown(f"**{f['head']}**" + ("  \n🚫 음식 알레르기와 관련돼요 — 섭취하지 마세요." if f["allergy"] else ""))
                st.markdown("\n\n".join(f["lines"]) or "등록 약과 알려진 주의 조합이 없어요.")
        else:
            st.caption("질문에 음식·음주가 없어요. 위 칩의 '귤 먹어도 돼?'·'어제 술, 오늘 약'으로 확인해 보세요.")
        st.markdown("**③ 권장 행동 요령**")
        st.markdown("\n".join(f"- {a}" for a in rep["actions"]))


def report_card(i, msg, latest, kp="card_rep_"):
    """v6.1.2: 답변(LLM 응답 또는 규칙 기반 폴백)을 가장 먼저 보여 주고, 출처 칩 아래에
    '핵심 요약 · 규칙 점검' 을 접힌 상태(expanded=False)로 둔다. 펼치면 점검 카드가 열린다."""
    with st.container(key=f"ans_{kp}{i}"):
        with st.chat_message("assistant"):
            st.markdown(msg["content"])
    source_chip(msg)
    with st.expander("핵심 요약 · 규칙 점검 보기", icon=":material/summarize:", expanded=False):
        _report_body(i, msg["report"], kp)


def page_ai(alerts):
    U.page_header("AI 주치의 상담", "등록 약 성분 · e약은요 정보 · 알레르기를 근거로 답해요")
    cfg, reason, why_kind = E.llm_status()
    st.markdown(U.chips([(f"🤖 LLM 연결됨 · {ss.settings['provider']} · {cfg['model']}" if cfg else f"📋 규칙 기반 · {reason}", "" if cfg else "warn"),
                         (f"등록 약 {len(ss.meds)}종", "blue"),
                         (f"알레르기 {len(ss.allergies)}건 반영", "red" if ss.allergies else "gray")]), unsafe_allow_html=True)
    if why_kind == "consent" and resolve_key(PROVIDERS[ss.settings["provider"]][1], ss.settings.get(f"api_key_{PROVIDERS[ss.settings['provider']][0]}", ""))[0]:
        # API 키는 있는데 개인정보 안내 확인만 남아 규칙 기반으로 답하던 경우: 한 번 눌러 LLM 답변을 켠다(실명·주민번호·전화·이메일은 항상 가려서 보냄)
        st.info("API 키가 연결돼 있어요. 개인정보 안내(실명·주민번호·전화·이메일은 가려서 전송)를 확인하면 AI가 직접 답해요.")
        st.button("확인하고 AI 답변 켜기", key="ai_consent_on", icon=":material/smart_toy:", type="primary",
                  on_click=lambda: ss.settings.update(consent=True))
    if ss.get("pending_q"):
        ask(ss.pop("pending_q"))
    labels = [k for k in QUICK_ORDER if k in QUICK_PROMPTS] + [k for k in QUICK_PROMPTS if k not in QUICK_ORDER]
    U.section("자주 묻는 질문", "누를 때마다 새 질문으로 답해요")
    fkey = f"wg_quick_{ss.faq_ver}"
    sel = st.pills("자주 묻는 질문", labels, key=fkey, default=ss.faq_last if ss.faq_last in labels else None,
                   label_visibility="collapsed")
    if sel and sel != ss.faq_last:
        ask_faq(QUICK_PROMPTS[sel])  # 이전 FAQ 대화는 지우고 이번 질문·답변만 남김
    ss.faq_last = sel
    if ss.faq_history:
        with st.chat_message("user"):
            st.markdown(ss.faq_history[0]["content"])
        if ss.faq_history[-1].get("report"):
            report_card(0, ss.faq_history[-1], latest=True, kp="card_faq_")
        else:
            with st.container(key="ans_faq_hist"):
                with st.chat_message("assistant"):
                    st.markdown(ss.faq_history[-1]["content"])
        st.button("이 답변 닫기", key="faq_close", icon=":material/close:", on_click=close_faq, type="tertiary")

    q = st.chat_input("예: 귤 먹어도 돼? / 약 먹고 커피 마셔도 돼?")
    if q:
        ask(q)
        st.rerun()

    hist = ss.chat_history
    U.section("내 상담 기록", "직접 물어본 대화는 이어서 상담할 수 있게 남아 있어요")
    if len(hist) > 7:
        with st.expander(f"이전 대화 {len(hist) - 6}개"):
            st.markdown("\n\n---\n\n".join(m["content"] for m in hist[:-6]))
    start = max(0, len(hist) - 6)
    for i, msg in enumerate(hist[start:], start):
        if msg["role"] == "user":
            with st.chat_message("user"):
                st.markdown(msg["content"])
        elif msg.get("report"):
            report_card(i, msg, latest=i == len(hist) - 1)
        else:
            with st.container(key=f"ans_hist_{i}"):
                with st.chat_message("assistant"):
                    st.markdown(msg["content"])
            source_chip(msg)
    if len(hist) > 1:
        st.button("대화 지우기", icon=":material/delete_sweep:", on_click=lambda: ss.update(chat_history=ss.chat_history[:1]))

    # [수정 5] expanded를 visit_plan(상태)에 묶으면 AI 질문 뒤 다시 그릴 때마다 열린다 → False로 고정, 열고 닫기는 사용자가 직접
    with st.expander("진료 준비 도우미", icon=":material/stethoscope:", expanded=False):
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


# =========================================================
# 알레르기
# =========================================================
FOOD_WATCH = [("alcohol", "음주"), ("coffee", "카페인(커피)"), ("grapefruit", "자몽")]


def page_allergy(alerts):
    U.page_header("알레르기 · 복용 안전", f"{FP.label()} · 등록하면 추천 필터·병원 메모·AI 상담에 바로 반영돼요")
    if not ss.allergies:
        # [수정 3] 알레르기 빈 상태 — 십자(+) 아이콘 없이 체크리스트·연필 아이콘의 텍스트 버튼
        with st.container(key="card_alg_empty"):
            st.markdown("<div class='card-title'>등록된 알레르기가 없어요</div>"
                        "<div class='muted'>고르거나 직접 적어 두면 음식·약 추천과 AI 상담에 반영돼요.</div>", unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            c1.button("알레르기 고르기", key="alg_empty_pick", icon=":material/checklist:",
                      on_click=_open_allergy, args=("고르기",), use_container_width=True)
            c2.button("직접 적기", key="alg_empty_type", icon=":material/edit_note:",
                      on_click=_open_allergy, args=("직접 적기",), use_container_width=True)
    algs, av = ss.allergies, ss.alg_ver
    conf, db_conf = E.allergy_conflicts(ss.meds), [d for d in CAT if E.allergy_conflicts([d])]
    removed = list(dict.fromkeys(f for m in ss.meds for f in E.filter_foods(m.get("good_foods") or [])[1]))
    checks = E.all_checks(ss.meds)

    # ① 등록된 알레르기 태그
    with st.container(key="card_alg_tags"):
        st.markdown("<div class='card-title'>등록된 알레르기</div>" +
                    U.chips([(f"{a['name']} · {a.get('severity')}", "red" if E.is_severe(a) else "warn") for a in algs] or [("등록 없음", "gray")]),
                    unsafe_allow_html=True)
        U.kpis([(len(algs), "등록"), (sum(E.is_severe(a) for a in algs), "심한 반응"), (len(conf), "복용 약 충돌"), (len(db_conf), "DB 주의 약품")])

    # ② 동일 성분 중복 · 알레르기 충돌 (빨간 강조)
    U.section("동일 성분 중복 · 알레르기 충돌", "빨간 카드는 복용 전 반드시 확인하세요")
    red = [c for c in checks if c.startswith("🔴")]
    if not (conf or red):
        U.card("등록 약 사이에 겹치는 성분이나 알레르기 충돌이 없어요.", "ok")
    for a, m, n in conf:
        U.card(f"<b>{U.esc(a)} ↔ {U.esc(m)}</b><div>{U.esc(n)}</div><div class='muted'>복용 전 처방 의료진·약사에게 확인하세요.</div>",
               "danger", "알레르기 충돌")
    for c in red:
        U.card(U.rich(c.lstrip("🔴 ")), "danger", "동일 성분 중복")
    other = [c for c in checks if not c.startswith("🔴")]
    if other:
        with st.expander(f"함께 복용 시 주의 {len(other)}건", icon=":material/warning:"):
            st.markdown("\n\n".join(other))

    # ③ 음식·음료 주의
    U.section("음식·음료 주의", "등록 약 기준 판정")
    for key, title in FOOD_WATCH:
        U.food_caution_card(E.analyze_food(key, ss.meds), title)

    # ④ 관리 탭 (v5.0 기능 그대로)
    st.markdown("<div id='alg-manage' class='scroll-anchor'></div>", unsafe_allow_html=True)  # '고르기' 버튼이 스크롤해 오는 위치
    U.section("알레르기 관리")

    def on_pick(kind, key):  # v5 pills 방식 콜백(현재 고르기는 toggle_alg 사용, 호환을 위해 보존)
        sel, names = set(ss.get(key) or []), set(COMMON_ALLERGENS[kind])
        cur = {a["name"] for a in ss.allergies if a["name"] in names}
        rx = ", ".join(ss.get(f"qk_rx_{av}") or []) or "반응 미기재"
        for n in sorted(sel - cur):
            ss.allergies.append({"id": ss.alg_next_id, "name": n, "kind": kind, "reaction": rx,
                                 "severity": ss.get(f"qk_sev_{av}") or "보통", "memo": ""})
            ss.alg_next_id += 1
        ss.allergies = [a for a in ss.allergies if a["name"] not in cur - sel]

    def toggle_alg(kind, name):
        """고르기 버튼: 저장된 목록(ss.allergies)에 있으면 해제, 없으면 등록. 화면 표시는 항상 이 목록에서 다시 계산한다."""
        if any(a["name"] == name for a in ss.allergies):
            ss.allergies = [a for a in ss.allergies if a["name"] != name]
            ss.flash_ok = f"'{name}' 알레르기를 해제했어요."
            return
        # 새 항목은 공통 임시 위젯값을 물려받지 않고 독립적인 빈 증상 상태로 시작한다.
        ss.allergies.append({"id": ss.alg_next_id, "name": name, "kind": kind,
                             "reaction": "반응 미기재", "severity": "보통", "memo": ""})
        ss.alg_next_id += 1
        ss.flash_ok = f"'{name}' 알레르기를 등록했어요."

    def toggle_alg_editor(aid):
        key = f"alg_editor_open_{aid}"
        ss[key] = not ss.get(key, False)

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

    def akey(prefix, a):
        """[수정 1] 알레르기 위젯 key = 접두어 + 프로필 + 알레르기 id + 버전.
        항목마다 key가 달라서 한 알레르기의 증상·정도·메모가 다른 알레르기와 섞이거나 같이 선택되지 않는다."""
        return f"{prefix}_{ss.get('active_profile', '1')}_{a['id']}_{av}"

    def on_save(a):
        # [수정 1] 이 알레르기(a)의 위젯 값만 읽어 이 항목의 reaction·severity·memo에만 저장한다
        rx = [*(ss.get(akey("ed_rx", a)) or []), *([ss[akey("ed_rxt", a)].strip()] if (ss.get(akey("ed_rxt", a)) or "").strip() else [])]
        a.update(name=(ss.get(akey("ed_nm", a)) or a["name"]).strip(), reaction=", ".join(rx) or "반응 미기재",
                 severity=ss.get(akey("ed_sev", a)) or "보통", memo=(ss.get(akey("ed_memo", a)) or "").strip())
        ss.alg_ver += 1
        ss.flash_ok = f"'{a['name']}' 증상을 저장했어요."

    def on_delete(aid):
        ss.allergies = [a for a in ss.allergies if a["id"] != aid]
        ss.alg_ver += 1

    def alg_editor(a):
        """[수정 1] 알레르기 1건의 증상(복수 선택+기타)·정도·메모 입력과 저장/삭제. '고르기'·'내 목록' 탭이 함께 쓴다."""
        cur = [r.strip() for r in (a.get("reaction") or "").split(",")]
        st.caption(f"저장된 증상: {a.get('reaction') or '반응 미기재'}" + (f" · 메모: {a['memo']}" if a.get("memo") else ""))
        st.text_input("이름", a["name"], key=akey("ed_nm", a))
        st.pills("증상", REACTIONS, selection_mode="multi", key=akey("ed_rx", a), default=[r for r in cur if r in REACTIONS])
        st.text_input("기타 증상", ", ".join(r for r in cur if r and r not in REACTIONS and r != "반응 미기재"), key=akey("ed_rxt", a))
        st.segmented_control("정도", SEVERITIES, key=akey("ed_sev", a), default=a.get("severity") if a.get("severity") in SEVERITIES else "보통")
        st.text_input("메모", a.get("memo", ""), key=akey("ed_memo", a))
        c1, c2 = st.columns(2)
        c1.button("이 알레르기 증상 저장", type="primary", key=akey("ed_save", a), on_click=on_save, args=(a,), use_container_width=True)
        c2.button("삭제", key=akey("ed_del", a), on_click=on_delete, args=(a["id"],), use_container_width=True)

    # v6: st.tabs는 버튼을 누를 때마다(재실행) 첫 탭으로 돌아갈 수 있어, 고른 탭을 세션에 저장하는 분할 버튼으로 바꿨다.
    ALG_TABS = ["고르기", "내 목록", "직접 적기", "병원 메모"]
    tab = st.segmented_control("알레르기 관리 메뉴", ALG_TABS, key=f"wg_alg_tab_{ss.nav_ver}", default=ss.get("alg_tab", "고르기"),
                               label_visibility="collapsed", format_func=lambda t: f"{t} {len(algs)}" if t == "내 목록" else t,
                               on_change=lambda: ss.update(alg_tab=ss.get(f"wg_alg_tab_{ss.nav_ver}") or ss.get("alg_tab", "고르기")))
    tab = tab or ss.get("alg_tab", "고르기")
    if tab == "내 목록":
        if not algs:
            st.info("등록된 알레르기가 없어요. '고르기'나 '직접 적기' 탭에서 추가하세요.")
        for a in algs:
            with st.expander(f"[{a['kind']}] {a['name']} · {a.get('severity')}", icon=":material/error:" if E.is_severe(a) else None):
                alg_editor(a)  # [수정 1] 알레르기마다 독립된 증상 입력·저장
        if db_conf or removed:
            with st.expander("추천에서 걸러진 항목 보기", icon=":material/filter_alt:"):
                st.markdown("\n".join(f"- {d['name']} — {E.allergy_conflicts([d])[0][2]}" for d in db_conf[:15]) +
                            (f"\n\n**함께 먹으면 좋은 음식에서 제외**: {', '.join(removed)}" if removed else ""))
        st.button("알레르기 기준으로 AI 상담", icon=":material/forum:", use_container_width=True,
                  on_click=ask_ai, args=("내 알레르기 정보와 등록한 약을 비교해서 주의할 점을 알려줘.",))
    if tab == "고르기":
        kind = st.segmented_control("분류", list(COMMON_ALLERGENS), key="alg_group", default="약물") or "약물"
        items, ki = COMMON_ALLERGENS[kind], list(COMMON_ALLERGENS).index(kind)
        saved = {a["name"] for a in ss.allergies}
        st.markdown(f"**{kind} 알레르기** · 탭하면 등록, 다시 탭하면 해제 · 선택 {sum(n in saved for n in items)}개")
        with st.container(key="algpick"):
            for idx, name in enumerate(items):
                on = name in saved
                st.button(name, key=f"algbtn_{'on' if on else 'off'}_{ki}_{idx}", icon=":material/check_circle:" if on else None,
                          on_click=toggle_alg, args=(kind, name))
        # [수정 1] 예전에는 반응·정도 선택 하나가 새로 고르는 모든 항목에 똑같이 저장됐다 → 고른 항목마다 따로 입력·저장
        picked = [a for a in ss.allergies if a["name"] in items]
        if picked:
            st.markdown("**선택한 알레르기별 증상** · 항목마다 따로 입력하고 저장해요")
            for a in picked:
                aid = a["id"]
                open_key = f"alg_editor_open_{aid}"
                if open_key not in ss:
                    ss[open_key] = True

                st.button(
                    f"{a['name']} · {a.get('reaction') or '증상 미기재'}",
                    key=f"alg_editor_toggle_{aid}",
                    icon=":material/edit_note:",
                    on_click=toggle_alg_editor,
                    args=(aid,),
                    width="stretch",
                )

                if ss[open_key]:
                    with st.container(border=True):
                        alg_editor(a)
        else:
            st.caption("위에서 알레르기를 고르면 항목별 증상 입력란이 나타나요.")
    if tab == "직접 적기":
        st.text_input("알레르기 약품·성분·음식", key=f"aw_nm_{av}", placeholder="예: 세프라딘, 망고, 라텍스")
        st.segmented_control("종류", ["약물", "성분", "음식", "기타"], key=f"aw_kind_{av}", default="약물")
        st.segmented_control("정도", SEVERITIES, key=f"aw_sev_{av}", default="보통")
        st.pills("반응·증상", REACTIONS, selection_mode="multi", key=f"aw_rxp_{av}")
        st.text_input("기타 반응", key=f"aw_rx_{av}", placeholder="예: 복용 30분 뒤 눈 주위 부음")
        st.text_input("메모", key=f"aw_memo_{av}", placeholder="예: 어릴 때 응급실 방문")
        st.button("알레르기 등록", type="primary", icon=":material/add:", use_container_width=True, key=f"aw_add_{av}", on_click=on_add)
    if tab == "병원 메모":
        memo = E.hospital_memo(st.checkbox("복용 약·상호작용 참고사항 포함", value=True, key="memo_meds"))
        st.code(memo, language="text")
        h, digits = ss.hospital, re.sub(r"[^\d+]", "", ss.hospital["phone"])
        c1, c2 = st.columns(2)
        c1.download_button("메모 내려받기", memo, "알레르기_전달_메모.txt", use_container_width=True, icon=":material/download:")
        c2.link_button(f"{h['name']} 전화", f"tel:{digits}", use_container_width=True, icon=":material/call:")
        st.caption("① 복사 아이콘으로 메모를 복사해 접수·문자에 붙여넣기 ② 전화 시 \"처방 전에 알레르기 확인을 부탁드려요\"라고 먼저 말하기 "
                   "③ 처방·조제 때 한 번 더 알리기 · 호흡곤란·입술/얼굴 부종은 즉시 119. 병원 정보는 '내 정보'에서 바꿀 수 있어요.")


# =========================================================
# 내 정보 (+ 개발자 · API 설정)
# =========================================================
BACKUP_KEYS = ("meds", "allergies", "dose_log", "hospital", "points", "alg_next_id", "family", "friends", "friend_next_id")


def _backup_json():
    return json.dumps({"version": "5.1", "saved_at": f"{app_now():%Y-%m-%d %H:%M}", **{k: ss.get(k) for k in BACKUP_KEYS}},
                      ensure_ascii=False, indent=2, default=str)


def _restore(raw):
    data = json.loads(raw)
    if not isinstance(data.get("meds"), list):
        raise ValueError("백업 파일 형식이 아니에요.")
    for k in BACKUP_KEYS:
        if k in data and data[k] is not None:  # 예전 백업에 없던 키(friends 등)는 그대로 둔다
            ss[k] = data[k]
    for m in ss.meds:
        m["price"] = tuple(m.get("price") or (3000, 8000))
        m.setdefault("tver", 0)
    sync_done_from_log()
    ss.form_ver, ss.alg_ver, ss.nav_ver = ss.form_ver + 1, ss.alg_ver + 1, ss.nav_ver + 1


def _dev_settings():
    """v5.0 사이드바의 'AI · 데이터 설정'을 그대로 옮겼다."""
    st.markdown("**AI 상담 · 사진 판독**")
    U.bind(st.selectbox, "AI 제공자", "provider", "index", options=list(PROVIDERS))
    pid, envs, models, hint = PROVIDERS[ss.settings["provider"]]
    if pid != "off":
        c1, c2 = st.columns(2)
        with c1:
            U.bind(st.selectbox, "모델", f"model_{pid}", "index", options=models + ["직접 입력"])
        with c2:
            if ss.settings[f"model_{pid}"] == "직접 입력":
                U.bind(st.text_input, "모델명", f"custom_{pid}")
        _, origin = resolve_key(envs, ss.settings.get(f"api_key_{pid}", ""))
        limit = config.shared_llm_limit()
        if origin == config.USER:
            st.success("내 API 키로 동작 중")
        elif origin == config.SERVER:
            st.success("공용 AI로 동작 중" + (f" · 이 세션 {ss.llm_shared_calls}/{limit}회" if limit else ""))
        else:
            st.info("공용 키가 없어요. 아래 내 키를 넣으면 AI 상담을 쓸 수 있어요.")
        U.bind(st.text_input, "내 API 키 (선택)", f"api_key_{pid}", type="password",
               help="이 브라우저 탭의 세션 메모리에만 보관돼요. 파일·로그·캐시에 저장하지 않고, 비우면 공용 키로 돌아가요.")
        st.caption(hint)
    st.divider()
    st.markdown("**e약은요 OpenAPI**")
    _, mfds_origin = resolve_key(DRUG_KEY_NAMES, ss.settings.get("api_key_mfds", ""))
    if mfds_origin:
        st.success({config.USER: "내 ServiceKey 사용 중", config.SERVER: "공용(서버) ServiceKey 사용 중"}[mfds_origin])
    else:
        st.info("ServiceKey 없음 → 정적 데이터·캐시·내장 DB로만 조회해요.")
    U.bind(st.text_input, "e약은요 ServiceKey (선택)", "api_key_mfds", type="password",
           help=".env의 MFDS_SERVICE_KEY(서버 설정)가 기본이에요. 이 세션에서만 덮어써요.")
    items = cache_items()
    todo = [n for n in SYNCABLE if f"builtin::{n}" not in items and n not in ss.get("sync_missed", [])]
    st.caption(f"DB {len(CAT)}종 · e약은요 연동 {sum(1 for x in items.values() if x.get('link'))} · 추가 {len(CAT) - len(BUILTIN_DB)}")
    c1, c2, c3 = st.columns(3)
    if c1.button("연결 테스트", use_container_width=True, key="dev_test"):
        try:
            ss.api_status = f"연결 성공 · 타이레놀 {easy_drug_search('타이레놀', rows=1)['total']}건"
        except DrugApiError as e:
            ss.api_status = f"{e} → 내장 데이터로 동작 중"
    if c2.button("캐시 비우기", use_container_width=True, key="dev_clear"):
        clear_cache()
        ss.api_status = "캐시를 비웠어요."
        st.rerun()
    if c3.button(f"내장 약품 동기화 ({len(todo)})", use_container_width=True, disabled=not todo, key="dev_sync"):
        bar = st.progress(0.0)
        ok, fail = sync_builtin(todo[:15], lambda p, n: bar.progress(p, text=n))
        ss.setdefault("sync_missed", []).extend(f for f in fail if "(" not in f)
        ss.api_status = f"동기화 {ok}건 성공" + (f" · 실패 {len(fail)}건(예: {fail[0]})" if fail else "")
        st.rerun()
    if ss.get("api_status"):
        st.caption(ss.api_status)
    st.caption("키 미설정·호출 실패 시 내장 데이터(81종)로 자동 폴백돼요.")
    st.divider()
    if st.button("프로토타입 데이터 초기화", use_container_width=True, key="dev_reset", icon=":material/restart_alt:"):
        ss.clear()
        st.rerun()


def page_me(alerts):
    U.page_header("내 정보 · 설정", "건강 요약 · 개인정보 · 알림 · 백업")
    FP.render_nickname()  # [v6.1.2] 닉네임 변경 (홈·복약·약국 등 전체에 즉시 반영)
    FP.render_manage()  # [가족 프로필] 역할·샘플·비우기
    done, total = today_stats()
    h = ss.hospital

    with st.container(key="cardhero_me"):
        st.markdown(f"<div class='eyebrow'>건강 요약</div><div class='card-title'>처방 병원 · {U.esc(h['name'])}"
                    f" <span class='muted'>{U.esc(h['memo'])}</span></div>", unsafe_allow_html=True)
        U.kpis([(f"{len(ss.meds)}종", "복용 중인 약"), (f"{done}/{total}", "오늘 복약"), (f"{len(ss.allergies)}건", "알레르기"),
                (f"{len(E.all_checks(ss.meds))}건", "주의 조합"), (f"{ss.points}P", "리워드")])
        U.bind(st.toggle, "실명·주민번호 익명 처리", "consent", kp="me_",
               help="켜면 실명·주민번호·처방전 원문 없이 익명 정보로만 AI 상담·사진 판독을 사용해요. 사진 AI 판독은 이 설정이 켜져 있어야 동작해요.")
        st.caption("주민번호·전화번호 패턴은 이 설정과 관계없이 상담 입력에서 항상 자동으로 가려져요.")

    U.section("설정")
    c1 = c2 = st.container()  # v6: 모바일 설정 화면처럼 한 줄 목록
    with c1:
        watch_view.render_settings()  # v6.0.9: 워치 연결·동기화는 설정에서
        with st.expander("알림", icon=":material/notifications:"):
            U.bind(st.toggle, "브라우저 알림 (10분 전·5분 전·미복용)", "notif", kp="me_")
            U.bind(st.toggle, "자동 갱신 (알림 시각 맞춰 화면 새로 고침)", "live", kp="me_")
            U.bind(st.toggle, "시연 모드 (알림 시간 테스트 도구 표시)", "demo", kp="me_",
                   help="발표·검증용. 켜면 모든 화면 위쪽에 '알림 시간 테스트' 패널이 열려요.")
            st.caption("복용 시각은 '복약 › 내 약 관리'에서 약마다 바꿀 수 있어요.")
        with st.expander("가족 연결 (시연)", icon=":material/family_restroom:"):
            f = ss.family
            f["name"] = st.text_input("보호자 이름(별칭)", f["name"], key="fam_name", placeholder="예: 큰딸")
            f["relation"] = st.selectbox("관계", ["자녀", "배우자", "부모", "기타"], index=["자녀", "배우자", "부모", "기타"].index(f["relation"]),
                                         key="fam_rel")
            f["notify"] = st.toggle("미복용이 이어지면 보호자에게 알리기", f["notify"], key="fam_notify")
            st.caption("시연용 화면이에요. 실제 문자·알림은 보내지 않아요.")
        with st.expander("처방 병원", icon=":material/local_hospital:"):
            a, b = st.columns(2)
            h["name"], h["phone"] = a.text_input("병원 이름", h["name"]), b.text_input("전화번호", h["phone"])
            h["memo"] = st.text_input("진료 메모", h["memo"])
    with c2:
        with st.expander("알레르기", icon=":material/health_and_safety:"):
            st.markdown(U.chips([(a["name"], "red" if E.is_severe(a) else "warn") for a in ss.allergies] or [("등록 없음", "gray")]),
                        unsafe_allow_html=True)
            st.button("알레르기 관리로 이동", key="me_go_alg", on_click=go_page, args=("알레르기",), use_container_width=True)
        with st.expander("백업 · 복원", icon=":material/backup:"):
            st.download_button("내 기록 백업(JSON)", _backup_json(), f"주치의_백업_{app_now():%Y%m%d}.json", "application/json",
                               use_container_width=True, icon=":material/download:")
            up = st.file_uploader("백업 파일로 복원", type=["json"], key="me_restore")
            if up and st.button("이 파일로 복원", type="primary", use_container_width=True, key="me_restore_go"):
                try:
                    _restore(up.getvalue().decode("utf-8"))
                    ss.flash_ok = "백업에서 복원했어요."
                    st.rerun()
                except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
                    st.error(f"복원하지 못했어요: {e}")
            st.caption("데이터는 세션 메모리에만 있어요. 탭을 닫기 전에 백업해 두세요.")
        with st.expander("리워드 · 화면 스타일", icon=":material/redeem:"):
            st.progress(min(ss.points / 500, 1.0), text=f"리워드 {ss.points}P · 500P 모으면 커피 쿠폰 교환(시연)")
            if st.button("커피 쿠폰 교환", use_container_width=True, disabled=ss.points < 500, key="me_coupon"):
                ss.points -= 500
                ss.flash_ok = "시연용 쿠폰 교환 완료 — 실제 쿠폰은 발급되지 않아요."
                st.rerun()

    U.section("개발자 · API 설정", "발표·운영자용")
    with st.expander("개발자 · API 설정 (AI 제공자 · API 키 · e약은요 ServiceKey · 캐시)", icon=":material/settings:"):
        _dev_settings()


# =========================================================
# 라우팅
# =========================================================
PAGES = {"홈": page_home, "복약": page_med, "상담": page_ai, "알레르기": page_allergy, "촬영": lambda a: scan_page.render(a, register_form),
         "약국": pharmacy_view.render, "내 정보": page_me}
if ss.page not in PAGES:  # 예전 세션 값 대비
    ss.page = "홈"
S.app_bar(ss.page)       # 하위 화면: ← 홈(촬영은 ← 복약)
U.time_panel()           # 시연 모드일 때만 펼침
U.show_flash()
ALERTS = compute_alerts()
U.notify(ALERTS)
PAGES[ss.page](ALERTS)
S.bottom_nav(ss.page)   # v6.0.2: 하단 고정 내비(홈·복약·알레르기·약국·설정)
S.scroll_top(ss.page)
st.divider()
st.caption("시연용 프로토타입입니다. 복용 변경은 의사·약사와 상의하고, 심각한 증상은 119에 연락하세요.")


def ticker():
    """분이 바뀌거나 테스트 자동 복귀 시각이 되면 전체 화면을 새로 그린다."""
    left = expire_left()
    if (left is not None and left <= 0) or app_now().strftime("%Y%m%d%H%M") != ss.rendered_minute:
        st.rerun()


if ss.settings["live"]:
    st.fragment(ticker, run_every=2 if ss.sim_on and ss.sim_speed >= 10 else 10)()
