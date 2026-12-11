"""가족 프로필 테스트 (v6.1.2: 기본은 '익명' 1명, 아빠·엄마·자녀 프리셋 없음, 닉네임 변경).
프로필 2·3·4는 테스트 안에서만 직접 만들어 전환·저장 로직을 계속 검증한다."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import family_profiles as FP  # noqa: E402
import utils as U  # noqa: E402


def add_profile(pid, name, group=None):
    """테스트용: 존재하지 않던 프로필을 만든다(화면에는 나타나지 않는 내부 데이터)."""
    U.ss.family_profiles[pid] = FP._blank(name, "테스트", group)


class FamilyDefaultTests(unittest.TestCase):
    def setUp(self):
        U.ss.clear()
        U.init_state()
        FP.init()

    def test_only_anonymous_profile_by_default(self):
        self.assertEqual(FP.present_ids(), ["1"])
        self.assertEqual(FP.label(), "익명")
        self.assertEqual(U.ss.active_profile, "1")
        self.assertEqual(U.ss.meds, [])
        self.assertEqual(U.ss.allergies, [])

    def test_no_preset_names_anywhere_in_defaults(self):
        names = [v[0] for v in FP.DEFAULT_PROFILES.values()]
        self.assertEqual(names, ["익명"])

    def test_switch_to_missing_profile_is_noop(self):
        FP.switch("2")
        FP.switch("9")
        self.assertEqual(U.ss.active_profile, "1")

    def test_switch_isolates_meds_and_keeps_them_on_return(self):
        add_profile("2", "가족2")
        U.add_med(U.get_entry("타이레놀정500mg"), ["08:00", "20:00"], 20)
        FP.switch("2")
        self.assertEqual(U.ss.meds, [])
        U.add_med(U.get_entry("지르텍정10mg"), ["20:00"], 10)
        self.assertEqual(FP.view("2")["n_meds"], 1)
        FP.switch("1")
        self.assertEqual([m["name"] for m in U.ss.meds], ["타이레놀정500mg"])
        self.assertEqual(FP.view("1")["total"], 2)

    def test_dose_log_is_per_profile(self):
        add_profile("2", "가족2")
        U.add_med(U.get_entry("타이레놀정500mg"), ["08:00"], 20)
        U.set_slot(U.ss.meds[-1]["id"], "08:00", True, quiet=True)
        self.assertEqual(FP.view("1")["done"], 1)
        FP.switch("2")
        self.assertEqual(FP.view("2")["done"], 0)
        FP.switch("1")
        self.assertEqual(FP.view("1")["done"], 1)

    def test_ids_unique_across_profiles(self):
        add_profile("2", "가족2")
        U.add_med(U.get_entry("타이레놀정500mg"), ["08:00"], 20)
        FP.switch("2")
        U.add_med(U.get_entry("지르텍정10mg"), ["20:00"], 10)
        ids = [m["id"] for m in U.ss.meds] + [m["id"] for pid, p in U.ss.family_profiles.items()
                                               if pid != U.ss.active_profile for m in p["meds"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_group_summary_sums_members(self):
        add_profile("3", "자녀A", "children")
        add_profile("4", "자녀B", "children")
        FP.switch("3")
        U.add_med(U.get_entry("지르텍정10mg"), ["20:00"], 10)
        FP.switch("4")
        U.add_med(U.get_entry("타이레놀정500mg"), ["08:00", "20:00"], 20)
        g = FP.group_view("4")
        self.assertEqual(g["label"], "자녀 그룹")
        self.assertEqual(g["total"], 3)
        self.assertIsNone(FP.group_view("1"))

    def test_reset_and_sample(self):
        FP.fill_sample("1")
        self.assertEqual(FP.view("1")["n_meds"], 3)
        self.assertEqual(len(U.ss.allergies), 1)
        FP.reset("1")
        self.assertEqual(FP.view("1")["n_meds"], 0)


class NicknameTests(unittest.TestCase):
    def setUp(self):
        U.ss.clear()
        U.init_state()
        FP.init()

    def test_change_nickname_reflects_everywhere_via_label(self):
        ok, msg = FP.set_nickname("  우리 엄마  ")
        self.assertTrue(ok)
        self.assertEqual(FP.label(), "우리 엄마")          # 화면 부제·친구 목록 '나' 표시가 모두 이 값을 쓴다
        self.assertIn("우리 엄마", msg)
        self.assertEqual(FP.view("1")["name"], "우리 엄마")

    def test_rejects_empty_and_too_long(self):
        self.assertFalse(FP.set_nickname("   ")[0])
        self.assertFalse(FP.set_nickname("가" * (FP.NICK_MAX + 1))[0])
        self.assertEqual(FP.label(), "익명")

    def test_nickname_is_per_active_profile(self):
        add_profile("2", "가족2")
        FP.set_nickname("나")
        FP.switch("2")
        self.assertEqual(FP.label(), "가족2")
        FP.switch("1")
        self.assertEqual(FP.label(), "나")


if __name__ == "__main__":
    unittest.main()
