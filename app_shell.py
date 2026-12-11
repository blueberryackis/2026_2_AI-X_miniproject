"""모바일 앱 셸 (v6.0.2): 부팅 움짤 · 앱 바 · 홈 카드 · 하단 고정 내비 · 화면 전환 시 맨 위로.

색 원칙: ui_components.CSS는 한 글자도 바꾸지 않는다(분홍 테마 제거, v6.1.2). 여기 APP_CSS는 레이아웃(너비·간격·위치·글자 크기)만 다루고,
색은 기존 변수(--accent, --accent-soft, --accent-dark, --accent-line, --line, --card, --ink, --body, --sub, --head)만 쓴다.
그래서 기본(그린)·분홍 테마 전환이 새 화면 요소에도 그대로 적용된다. (부팅 화면만 요청대로 흰 배경)

연결: app.py가 inject() → (최초 1회) splash() → app_bar()/page 본문 → home_cards()(홈) → bottom_nav() → scroll_top() 순으로 호출한다.
페이지 이동은 utils.go_to(ss.page, ss.nav_ver)와 같은 상태 키만 사용한다."""
import base64
import html
import time
from functools import lru_cache
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from utils import go_to, ss

ASSETS = Path(__file__).with_name("assets")
# [수정 3] 상단 로고 경로: 시안의 '약쏙' 로고(알약 위 · 글자 아래, 배경 투명)
LOGO = ASSETS / "logo.png"        # 960px 폭 (홈 큰 로고)
LOGO_SM = ASSETS / "logo_sm.png"  # 360px 폭 (앱 바·작은 곳)
LOGO_ANIM = ASSETS / "logo_anim.gif"  # v6.0.2 부팅 움짤(500×230, 65프레임 × 40ms ≈ 2.6초)
SPLASH_MIN_SEC = 2.8              # 움짤 한 바퀴(≈2.6초)를 다 보여 준 뒤 홈으로

# 메인 메뉴 4개 (촬영은 복약 안으로, 내 정보는 설정 버튼으로 분리)
MENUS = [("복약", "💊", "오늘 먹어야 할 약을 확인하고 관리해요.", "med"),
         ("상담", "💬", "AI에게 약과 건강에 대해 질문해요.", "ai"),
         ("알레르기", "🛡️", "나의 알레르기 정보를 관리해요.", "alg"),
         ("약국", "📍", "주변 약국 정보를 확인해요.", "pharm")]
MENU_BY = {m[0]: m for m in MENUS}
# 하단 고정 내비 (v6.0.2 디자인): 홈 · 복약 · 알레르기 · 약국 · 설정(내 정보)
NAV = [("홈", "home", "홈"), ("복약", "calendar_month", "복약"), ("알레르기", "health_and_safety", "알레르기"),
       ("약국", "storefront", "약국"), ("설정", "settings", "내 정보")]  
# 홈의 큰 카드 2개 (AI 상담 · 약품 인식)
HOME_CARDS = [("AI 상담", "", "궁금한 점을 물어보세요!", "상담", "ai"),  # v6.1.3: 아이콘 제거, 글씨 확대
              ("약품 인식", "", "카메라로 약을 등록해요!", "촬영", "scan")]
# 하단 내비를 숨기는 화면: 채팅 입력창과 겹치므로 상단 ← 홈으로만 돌아간다
NAV_HIDDEN = {"상담"}
PARENT = {"촬영": "복약"}  # 하위 화면 → 돌아갈 화면
TITLES = {"촬영": "카메라로 약 추가", "내 정보": "내 정보 · 설정"}

APP_CSS = """
<style>
/* ===== v6 모바일 앱 레이아웃 (색은 기존 변수만 사용) ===== */
.block-container, [data-testid="stMainBlockContainer"] {max-width:640px !important; padding-top:3.2rem !important; padding-bottom:7.5rem !important;}
/* 글자 계층: 페이지 26px · 섹션 20px · 카드 17px · 본문 15px · 보조 12.8px */
.title {font-size:1.625rem;}
.sec b {font-size:1.25rem;}
.card-title {font-size:1.0625rem;}
.stApp .stMarkdown p, .stApp .stMarkdown li {font-size:.9375rem;}
[data-testid="stCaptionContainer"], .muted {font-size:.8rem !important;}
.stApp button {min-height:44px;}  /* 터치 영역 */

/* 앱 바 */
.st-key-appbar {margin-bottom:.2rem;}
.st-key-appbar [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; align-items:center;}
.st-key-appbar [data-testid="stColumn"] {min-width:0 !important;}
.stApp .st-key-appbar_back button {background:transparent !important; border:none !important; color:var(--accent-text) !important;
  font-weight:700 !important; padding:0 4px !important; justify-content:flex-start;}
/* 홈 상단 로고 제거(부팅 움짤에만 로고 노출). 홈 상단은 날짜 한 줄만 남긴다. */
.home-date {font-size:.85rem; color:var(--sub); margin:0 2px 6px; text-align:left;}
/* 워치형 '오늘의 건강 상태' 타일 4칸 (휴대폰 폭에서는 2칸) */
.watch-grid {display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:8px; margin-top:10px;}
.watch-tile {background:var(--head); border-radius:14px; padding:10px 6px; text-align:center; min-width:0;}
.watch-ico {font-size:1.25rem; line-height:1.2;}
.watch-lab {font-size:.72rem; color:var(--sub); margin-top:4px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.watch-val {font-size:.98rem; font-weight:800; color:var(--ink); margin-top:2px; white-space:nowrap;}
.watch-sub {font-size:.68rem; color:var(--accent-text); margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
@media (max-width: 420px) {.watch-grid {grid-template-columns:repeat(2, minmax(0,1fr));}}
/* [가족 프로필] 상태 카드 헤더: 좌측 제목과 우측 1·2·3·4가 한 줄에 들어가도록(모바일에서도 줄바꿈·찌그러짐 방지) */
.st-key-famhead [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; align-items:center !important; gap:6px !important;}
.st-key-famhead [data-testid="stColumn"] {min-width:0 !important; width:auto !important;}
/* 1·2·3·4 스위처: 컴팩트한 번호 버튼. 선택된 번호는 포인트 색 채움 + 바깥 테두리 링 + 굵은 글씨로 강조 */
.st-key-famsw [data-testid="stSegmentedControl"] {gap:4px !important; flex-wrap:nowrap !important; justify-content:flex-end;}
.st-key-famsw button[data-variant="segmented_control"], .st-key-famsw [data-testid="stSegmentedControl"] button {
  min-height:30px !important; min-width:30px !important; padding:2px 0 !important; font-size:.8rem !important;
  font-weight:600 !important; border-radius:999px !important; justify-content:center;}
.st-key-famsw button[data-variant="segmented_control"][aria-checked="true"], .st-key-famsw [data-testid="stSegmentedControl"] button[aria-checked="true"] {
  background:var(--accent) !important; color:var(--on-accent) !important; font-weight:800 !important; border-color:var(--accent) !important;
  box-shadow:0 0 0 3px var(--accent-line) !important;}
/* 오늘 복용할 약 카드: 칩 · 완료 수 · 진행 막대 · 시간별 행 */
.dose-top {display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px;}
.dose-count {font-size:1.25rem; font-weight:800; color:var(--accent);}
.dose-count span {font-size:.82rem; font-weight:600; color:var(--sub);}
.dose-row {display:flex; align-items:center; gap:8px; padding:8px 0; border-top:1px solid var(--line);}
.dose-time {font-size:1.05rem; font-weight:800; color:var(--ink);}


/* 카드 그리드: 모바일에서도 2열(홈) / 4열(바로가기) 유지 */
.st-key-menugrid [data-testid="stHorizontalBlock"], .st-key-shortcuts [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; gap:12px !important;}
.st-key-menugrid [data-testid="stColumn"], .st-key-shortcuts [data-testid="stColumn"] {min-width:0 !important; width:auto !important; flex:1 1 0 !important;}
/* 카드 전체가 눌리는 메뉴: 카드 안의 버튼을 카드 크기로 펼치고 투명하게 둔다 */
[class*="st-key-menucard_"], [class*="st-key-shortcard_"] {position:relative; transition:transform .15s ease, border-color .15s ease;
  background:var(--card) !important; border:1px solid var(--line) !important; border-radius:var(--radius) !important; box-shadow:var(--shadow);
  padding:16px !important;}
[class*="st-key-menucard_"]:hover, [class*="st-key-shortcard_"]:hover {transform:translateY(-2px); border-color:var(--accent-line) !important;}
[class*="st-key-menucard_"] [data-testid="stElementContainer"], [class*="st-key-menucard_"] .stButton,
[class*="st-key-shortcard_"] [data-testid="stElementContainer"], [class*="st-key-shortcard_"] .stButton {position:static !important;}
.stApp [class*="st-key-menucard_"] button, .stApp [class*="st-key-shortcard_"] button {position:absolute !important; inset:0; width:100% !important;
  height:100% !important; opacity:0; z-index:3; cursor:pointer;}
[class*="st-key-menucard_"]:has(button:focus-visible), [class*="st-key-shortcard_"]:has(button:focus-visible) {outline:3px solid var(--accent-line); outline-offset:2px;}
.menu-ico {width:52px; height:52px; border-radius:16px; background:var(--accent); box-shadow:0 6px 16px var(--accent-line); display:flex; align-items:center; justify-content:center; font-size:1.5rem;}
.menu-name {font-size:1.0625rem; font-weight:800; color:var(--ink); margin-top:10px;}
.menu-desc {font-size:.8rem; color:var(--sub); line-height:1.45; margin-top:2px; min-height:2.9em;}
[class*="st-key-shortcard_"] {padding:12px 6px !important; text-align:center;}
/* 하단 고정 내비: 디자인 시안처럼 아이콘 위·글자 아래, 선택 항목은 연한 포인트 알약 */
.st-key-bottomnav {position:fixed !important; left:50%; transform:translateX(-50%); width:min(640px, 100vw); bottom:0; z-index:999;
  background:var(--card); border-top:1px solid var(--line); box-shadow:0 -6px 20px rgba(15,23,42,.06);
  padding:6px 10px calc(6px + env(safe-area-inset-bottom, 0px)); box-sizing:border-box;}
.st-key-bottomnav [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; gap:4px !important; align-items:stretch;}
.st-key-bottomnav [data-testid="stColumn"] {min-width:0 !important; width:auto !important; flex:1 1 0 !important;}
.stApp .st-key-bottomnav button {flex-direction:column !important; width:100% !important; min-height:58px !important; border-radius:16px !important;
  background:transparent !important; border:none !important; box-shadow:none !important; color:var(--sub) !important;
  font-size:.75rem !important; font-weight:600 !important; gap:3px !important; padding:6px 2px !important;}
.stApp .st-key-bottomnav button span[data-testid="stIconMaterial"] {font-size:1.5rem !important;}
.stApp .st-key-bottomnav [class*="st-key-navon_"] button {background:var(--accent-soft) !important; color:var(--accent-text) !important; font-weight:800 !important;}
.stApp .st-key-bottomnav button:hover {background:var(--accent-soft) !important; color:var(--accent-text) !important;}
.short-ico {font-size:1.35rem; text-align:center;}
.short-name {font-size:.8rem; font-weight:700; color:var(--body); margin-top:2px; white-space:nowrap; text-align:center;}

/* 복약 타임라인 행·KPI: 좁은 화면에서도 한 줄 유지 */
[class*="st-key-card_tl_"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; align-items:center;}
[class*="st-key-card_tl_"] [data-testid="stColumn"] {min-width:0 !important;}
.kpis {display:grid; grid-template-columns:repeat(auto-fit, minmax(92px, 1fr)); gap:8px; margin:6px 0 4px;}

/* 알레르기 고르기: 선택 = 연한 포인트 배경 + 포인트 테두리 + ✓ / 미선택 = 흰 배경 + 기본 테두리 */
.st-key-algpick {flex-direction:row !important; flex-wrap:wrap !important; gap:8px !important;}
.st-key-algpick > div {width:auto !important; flex:0 0 auto !important;}
.stApp [class*="st-key-algbtn_"] button {border-radius:999px !important; padding:6px 16px !important; background:var(--card) !important;
  border:1.5px solid var(--line) !important; color:var(--body) !important; font-weight:600 !important;}
.stApp [class*="st-key-algbtn_on_"] button {background:var(--accent-soft) !important; border:2px solid var(--accent) !important;
  color:var(--accent-dark) !important; font-weight:800 !important;}

/* 복약 화면의 '카메라로 약 추가하기' 텍스트 링크 */
.stApp .st-key-cam_link button {background:transparent !important; border:none !important; box-shadow:none !important;
  color:var(--accent) !important; padding:0 !important; min-height:32px; font-weight:700 !important; text-decoration:underline; text-underline-offset:4px;}

/* 화면에 떠 있는 설정 버튼: 넓은 화면에서는 앱 너비(640px) 바깥 오른쪽, 휴대폰에서는 오른쪽 아래 */
.st-key-fab {position:fixed !important; right:max(16px, calc(50vw - 320px - 84px)); bottom:28px; z-index:999; width:auto !important; display:none !important;}  /* v6.0.2: 설정은 하단 내비로 이동 */
.stApp .st-key-fab button {width:58px !important; height:58px !important; border-radius:50% !important; background:var(--accent) !important;
  color:var(--on-accent) !important; border:3px solid var(--card) !important; box-shadow:0 8px 22px rgba(15,23,42,.22) !important; padding:0 !important;}
.stApp .st-key-fab button:hover {background:var(--accent-dark) !important;}
.st-key-fab button span[data-testid="stIconMaterial"] {font-size:1.6rem !important;}
.st-key-fab [data-testid="stMarkdownContainer"] {position:absolute !important; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0);}  /* 글자는 화면낭독기용 */

.scroll-anchor {scroll-margin-top:72px; height:0;}
/* v6.0.8 스마트워치 탭: 흰 카드 + 4칸(세로 구분선) — 시안의 '오늘의 건강 상태' 카드. 색은 기존 변수만 사용 */
.wv-head {display:flex; align-items:center; gap:8px; margin-bottom:12px; font-size:1.0625rem; color:var(--ink);}
.wv-grid {display:grid; grid-template-columns:repeat(4, minmax(0,1fr));}
.wv-cell {text-align:center; padding:2px 2px; min-width:0;}
.wv-cell + .wv-cell {border-left:1px solid var(--line);}
.wv-ico {font-size:1.6rem; line-height:1.3;}
.wv-lab {font-size:.78rem; color:var(--body); margin-top:4px; white-space:nowrap;}
.wv-val {font-size:.95rem; font-weight:800; color:var(--ink); margin-top:2px; white-space:nowrap;}
.wv-sub {font-size:.7rem; font-weight:700; margin-top:4px; white-space:nowrap; min-height:1em;}
.wv-sub.ok {color:var(--accent-text);} .wv-sub.warn {color:var(--warn);} .wv-sub.bad {color:var(--danger);} .wv-sub.mute {color:var(--sub);}
.wv-empty {text-align:center; padding:14px 0 6px;} .wv-empty-ico {font-size:2.4rem; opacity:.55;}
@media (max-width: 420px) {.wv-val {font-size:.84rem;} .wv-lab {font-size:.72rem;} .wv-sub {font-size:.64rem;}}
/* v6.0.8 가족 복약 현황: 닉네임 + Yes/No 알약 */
.fam-name {font-size:1.0625rem; font-weight:800; color:var(--ink);}
.fam-yn {text-align:center; border-radius:999px; padding:6px 0; font-size:1rem; font-weight:800; letter-spacing:.02em;}
.fam-yn.yes {background:var(--accent); color:var(--on-accent);}
.fam-yn.no {background:var(--danger-soft); color:var(--danger-ink); border:1px solid var(--danger-line);}
[class*="st-key-card_fam_"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important; align-items:center;}
[class*="st-key-card_fam_"] [data-testid="stColumn"] {min-width:0 !important;}

/* 부팅 화면 */
@keyframes splashIn {from {opacity:0; transform:scale(.92)} to {opacity:1; transform:scale(1)}}
.splash {position:fixed; inset:0; z-index:100000; background:#FFFFFF; display:flex; flex-direction:column; align-items:center; justify-content:center;}
.splash img {width:min(82vw, 460px); height:auto; animation:splashIn .6s ease-out both;}
@keyframes appIn {from {opacity:0} to {opacity:1}}
.st-key-appbar, .st-key-homehead {animation:appIn .35s ease-out both;}

@media (max-width: 640px) {
  .block-container, [data-testid="stMainBlockContainer"] {padding-top:3rem !important;}
  .st-key-fab {right:16px; bottom:18px;}
  .menu-desc {min-height:4.3em;}
  .st-key-bottomnav button {font-size:clamp(10.5px,3vw,12px) !important;}
}
/* v6.1.3: 홈 카드 글씨 확대 · 가운데 정렬 · 워치 아이콘(SVG) 크기 */
[class*="st-key-menucard_"] {text-align:center;}
[class*="st-key-menucard_"] .menu-name {font-size:1.3rem !important; font-weight:800;}
[class*="st-key-menucard_"] .menu-desc {font-size:.98rem !important; line-height:1.45; word-break:keep-all; overflow-wrap:normal;}
/* 하단 내비 글자: 한 줄 고정(알레르기 → 알레 르기 줄바꿈 방지) · 폭에 맞춰 축소 */
.stApp .st-key-bottomnav button p, .stApp .st-key-bottomnav button div {white-space:nowrap !important; word-break:keep-all !important; font-size:clamp(10.5px, 3vw, 12.5px) !important; letter-spacing:-.02em;}
.wv-head {justify-content:center;}
.wv-ico {height:30px; display:flex; align-items:center; justify-content:center; margin-bottom:2px;}
.wv-empty-ico {height:44px; display:flex; align-items:center; justify-content:center; opacity:1;}
.wv-empty-ico svg {width:44px; height:44px;}
.wv-empty-ico svg, .wv-ico svg {display:block;}
/* v6.1.6: 복약·알레르기 화면의 선택 UI(내 복약/가족 복약 현황, 고르기/직접 적기, 칩, 텍스트 버튼, 라벨) 가운데 정렬 */
[data-testid="stSegmentedControl"], [data-testid="stPills"], [data-testid="stPillsContainer"],
div:has(> button[data-variant="pills"]), div:has(> button[data-variant="segmented_control"]),
div:has(> div > button[data-variant="segmented_control"]), div:has(> div > button[data-variant="pills"]) {justify-content:center !important; text-align:center !important;}
[data-testid="stSegmentedControl"] button, [data-testid="stPills"] button, button[data-variant="pills"], button[data-variant="segmented_control"] {
  justify-content:center !important; text-align:center !important;}
[data-testid="stSegmentedControl"] button p, [data-testid="stPills"] button p, button[data-variant="pills"] p, button[data-variant="segmented_control"] p {text-align:center !important; margin:0 auto;}
[data-testid="stWidgetLabel"] {justify-content:center !important; text-align:center !important; width:100%;}
[data-testid="stWidgetLabel"] p {text-align:center !important; width:100%;}
[data-testid="stMultiSelect"] [data-baseweb="select"] > div {justify-content:center !important;}
[data-testid="stMultiSelect"] [data-baseweb="select"] input, [data-testid="stMultiSelect"] [data-baseweb="select"] [data-baseweb="tag"] {text-align:center;}
[class*="st-key-cam_link"], [class*="st-key-cam_link"] .stButton {display:flex !important; justify-content:center !important; text-align:center !important;}
[class*="st-key-cam_link"] button {margin:0 auto;}
[class*="st-key-med_empty"] button, [class*="st-key-alg_group"] button {justify-content:center !important;}
/* v6.1.7: 위젯 key로 대상을 고정(Streamlit은 key마다 st-key-<key> 클래스를 붙인다). 복약·알레르기 선택 버튼을 가운데로 (알레르기 고르기 항목·분류는 제외) */
[class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] {display:flex !important; flex-direction:column !important; align-items:center !important; justify-content:center !important;
  width:100% !important; text-align:center !important;}
[class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] > *, [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] [data-testid="stElementContainer"], [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] [data-testid="stWidgetLabel"] {width:100% !important; display:flex !important; justify-content:center !important;}
[class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] [data-testid="stSegmentedControl"], [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] [data-testid="stPills"], [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] [data-testid="stButtonGroup"], [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] div[role="group"] {
  display:flex !important; flex-wrap:wrap !important; justify-content:center !important; align-items:center !important; width:100% !important; text-align:center !important;}
[class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] button {margin-left:auto !important; margin-right:auto !important; justify-content:center !important; text-align:center !important;}
[class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] button p, [class*="st-key-wg_med_tab"], [class*="st-key-wg_alg_tab"], [class*="st-key-alg_group"], [class*="st-key-cam_link"], [class*="st-key-card_med_empty"], [class*="st-key-med_empty_"], [class*="st-key-aw_"], [class*="st-key-ed_"], [class*="st-key-alg_editor_toggle_"], [class*="st-key-home_food"] button span {text-align:center !important; width:auto;}
</style>
"""


@lru_cache(maxsize=4)
def _b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode()


def logo_img(path=LOGO_SM, cls=""):
    """로고는 <img height:auto>로만 크기를 정해 원본 비율이 깨지지 않는다."""
    return f'<div class="{cls}"><img src="data:image/png;base64,{_b64(str(path))}" alt="약쏙 로고"></div>'


def inject():
    st.markdown(APP_CSS, unsafe_allow_html=True)


def go(page):
    go_to(page)


# =========================================================
# 부팅 화면
# =========================================================
def splash(warmup=None):
    """최초 진입 1회만: 로고 표시 → 실제 준비 작업(warmup) → 최소 시간만 채우고 홈으로.
    ss.booted가 세션에 남으므로 Streamlit 재실행·화면 이동 때는 다시 나오지 않는다."""
    if ss.get("booted"):
        return
    # [수정 1] '오늘도 함께 챙겨요' 문구 삭제 → 움짤만 표시
    st.markdown(f'<div class="splash"><img src="data:image/gif;base64,{_b64(str(LOGO_ANIM))}" alt="약쏙 로고"></div>',
                unsafe_allow_html=True)
    t0 = time.time()
    if warmup:
        warmup()
    time.sleep(max(0.0, SPLASH_MIN_SEC - (time.time() - t0)))
    ss.booted = True
    ss.page = "홈"
    st.rerun()


# =========================================================
# 앱 바 · 홈 메뉴 · 바로가기 · 설정 버튼
# =========================================================
def app_bar(page):
    """홈: 로고 + 날짜 / 하위 화면: '← 홈(또는 복약)' + 작은 로고."""
    if page == "홈":
        return
    parent = PARENT.get(page, "홈")
    # [수정 1] 하위 화면 우측의 작은 '약쏙' 이미지 삭제 → '← 뒤로'만 남긴다 (로고는 홈 상단 한 곳에만 표시)
    with st.container(key="appbar"):
        st.button(parent, icon=":material/arrow_back_ios_new:", key="appbar_back", on_click=go, args=(parent,), type="tertiary")


def home_head(date_text):
    """[수정 1] 홈 상단: 약쏙 로고 삭제 → 날짜 한 줄만. 로고는 부팅 움짤에서만 보인다."""
    with st.container(key="homehead"):
        st.markdown(f"<div class='home-date'>{html.escape(date_text)}</div>", unsafe_allow_html=True)


def _menu_card(key, ico, name, desc, page):
    with st.container(key=key):
        st.markdown((f"<div class='menu-ico'>{ico}</div>" if ico else "") + f"<div class='menu-name'>{name}</div><div class='menu-desc'>{desc}</div>",
                    unsafe_allow_html=True)
        st.button(f"{name} 열기", key=f"btn_{key}", on_click=go, args=(page,))


def home_cards():
    """홈의 큰 카드 2개(AI 상담 · 약품 인식). 카드 어디를 눌러도 해당 화면으로 이동한다."""
    with st.container(key="menugrid"):
        for col, (name, ico, desc, target, mid) in zip(st.columns(2), HOME_CARDS):
            with col:
                _menu_card(f"menucard_{mid}", ico, name, desc, target)


def bottom_nav(page):
    """화면 아래 고정 내비(홈·복약·알레르기·약국·설정). 촬영은 복약에, 내 정보는 설정에 불을 켠다."""
    if page in NAV_HIDDEN:
        return
    cur = PARENT.get(page, page)
    with st.container(key="bottomnav"):
        for i, (col, (label, icon, target)) in enumerate(zip(st.columns(len(NAV)), NAV)):
            on = (cur == target)
            with col, st.container(key=f"navon_{i}" if on else f"navoff_{i}"):
                st.button(label, icon=f":material/{icon}:", key=f"nav_btn_{i}", on_click=go, args=(target,))


def shortcuts(page):
    """하위 화면 맨 아래 '다른 메뉴' 줄. 현재 화면(촬영은 복약)은 빼고 홈을 앞에 둔다."""
    cur = PARENT.get(page, page)
    items = [("홈", "🏠", "home")] + [(n, ico, mid) for n, ico, _, mid in MENUS if n != cur]
    st.markdown("<div class='sec'><b>다른 메뉴</b></div>", unsafe_allow_html=True)
    with st.container(key="shortcuts"):
        for col, (name, ico, mid) in zip(st.columns(len(items)), items):
            with col, st.container(key=f"shortcard_{mid}"):
                st.markdown(f"<div class='short-ico'>{ico}</div><div class='short-name'>{name}</div>", unsafe_allow_html=True)
                st.button(f"{name}로 이동", key=f"btn_short_{mid}", on_click=go, args=(name,))


def settings_fab(page):
    """화면에 떠 있는 톱니바퀴 버튼 → 내 정보·설정. position:fixed라 스크롤해도 같은 자리에 있다."""
    if page == "내 정보":
        return
    if page == "상담":  # 하단 채팅 입력창과 겹치지 않게 위로
        st.markdown("<style>.st-key-fab {bottom:104px !important;}</style>", unsafe_allow_html=True)
    with st.container(key="fab"):
        st.button("내 정보 · 설정", icon=":material/settings:", key="fab_settings", on_click=go, args=("내 정보",))


def scroll_to(anchor):
    """anchor = {"id": 요소 id, "focus": 포커스를 줄 CSS 선택자(선택)}. 요소가 그려질 때까지 잠깐 기다렸다가 부드럽게 스크롤한다."""
    import json
    spec = json.dumps({"id": anchor.get("id", ""), "focus": anchor.get("focus", "")})
    components.html(f"""<script>(function(){{var s={spec},n=0;function go(){{try{{var d=window.parent.document;var el=d.getElementById(s.id);
if(!el){{if(n++<30)setTimeout(go,100);return;}}
el.scrollIntoView({{behavior:'smooth',block:'start'}});
setTimeout(function(){{if(!s.focus)return;var f=d.querySelector(s.focus);if(f)f.focus({{preventScroll:true}});}},450);}}catch(e){{}}}}setTimeout(go,80);}})();</script>""", height=0)


def scroll_top(page):
    """화면이 바뀐 실행에서만 스크롤을 맨 위로 올린다(같은 화면 안의 재실행은 위치 유지).
    ss.scroll_anchor가 있으면(예: 알레르기 '고르기' 버튼) 맨 위 대신 그 위치로 한 번만 이동한다."""
    anchor = ss.pop("scroll_anchor", None)
    if anchor:
        ss._last_page = page
        scroll_to(anchor)
        return
    if ss.get("_last_page") == page:
        return
    ss._last_page = page
    components.html("""<script>setTimeout(function(){try{var d=window.parent.document;
var m=d.querySelector('[data-testid="stMain"]')||d.querySelector('section.main');if(m){m.scrollTo({top:0});}
window.parent.scrollTo(0,0);}catch(e){}},60);</script>""", height=0)
