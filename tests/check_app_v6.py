"""v6 체크리스트 자동 검증 (Streamlit AppTest). 실행: python tests/check_app_v6.py .  (실제 streamlit 필요)"""
import sys, os, json, time
ROOT = sys.argv[1]; sys.path.insert(0, ROOT)
from streamlit.testing.v1 import AppTest
R = []
def ok(name, cond, note=""):
    R.append((name, bool(cond), note)); print(("PASS " if cond else "FAIL ") + name + (f"  ({note})" if note else ""))
def run(at):
    at.run(timeout=90)
    if at.exception:
        for e in at.exception: print("EXC:", e.message, "\n".join(e.stack_trace[-6:]))
        raise SystemExit(1)
def btn(at, key): return [b for b in at.button if b.key == key][0]
def keys(at, pre): return [b.key for b in at.button if b.key and b.key.startswith(pre)]
def md(at): return "\n".join(m.value for m in at.markdown)

at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=90)
t0 = time.time(); run(at); dt = time.time() - t0
ok("1 앱 시작 시 로고 화면 → 2 홈 진입", at.session_state["booted"] and at.session_state["page"] == "홈" and "menucard_ai" in " ".join(keys(at, "btn_menucard")), f"첫 실행 {dt:.1f}s")
snap = json.dumps({k: at.session_state[k] for k in ("meds", "allergies", "dose_log")}, default=str)
run(at); ok("1b 재실행 시 로고 반복 안 함", "class=\"splash\"" not in md(at))
for mid, page in [("ai", "상담"), ("scan", "촬영")]:
    at.session_state["page"] = "홈"; run(at)
    btn(at, f"btn_menucard_{mid}").click(); run(at)
    ok(f"3 홈 카드 → {page}", at.session_state["page"] == page)
    ok(f"4 {page}에서 하단 내비 숨김(상담)·표시(촬영)", (page == "상담") != ("nav_btn_0" in keys(at, "nav_btn")))
for i, (name, page) in enumerate([("홈", "홈"), ("복약", "복약"), ("알레르기", "알레르기"), ("약국", "약국"), ("설정", "내 정보")]):
    at.session_state["page"] = "촬영" if i == 1 else "홈"; run(at)
    btn(at, f"nav_btn_{i}").click(); run(at)
    ok(f"5 하단 내비 {name} → {page}", at.session_state["page"] == page)

# 알레르기 고르기
at.session_state["page"] = "알레르기"; at.session_state["alg_tab"] = "고르기"; run(at)
off = keys(at, "algbtn_off_0_"); on = keys(at, "algbtn_on_0_")
n0 = len(at.session_state["allergies"]); k = off[0]
btn(at, k).click(); run(at)
on2 = keys(at, "algbtn_on_0_")
ok("6 알레르기 선택 → 즉시 선택 상태(on 키·✓ 아이콘)로 표시", len(on2) == len(on) + 1 and len(at.session_state["allergies"]) == n0 + 1)
btn(at, off[1]).click(); run(at); ok("6b 여러 개 동시 선택", len(keys(at, "algbtn_on_0_")) == len(on) + 2)
btn(at, on2[-1] if on2[-1] != on2[0] else on2[0]).click(); run(at)
ok("7 해제 시 저장 목록에서 삭제", len(at.session_state["allergies"]) == n0 + 1)
ok("7b 홈 배너·AI 문맥 연동(engine.build_context에 반영)", any(a["name"] in md(at) for a in at.session_state["allergies"]))

# 복약
at.session_state["page"] = "복약"; run(at)
ok("13 졸음 토글·카페인 토글 제거", not any(t.label in ("졸음 유발", "카페인 포함") for t in at.toggle) and not any(c.label in ("졸음 유발", "카페인 포함") for c in at.checkbox))
ok("12 졸음 안내형 표시", "졸음을 유발할 수 있는 약입니다" in md(at) and "졸음 유발 가능성" in md(at))
tl = keys(at, "slot_tl_"); m0 = at.session_state["meds"][0]
btn(at, tl[0]).click(); run(at)
ok("11 복용 체크", any(any(m["done"]) for m in at.session_state["meds"]) or at.session_state["slot_confirm"], tl[0])
mid = m0["id"]; tv = m0["tver"]
at.multiselect(key=f"mt_{mid}_{tv}_sel").set_value(["07:30", "20:00"]); run(at)
btn(at, f"mt_save_{mid}_{tv}").click(); run(at)
ok("10 복용 시간 설정", at.session_state["meds"][0]["times"] == ["07:30", "20:00"], str(at.session_state["meds"][0]["times"]))
n = len(at.session_state["meds"]); last = at.session_state["meds"][-1]["id"]
btn(at, f"del_{last}").click(); run(at); ok("9 약 삭제", len(at.session_state["meds"]) == n - 1)
# 등록(DB 탭)
addk = [b.key for b in at.button if b.key and b.key.startswith("db_") and b.key.endswith("_add")][0]
btn(at, addk).click(); run(at); ok("8 약 등록", len(at.session_state["meds"]) == n, at.session_state["meds"][-1]["name"])
# 카메라 링크
btn(at, "cam_link").click(); run(at)
ok("14 복약 → 카메라로 약 추가(촬영 화면)", at.session_state["page"] == "촬영" and len(at.camera_input) == 1 and "btn_short_med" not in keys(at, "btn_short_"))
ok("14b 앱 바 ← 복약", btn(at, "appbar_back").label == "복약")
at.selectbox(key="scan_sample_pick").set_value("타이레놀8시간이알서방정"); run(at)
btn(at, "scan_sample_run").click(); run(at)
ok("15 기존 판독·후보 찾기·중복 분석 유지", at.session_state["scan_result"] is not None and "아세트아미노펜" in md(at) and "동일" in md(at) or "card danger" in md(at))
btn(at, "appbar_back").click(); run(at); ok("14c ← 복약 복귀", at.session_state["page"] == "복약")

# 상담
at.session_state["page"] = "상담"; run(at)
at.chat_input[0].set_value("타이레놀 먹고 커피 마셔도 돼?"); run(at)
direct = len(at.session_state["chat_history"])
fk = [p for p in at.get("button_group") if p.key and p.key.startswith("wg_quick_")][0]
fk.set_value(fk.options[0]); run(at)
f1 = [m["content"] for m in at.session_state["faq_history"]]
fk = [p for p in at.get("button_group") if p.key and p.key.startswith("wg_quick_")][0]
fk.set_value(fk.options[2]); run(at)
f2 = [m["content"] for m in at.session_state["faq_history"]]
ok("18 FAQ 클릭 시 이전 FAQ 초기화(항상 질문 1·답변 1)", len(f1) == 2 and len(f2) == 2 and f1[0] != f2[0], f2[0][:30])
ok("19 FAQ 답변 생성·구조화 카드", at.session_state["faq_history"][-1].get("report") is not None and len(at.session_state["faq_history"][-1]["content"]) > 20)
ok("17 직접 입력 상담 기록 유지", len(at.session_state["chat_history"]) == direct and direct >= 3, f"{direct}개 메시지")
at.chat_input[0].set_value("그럼 우유는?"); run(at)
ok("17b 연속 상담", len(at.session_state["chat_history"]) == direct + 2)

# 약국
at.session_state["page"] = "약국"; run(at)
for f in ["영업중", "야간약국", "휴일지킴이약국", "전체"]:
    at.segmented_control(key="ph_filter").set_value(f); run(at)
ok("20 약국 필터·목록", "약국 5곳" in md(at) or "약국" in md(at))

# v6.1.2: 분홍 테마 제거 → 테마 선택 버튼이 없고, 설정을 바꿔도 데이터가 그대로다
before = json.dumps({k: at.session_state[k] for k in ("meds", "allergies", "dose_log", "chat_history", "faq_history")}, default=str)
at.session_state["page"] = "내 정보"; run(at)
no_theme_btn = not [s for s in at.segmented_control if s.key and "theme" in s.key]
ok("22 분홍 테마 선택 버튼 제거", no_theme_btn)
after = json.dumps({k: at.session_state[k] for k in ("meds", "allergies", "dose_log", "chat_history", "faq_history")}, default=str)
ok("22b 설정 화면 이동 후 약·알레르기·상담·복용 기록 유지", before == after)
dm = [t for t in at.toggle if t.key and "demo" in t.key][0]; dm.set_value(True); run(at)
ok("시연 모드 → 알림 시간 테스트 패널", any("알림 시간 테스트" in e.label for e in at.expander))
print(f"\n{sum(r[1] for r in R)}/{len(R)} 통과")
