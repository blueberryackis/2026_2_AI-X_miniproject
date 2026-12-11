"""e약은요 하이브리드 조회: 정적 데이터(CSV/JSON) → 로컬 캐시(drugs_cache.json) → 실시간 API(마지막 수단).

조회 순서
  1) drugs_static.csv / drugs_static.json  (공공데이터포털에서 받은 e약은요 파일, 배포물에 포함·읽기 전용)
  2) drugs_cache.json                      (이 앱이 API로 한 번 받은 결과를 자동 저장 = write-through)
  3) 실시간 API                             (1·2에 없고, 키가 있고, 같은 검색어로 이미 실패한 적이 없을 때만)
로컬에서 찾으면 API는 호출하지 않는다. '최신 정보로 다시 확인'을 눌렀을 때만 force_live=True로 강제 호출한다.
정적 파일 컬럼/키는 e약은요 응답 필드와 같다: itemName, entpName, itemSeq, efcyQesitm, useMethodQesitm, atpnWarnQesitm,
atpnQesitm, intrcQesitm, seQesitm, depositMethodQesitm, itemImage
"""
import csv
import json
import os
import re

from data import API_FIELDS, BUILTIN_DB
from utils import (DrugApiError, cache_items, clean_text, drug_api_key, easy_drug_page, easy_drug_search, safe_image_url,
                   save_cache_items, ss)

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC_CSV, STATIC_JSON = os.path.join(BASE, "drugs_static.csv"), os.path.join(BASE, "drugs_static.json")
SRC_LABEL = {"static": "정적 데이터", "cache": "로컬 캐시", "api": "실시간 API", "none": "결과 없음"}
_STATIC_MEMO = {}


def norm(s):
    return re.sub(r"[\s()\[\]·\-_/,]", "", str(s or "")).lower()


def _clean_item(raw):
    return {k: (str(raw.get(k) or "").strip() if k == "itemImage" else clean_text(raw.get(k))) for k in API_FIELDS}


def _mtimes():
    return tuple(os.path.getmtime(p) if os.path.exists(p) else 0.0 for p in (STATIC_CSV, STATIC_JSON))


def load_static():
    """정적 파일을 읽어 e약은요 형태의 항목 리스트로 반환(파일 수정 시각이 바뀌면 다시 읽음). 파일이 없으면 빈 리스트."""
    sig = _mtimes()
    if sig in _STATIC_MEMO:
        return _STATIC_MEMO[sig]
    items = []
    try:
        if os.path.exists(STATIC_CSV):
            with open(STATIC_CSV, encoding="utf-8-sig", newline="") as f:
                items += [_clean_item(r) for r in csv.DictReader(f)]
        if os.path.exists(STATIC_JSON):
            with open(STATIC_JSON, encoding="utf-8") as f:
                data = json.load(f)
            items += [_clean_item(r) for r in (data.get("items", []) if isinstance(data, dict) else data)]
    except (OSError, ValueError, csv.Error):
        pass  # 깨진 파일이 앱을 멈추지 않게 한다 → 다음 계층으로
    items = [i for i in items if i["itemName"]]
    _STATIC_MEMO.clear()
    _STATIC_MEMO[sig] = items
    return items


def _match(it, q_item, q_entp):
    return (not q_item or norm(q_item) in norm(it["itemName"])) and (not q_entp or norm(q_entp) in norm(it["entpName"]))


def local_search(q_item="", q_entp="", limit=10):
    """(항목 리스트, 'static'|'cache'|'none'). 같은 품목(itemSeq/이름)은 캐시보다 정적 데이터를 우선한다."""
    if not norm(q_item) and not norm(q_entp):
        return [], "none"
    seen, hits, origin = set(), [], "none"
    cached = [_clean_item(v["api"]) for v in cache_items().values() if v.get("api")]
    for src, pool in (("static", load_static()), ("cache", cached)):
        for it in pool:
            ident = it["itemSeq"] or norm(it["itemName"])
            if ident in seen or not _match(it, q_item, q_entp):
                continue
            seen.add(ident)
            hits.append(it)
            origin = origin if origin != "none" else src
    return hits[:limit], origin


def hybrid_search(q_item="", q_entp="", force_live=False, limit=10):
    """{'items': [...], 'total': n, 'source': 'static'|'cache'|'api'|'none', 'note': str}.
    DrugApiError는 '로컬에도 없고 API도 실패했을 때'만 올린다(호출하는 쪽에서 내장 DB 안내)."""
    q_item, q_entp = (q_item or "").strip(), (q_entp or "").strip()
    if not q_item and not q_entp:
        raise DrugApiError("제품명이나 업체명을 입력해 주세요.")
    if not force_live:
        hits, origin = local_search(q_item, q_entp, limit)
        if hits:
            return {"items": hits, "total": len(hits), "source": origin, "note": "API 호출 없이 로컬 데이터에서 찾았어요."}
    miss_key = f"{norm(q_item)}|{norm(q_entp)}"
    misses = ss.setdefault("api_miss", set())
    if not force_live and miss_key in misses:
        return {"items": [], "total": 0, "source": "none", "note": "이전에 API에서도 찾지 못한 검색어예요. 철자를 바꾸거나 '최신 정보로 다시 확인'을 눌러 보세요."}
    if not drug_api_key():
        return {"items": [], "total": 0, "source": "none",
                "note": "로컬 데이터에 없어요. ServiceKey를 설정하면 e약은요 API로 이어서 찾아요. 내장 DB 탭도 확인해 보세요."}
    res = easy_drug_search(q_item, q_entp, rows=limit)  # 실패 시 DrugApiError
    if res["items"]:
        save_cache_items({(it["itemSeq"] or it["itemName"]): {"link": None, "api": it, "auto": True} for it in res["items"]})
    else:
        misses.add(miss_key)
    return {"items": res["items"], "total": res["total"], "source": "api" if res["items"] else "none",
            "note": "실시간 API 결과를 로컬 캐시에 저장했어요." if res["items"] else "API에서도 결과가 없어요."}


# =========================================================
# [수정 4] 신규 약품 수집: 기존 DB(내장 + 정적 + 로컬 캐시)에 없는 약만 목표 개수만큼 모은다
# =========================================================
NEW_TARGET = 38


def known_identifiers():
    """기존 DB에 이미 있는 약의 식별 기준: (품목기준코드 집합, 정규화한 약품명 집합)."""
    seqs, names = set(), set()

    def add(seq, name):
        if seq:
            seqs.add(str(seq).strip())
        if name:
            names.add(norm(name))
            names.add(norm(str(name).split("(")[0]))  # '타이레놀정500mg(...)' → 앞부분도 같은 약으로 본다

    for d in BUILTIN_DB:
        add(d.get("item_seq"), d["name"])
    for it in load_static():
        add(it["itemSeq"], it["itemName"])
    for v in cache_items().values():
        api = v.get("api") or {}
        add(api.get("itemSeq"), api.get("itemName"))
    return seqs, names


def collect_new_drugs(target=NEW_TARGET, rows=100, max_pages=60, fetch=None):
    """e약은요 목록을 페이지 순서로 읽으며 기존 DB·이번 수집분과 겹치지 않는 약을 target개 모은다.
    - 중복 판정: 품목기준코드(itemSeq) 우선, 코드가 없으면 정규화한 약품명
    - 중간에 API 오류가 나면 그때까지 모은 것은 저장하고 note에 알린다(하나도 못 모았으면 DrugApiError)
    - 모은 약은 이미지 URL(itemImage)까지 drugs_cache.json(실패 시 세션 메모리)에 저장한다
    반환: {"items": [...], "scanned": n, "duplicates": n, "pages": n, "reached": bool, "note": str}"""
    fetch = fetch or (lambda page: easy_drug_page(page, rows))
    seqs, names = known_identifiers()
    found, scanned, dups, pages, error = [], 0, 0, 0, ""
    for page in range(1, max_pages + 1):
        try:
            res = fetch(page)
        except DrugApiError as e:
            error = str(e)
            break
        pages += 1
        items = res.get("items") or []
        if not items:
            break
        for raw in items:
            it = _clean_item(raw)
            it["itemImage"] = safe_image_url(it["itemImage"])
            scanned += 1
            nm = norm(it["itemName"])
            if not it["itemName"] or (it["itemSeq"] and it["itemSeq"] in seqs) or nm in names:
                dups += 1
                continue
            found.append(it)
            if it["itemSeq"]:
                seqs.add(it["itemSeq"])
            names.add(nm)
            if len(found) >= target:
                break
        total = res.get("total")
        if len(found) >= target or (total is not None and page * rows >= int(total)):
            break
    if not found and error:
        raise DrugApiError(error)
    if found:
        save_cache_items({(it["itemSeq"] or it["itemName"]): {"link": None, "api": it, "auto": True} for it in found})
    reached = len(found) >= target
    note = (f"신규 {len(found)}개를 수집했어요(검사 {scanned}건 · 중복 제외 {dups}건 · {pages}페이지)."
            + ("" if reached else f" 목표 {target}개에는 {target - len(found)}개 모자라요." + (f" ({error})" if error else "")))
    return {"items": found, "scanned": scanned, "duplicates": dups, "pages": pages, "reached": reached, "note": note}
