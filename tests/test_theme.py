"""테마 테스트 (v6.1.2): 분홍 테마 제거 → 기본(그린) 단일 테마만 남는다."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import ui_components as U  # noqa: E402
from utils import DEFAULT_SETTINGS, THEME_ORIGINAL  # noqa: E402


class ThemeRemovedTests(unittest.TestCase):
    def test_only_original_theme_exists(self):
        self.assertEqual(THEME_ORIGINAL, "green")
        self.assertFalse(hasattr(U, "PINK_CSS"))
        self.assertFalse(hasattr(U, "theme_picker"))

    def test_css_is_single_source(self):
        self.assertEqual(U.theme_css(), U.CSS)
        self.assertEqual(U.current_theme(), THEME_ORIGINAL)

    def test_default_theme_is_original(self):
        self.assertEqual(DEFAULT_SETTINGS["theme"], THEME_ORIGINAL)

    def test_no_pink_hex_in_css(self):
        # 분홍 테마 전용 색(F0628F 계열)이 기본 CSS에 남아 있으면 안 된다
        for hexcode in ("#F0628F", "#FDEBF2", "#B83A65"):
            self.assertNotIn(hexcode, U.CSS)


if __name__ == "__main__":
    unittest.main()
