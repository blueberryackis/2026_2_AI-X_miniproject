"""촬영·업로드 → 글자 읽기(OCR) → 약품 후보 → 검토·수정 → 복약 목록 등록 화면.

저장은 app.py의 register_form(엔트리, 키)에 맡긴다. 그래서 시간 슬롯·알림·중복 처리는 기존 한 곳에서만 일어난다.
위젯 key에는 값을 대입하지 않는다. 결과가 바뀌면 key에 버전 번호를 붙여 새 위젯을 만든다.
"""
import zlib

import streamlit as st

import config
import drug_match as M
import ui_components as U
import vision_ocr as V
from data import PROVIDERS
from utils import catalog, get_entry, resolve_key, short, ss


def _init():
    for k, v in {"scan_result": None, "scan_text": "", "scan2_ver": 0}.items():
        if k not in ss:
            ss[k] = v


def _set_result(res):
    ss.scan_result = res
    ss.scan_text = res.get("raw_text", "")
    ss.scan2_ver += 1  # 입력칸을 새로 그리도록 버전만 올린다(위젯 key 값은 직접 대입하지 않음)


def _vision_cfg():
    """AI 판독 설정. 동의 체크 → 제공자 → 키 → 공용 키 한도 순으로 확인하고, 하나라도 빠지면 None(로컬 OCR로 폴백)."""
    if not ss.settings.get("consent"):
        return None
    pid, envs, _, _ = PROVIDERS.get(ss.settings["provider"], ("off", [], [], ""))
    if pid not in V.VISION_PROVIDERS:
        return None
    key, origin = resolve_key(envs, ss.settings.get(f"api_key_{pid}", ""))
    if not key:
        return None
    limit = config.shared_llm_limit()
    if origin == config.SERVER:
        if limit and ss.llm_shared_calls >= limit:
            return None
        ss.llm_shared_calls += 1
    model = ss.settings[f"model_{pid}"]
    if model == "직접 입력":
        model = ss.settings.get(f"custom_{pid}", "")
    return {"provider": pid, "api_key": key, "model": model}


def _sample_text(entry):
    return " ".join(x for x in (entry["name"], entry.get("company", ""), entry.get("ingredients", "")) if x)


def _safety(entry):
    """알레르기·복용 조합 경고는 register_form이 저장 전에 이미 보여 주므로 여기서는 중복하지 않는다. 졸음 안내만 추가."""
    if entry.get("drowsy"):
        st.caption("🟠 졸음을 유발할 수 있는 약이에요. 운전이나 위험한 작업 전에 주의하세요.")


def render(alerts, register_form):
    _init()
    U.page_header("약품 촬영 등록", "사진의 글자를 읽어 후보를 찾고, 확인한 뒤 복약 목록에 추가해요")
    U.alert_banner(alerts)
    items, _ = catalog()
    names = [d["name"] for d in items]

    t_cam, t_up, t_sample, t_text = st.tabs(["촬영", "업로드", "샘플", "글자 직접 입력"])
    shot = t_cam.camera_input("약 포장이나 봉투를 촬영하세요")
    upload = t_up.file_uploader("사진 업로드", type=["png", "jpg", "jpeg", "webp"])
    with t_sample:
        sample = st.selectbox("샘플 약품", names, key="scan_sample_pick")
        if st.button("샘플 라벨 글자로 후보 찾기", key="scan_sample_run", use_container_width=True):
            _set_result(V.manual_result(_sample_text(get_entry(sample)), source="sample",
                                        message="샘플 약품의 라벨 정보로 찾은 결과예요."))
    with t_text:
        typed = st.text_area("라벨에 보이는 글자를 적어 주세요", key="scan_text_input",
                             placeholder="예: 타이레놀 500 아세트아미노펜")
        if st.button("글자로 후보 찾기", key="scan_text_run", use_container_width=True):
            _set_result(V.manual_result(typed))

    img = shot or upload
    if img is not None:
        raw = img.getvalue()
        with st.expander("사진 보정 옵션", icon=":material/tune:"):
            side = st.select_slider("최대 해상도(px)", options=[1024, 1600, 2048], value=1600, key="scan_side")
            contrast = st.slider("대비", 1.0, 2.0, 1.4, 0.1, key="scan_contrast")
            sharp = st.checkbox("선명하게", value=True, key="scan_sharp")
            gray = st.checkbox("흑백으로 읽기", value=False, key="scan_gray")
        st.image(raw, caption="원본 사진", width=220)
        st.caption("사진에 이름·주민등록번호·처방 정보가 보이면 자르거나 가린 뒤 올려 주세요. 사진 자체는 저장하지 않아요.")
        if st.button("글자 읽기 · 후보 찾기", type="primary", use_container_width=True, key="scan_run"):
            try:
                proc = V.preprocess(raw, max_side=side, contrast=contrast, sharpen=sharp, grayscale=gray)
            except Exception:
                proc = None
                st.error("이미지를 열 수 없어요. JPG·PNG·WEBP 파일인지 확인해 주세요.")
            if proc is not None:
                with st.spinner("글자를 읽고 있어요…"):
                    _set_result(V.read_image(proc, vision=_vision_cfg(), allow_local=True))

    res = ss.scan_result
    if res:
        if res["ok"]:
            st.caption(f"{V.SOURCE_LABEL.get(res['source'], '')} · {res['message']}")
        else:
            st.warning(res["message"])
    text = st.text_area("읽은 글자 (틀리면 고쳐 주세요)", value=ss.scan_text, key=f"wg_scan_text_{ss.scan2_ver}", height=120)
    hints = {k: (res or {}).get(k, "") for k in ("imprint", "color", "shape")}

    if text.strip():
        cands = M.score_candidates(text, items, ocr_hints=hints)
        cand_map = {c["name"]: c for c in cands}
        if cands:
            st.caption(f"후보 {len(cands)}개를 찾았어요. 위에 있을수록 가능성이 높아요.")
            options = list(cand_map) + [n for n in names if n not in cand_map]
        else:
            st.info("목록에서 맞는 약을 찾지 못했어요. 아래에서 직접 고르거나 이름을 추가해 주세요.")
            options = ["선택 안 함"] + names
        pick = st.selectbox("인식된 약품 (다르면 골라 주세요)", options, index=0, key=f"wg_scan_pick_{ss.scan2_ver}",
                            format_func=lambda n: f"{n} · {cand_map[n]['level']}" if n in cand_map else n)
        if pick != "선택 안 함":
            if pick in cand_map:
                st.caption(f"일치 근거: {' · '.join(cand_map[pick]['reasons'])} (신뢰도 {cand_map[pick]['level']})")
            entry = get_entry(pick)
            with st.container(border=True):
                st.markdown(U.med_title(entry, entry.get("company") or ""), unsafe_allow_html=True)
                st.markdown(f"**효능** {short(entry['effect'], 120) or '-'}  \n"
                            f"**복용법** {short(entry['usage'], 100) or '-'}  \n"
                            f"**음식·음료** {short(entry['intrc'], 120) or '-'}")
                U.entry_details(entry)
            _safety(entry)
            if any(m["name"] == pick for m in ss.meds):
                st.warning("이미 복약 목록에 있는 약이에요. 같은 약을 두 번 등록하지 않도록 막았어요. "
                           "복용 시각이나 개수는 '복약' 화면에서 고쳐 주세요.")
            else:
                register_form(entry, f"scan_{zlib.crc32(pick.encode())}")

    with st.expander("목록에 없는 약 직접 추가", icon=":material/edit:"):
        mname = st.text_input("약 이름", key="wg_manual_name", placeholder="예: 우리집 비타민D").strip()
        if mname and mname in names:
            st.caption("목록에 있는 약이에요. 위에서 골라 주세요.")
        elif mname and any(m["name"] == mname for m in ss.meds):
            st.warning("이미 복약 목록에 있는 약이에요.")
        elif mname:
            st.caption("효능·주의 정보가 없어요. 제품 라벨을 보고 복용 시각과 개수를 직접 확인해 주세요.")
            register_form(M.make_manual_entry(mname), f"manual_{zlib.crc32(mname.encode())}")
