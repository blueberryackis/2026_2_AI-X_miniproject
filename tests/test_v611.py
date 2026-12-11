"""5개 수정 검증: 알레르기별 증상 key · 홈 복용 주의 · 테마 보강 CSS · 신규 약 38개 수집(중복 제외)·사진 · 진료 준비 도우미 접힘."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import drug_store as DS  # noqa: E402
import ui_components as U  # noqa: E402
import utils as X  # noqa: E402
from data import BUILTIN_DB  # noqa: E402
from utils import DrugApiError  # noqa: E402

APP = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()


def make_page(start, n, total, dup_names=()):
    items = [{"itemName": f"신규약{start + i}정", "entpName": "테스트제약", "itemSeq": str(900000 + start + i), "efcyQesitm": "효능",
              "itemImage": "http://example.com/a.jpg" if i % 2 == 0 else ""} for i in range(n)]
    items += [{"itemName": nm, "entpName": "x", "itemSeq": "", "itemImage": ""} for nm in dup_names]
    return {"items": items, "total": total}


class CollectNewDrugs(unittest.TestCase):
    def setUp(self):
        X.ss["cache_overlay"] = {}
        self._orig = DS.save_cache_items
        DS.save_cache_items = lambda new: X.ss.setdefault("cache_overlay", {}).update(new) or False
        self._cache = DS.cache_items
        DS.cache_items = lambda: dict(X.ss.get("cache_overlay", {}))

    def tearDown(self):
        DS.save_cache_items, DS.cache_items = self._orig, self._cache

    def test_collects_exactly_38_unique_new_items_across_pages(self):
        dup = BUILTIN_DB[0]["name"]
        pages = {1: make_page(0, 30, 500, [dup]), 2: make_page(30, 30, 500)}
        r = DS.collect_new_drugs(38, rows=31, fetch=lambda p: pages[p])
        self.assertEqual(len(r["items"]), 38)
        self.assertTrue(r["reached"])
        self.assertEqual(len({i["itemSeq"] for i in r["items"]}), 38)
        self.assertNotIn(dup, [i["itemName"] for i in r["items"]])
        self.assertEqual((r["duplicates"], r["pages"]), (1, 2))

    def test_skips_items_already_in_cache(self):
        X.ss["cache_overlay"]["900000"] = {"link": None, "api": {"itemSeq": "900000", "itemName": "신규약0정"}}
        r = DS.collect_new_drugs(3, rows=10, fetch=lambda p: make_page(0, 10, 10))
        self.assertNotIn("900000", [i["itemSeq"] for i in r["items"]])
        self.assertEqual(len(r["items"]), 3)

    def test_stops_at_list_end_and_reports_shortfall(self):
        r = DS.collect_new_drugs(38, rows=10, fetch=lambda p: make_page(0, 5, 5))
        self.assertEqual(len(r["items"]), 5)
        self.assertFalse(r["reached"])
        self.assertIn("모자라요", r["note"])

    def test_partial_progress_kept_on_error_but_raises_if_nothing(self):
        def fetch(p):
            if p == 1:
                return make_page(0, 4, 100)
            raise DrugApiError("연결 실패")
        self.assertEqual(len(DS.collect_new_drugs(38, rows=4, fetch=fetch)["items"]), 4)
        with self.assertRaises(DrugApiError):
            DS.collect_new_drugs(38, fetch=lambda p: (_ for _ in ()).throw(DrugApiError("x")))

    def test_image_urls_are_kept_and_made_safe(self):
        r = DS.collect_new_drugs(2, rows=2, fetch=lambda p: make_page(0, 2, 2))
        self.assertTrue(r["items"][0]["itemImage"].startswith("https://"))
        self.assertEqual(r["items"][1]["itemImage"], "")
        self.assertEqual(X.safe_image_url("javascript:alert(1)"), "")
        X.ss["allergies"] = []
        self.assertEqual(U.med_title({"name": "A", "image": "", "tags": [], "ingredients": ""}).count("<img"), 0)
        self.assertIn('alt=""', U.med_title({"name": "A", "image": "http://e.com/x.png", "tags": [], "ingredients": ""}))


class ThemeAndSource(unittest.TestCase):
    def test_theme_css_pressed_states_use_only_tokens(self):
        for sel in ('aria-pressed="true"', 'stBaseButton-pillsActive', 'stBaseButton-segmented_controlActive', 'aria-checked="true"'):
            self.assertIn(sel, U.CSS)
        block = U.CSS[U.CSS.index("[수정 3] pills·segmented 보강"):U.CSS.index("/* ── 모바일")]
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}", block))  # 새로 넣은 규칙에 하드코딩 색 없음

    def test_visit_helper_never_auto_expands(self):
        self.assertIn('with st.expander("진료 준비 도우미", icon=":material/stethoscope:", expanded=False):', APP)
        self.assertNotIn("expanded=bool(ss.visit_plan)", APP)

    def test_allergy_widget_keys_are_per_item(self):
        self.assertIn("def akey(prefix, a):", APP)
        self.assertNotIn('key=f"ed_rx_{i}"', APP)
        self.assertNotIn("새로 고르는 항목에 함께 저장할 반응·정도", APP)

    def test_home_notes_include_allergy_conflicts_with_fallback(self):
        self.assertIn("alg_notes = [", APP)
        self.assertIn("except Exception:\n        alg_notes = []", APP)


if __name__ == "__main__":
    unittest.main()
