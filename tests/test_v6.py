"""v6 보조 로직 테스트: 졸음 안내 판정(약품 정보 기반), 로고 자산 비율, 셸 메뉴 구성."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import ui_components as U  # noqa: E402
import utils as X  # noqa: E402


class DrowsyTests(unittest.TestCase):
    def test_builtin_drowsy_drug_is_yes(self):
        self.assertEqual(U.drowsy_status(X.get_entry("지르텍정10mg")), "yes")

    def test_builtin_without_drowsy_info_is_no(self):
        self.assertEqual(U.drowsy_status(X.get_entry("훼마틴에이연질캡슐")), "no")

    def test_manual_entry_without_info_is_unknown(self):
        import drug_match as M
        self.assertEqual(U.drowsy_status(M.make_manual_entry("우리집 비타민")), "unknown")
        self.assertEqual(U.drowsy_status({"source": "사용자 입력", "tags": []}), "unknown")

    def test_text_mentions_drowsiness(self):
        self.assertEqual(U.drowsy_status({"source": "e약은요", "side_effects": "졸음, 어지러움이 나타날 수 있다"}), "yes")


class ShellTests(unittest.TestCase):
    def test_logo_is_brand_image_with_consistent_ratio(self):
        from PIL import Image
        big = Image.open(os.path.join(ROOT, "assets", "logo.png")); small = Image.open(os.path.join(ROOT, "assets", "logo_sm.png"))
        self.assertEqual((big.width, small.width), (960, 360))
        self.assertAlmostEqual(big.width / big.height, small.width / small.height, places=2)
        self.assertEqual(big.mode, "RGBA")  # 배경 투명

    def test_main_menus_exclude_scan_and_me(self):
        import app_shell as S
        self.assertEqual([m[0] for m in S.MENUS], ["복약", "상담", "알레르기", "약국"])
        self.assertEqual(S.PARENT["촬영"], "복약")

    def test_theme_css_untouched_by_shell(self):
        import app_shell as S
        self.assertNotIn("#E99AB7", S.APP_CSS)  # 새 색을 들여오지 않음
        self.assertNotIn("--accent:", S.APP_CSS)  # 색 변수 재정의 없음


if __name__ == "__main__":
    unittest.main()
