"""v6.0.8 — 가족 구성원 추가 · 가족 복약 현황(Yes/No) · 스마트워치 탭 로직 테스트 (Streamlit 없이 fake_streamlit으로 검증)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import family_profiles as FP  # noqa: E402
import friends as FR  # noqa: E402
import utils as U  # noqa: E402
import watch_view as WV  # noqa: E402


class FriendsTests(unittest.TestCase):
    def setUp(self):
        U.ss.clear()
        U.init_state()
        FP.init()
        FR.init()

    def test_add_trims_and_lists(self):
        ok, _ = FR.add("  큰   딸 ")
        self.assertTrue(ok)
        self.assertEqual([f["nickname"] for f in U.ss.friends], ["큰 딸"])

    def test_rejects_empty_duplicate_long_and_own_name(self):
        self.assertFalse(FR.add("   ")[0])
        self.assertTrue(FR.add("Mina")[0])
        self.assertFalse(FR.add("mina")[0])          # 대소문자 무시 중복
        self.assertFalse(FR.add("익명")[0])           # 본인(활성 프로필) 이름과 겹침
        self.assertFalse(FR.add("가" * (FR.MAX_LEN + 1))[0])
        self.assertEqual(len(U.ss.friends), 1)

    def test_max_members(self):
        for i in range(FR.MAX_MEMBERS):
            self.assertTrue(FR.add(f"친구{i}")[0])
        self.assertFalse(FR.add("하나더")[0])

    def test_ids_not_reused_after_remove(self):
        FR.add("가"); FR.add("나")
        FR.remove(1)
        FR.add("다")
        self.assertEqual([f["id"] for f in U.ss.friends], [2, 3])

    def test_taken_today_resets_next_day(self):
        FR.add("큰딸")
        fid = U.ss.friends[0]["id"]
        self.assertFalse(FR.is_taken(U.ss.friends[0]))
        FR.set_taken(fid, True)
        self.assertTrue(FR.is_taken(U.ss.friends[0]))
        U.ss.day_key = "2999-01-01"                    # 하루가 바뀐 상황
        self.assertFalse(FR.is_taken(U.ss.friends[0]))
        U.ss.day_key = None
        FR.set_taken(fid, False)
        self.assertFalse(FR.is_taken(U.ss.friends[0]))

    def test_my_row_yes_only_when_all_slots_done(self):
        self.assertFalse(FR.my_row()["taken"])         # 약 없음 → No
        U.add_med(U.get_entry("타이레놀정500mg"), ["08:00", "20:00"], 20)
        mid = U.ss.meds[-1]["id"]
        U.set_slot(mid, "08:00", True, quiet=True)
        self.assertFalse(FR.my_row()["taken"])         # 일부만 → No
        U.set_slot(mid, "20:00", True, quiet=True)
        self.assertTrue(FR.my_row()["taken"])          # 전부 → Yes

    def test_rows_order_me_first(self):
        FR.add("큰딸")
        r = FR.rows()
        self.assertTrue(r[0]["mine"])
        self.assertEqual([x["name"] for x in r[1:]], ["큰딸"])


class WatchTests(unittest.TestCase):
    def setUp(self):
        U.ss.clear()
        U.init_state()
        FP.init()

    def test_unregistered_by_default(self):
        self.assertFalse(WV.registered())
        self.assertEqual(WV.NOT_REGISTERED, "스마트기기가 등록되어 있지 않습니다.")

    def test_four_cells_match_design(self):
        t = WV.tiles(WV.data())
        self.assertEqual([x[1] for x in t], ["워치 연결", "체온", "심박수", "활동량"])
        self.assertEqual([x[2] for x in t], ["연결됨", "36.5 °C", "72 bpm", "4,250 걸음"])
        self.assertEqual([x[3] for x in t][1:], ["정상", "정상", "활동 보통"])

    def test_connect_syncs_and_disconnect(self):
        WV.connect()
        self.assertTrue(WV.registered())
        self.assertRegex(WV.data()["synced"], r"^\d{2}:\d{2}$")
        WV.disconnect()
        self.assertFalse(WV.registered())

    def test_sync_keeps_normal_range_and_steps_grow(self):
        WV.connect()
        before = WV.data()["steps"]
        WV.sync()
        d = WV.data()
        self.assertGreater(d["steps"], before)
        self.assertEqual(WV.temp_status(d["temp"])[0], "정상")
        self.assertEqual(WV.hr_status(d["hr"])[0], "정상")

    def test_status_labels(self):
        self.assertEqual(WV.temp_status(37.5)[0], "미열")
        self.assertEqual(WV.temp_status(38.2)[0], "발열")
        self.assertEqual(WV.hr_status(110)[0], "높음")
        self.assertEqual(WV.steps_status(500)[0], "활동 적음")
        self.assertEqual(WV.steps_status(9000)[0], "활동 많음")

    def test_watch_data_is_per_profile(self):
        FP._blank  # 프로필 2는 테스트 안에서만 만든다(v6.1.2: 기본은 익명 1명)
        U.ss.family_profiles["2"] = FP._blank("가족2", "테스트", None)
        FP.switch("2")
        WV.connect()
        WV.data()["hr"] = 99
        FP.switch("1")
        self.assertFalse(WV.registered())
        FP.switch("2")
        self.assertEqual(WV.data()["hr"], 99)


if __name__ == "__main__":
    unittest.main()
