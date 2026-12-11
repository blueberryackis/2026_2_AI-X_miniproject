"""v6.1.0 — ① 테마 토큰 ② LLM 우선·폴백 구분 ③ 홈 '외 N개' 요약 로직 테스트 (fake_streamlit, 네트워크 없음)."""
import os
import re
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import fake_streamlit  # noqa: E402

fake_streamlit.install()
import requests  # noqa: E402

import engine as E  # noqa: E402
import family_profiles as FP  # noqa: E402
import ui_components as U  # noqa: E402
import utils as UT  # noqa: E402
from utils import ss  # noqa: E402


def fresh():
    ss.clear()
    UT.init_state()
    FP.init()


def resp(code=200, body=None):
    r = MagicMock(status_code=code)
    r.json.return_value = body if body is not None else {}
    return r


GEMINI_OK = {"candidates": [{"content": {"parts": [{"text": "지르텍은 졸릴 수 있어요. 커피는 시간 간격을 두세요."}]}}]}


class DoseTitleTests(unittest.TestCase):
    def setUp(self):
        fresh()

    def meds(self, n):
        return [{"id": i + 1, "name": ["지르텍정", "타이레놀정", "비타민D정", "오메가3"][i], "times": ["08:00"]} for i in range(n)]

    def test_one_med_shows_name_only(self):
        m = self.meds(1)
        self.assertEqual(UT.dose_title(m, m[0]), "지르텍정")

    def test_two_meds(self):
        m = self.meds(2)
        self.assertEqual(UT.dose_title(m, m[0]), "지르텍정 외 1개")

    def test_three_meds_and_other_pick(self):
        m = self.meds(3)
        self.assertEqual(UT.dose_title(m, m[0]), "지르텍정 외 2개")
        self.assertEqual(UT.dose_title(m, m[1]), "타이레놀정 외 2개")  # 대표 약이 다음 복용 약이어도 나머지 개수는 같다

    def test_med_without_times_is_not_counted(self):
        m = self.meds(2)
        m[1]["times"] = []
        self.assertEqual(UT.dose_title(m, m[0]), "지르텍정")


class LLMRoutingTests(unittest.TestCase):
    def setUp(self):
        fresh()
        ss.settings.update(consent=True, api_key_gemini="k-test", provider="Gemini (무료 티어)")
        ss.llm_cooldown_until = 0

    def ask(self, post):
        with patch.object(E.requests, "post", post):
            return E.answer_ex("약 먹고 커피 마셔도 돼?")

    def test_api_configured_uses_llm(self):
        post = MagicMock(return_value=resp(200, GEMINI_OK))
        r = self.ask(post)
        self.assertEqual((r["mode"], r["kind"]), ("llm", ""))
        self.assertIn("지르텍은 졸릴 수 있어요", r["text"])
        self.assertTrue(r["source"].startswith("🤖 LLM 응답"))
        post.assert_called_once()

    def test_context_has_meds_allergy_and_question(self):
        UT.add_med(UT.get_entry("타이레놀정500mg"), ["08:00"], 20)
        ss.allergies.append({"id": 1, "name": "페니실린", "kind": "약물", "reaction": "발진", "severity": "심함", "memo": ""})
        post = MagicMock(return_value=resp(200, GEMINI_OK))
        self.ask(post)
        payload = post.call_args.kwargs["json"]
        sysmsg = payload["systemInstruction"]["parts"][0]["text"]
        self.assertIn("타이레놀", sysmsg)
        self.assertIn("페니실린", sysmsg)
        self.assertEqual(payload["contents"][-1]["parts"][0]["text"], "약 먹고 커피 마셔도 돼?")

    def test_no_key_falls_back(self):
        ss.settings["api_key_gemini"] = ""
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            with patch("config.server_key", return_value=""):
                post = MagicMock()
                r = self.ask(post)
        self.assertEqual((r["mode"], r["kind"]), ("rule", "no_key"))
        self.assertTrue(r["source"].startswith("📋 규칙 기반 폴백"))
        post.assert_not_called()

    def test_consent_missing_falls_back_with_reason(self):
        ss.settings["consent"] = False
        r = self.ask(MagicMock())
        self.assertEqual((r["mode"], r["kind"]), ("rule", "consent"))

    def test_provider_off_falls_back(self):
        ss.settings["provider"] = "사용 안 함 (규칙 기반)"
        self.assertEqual(self.ask(MagicMock())["kind"], "off")

    def test_timeout_falls_back(self):
        r = self.ask(MagicMock(side_effect=requests.exceptions.Timeout()))
        self.assertEqual((r["mode"], r["kind"]), ("rule", "timeout"))
        self.assertIn("시간 초과", r["source"])

    def test_connection_error_falls_back(self):
        r = self.ask(MagicMock(side_effect=requests.exceptions.ConnectionError()))
        self.assertEqual((r["mode"], r["kind"]), ("rule", "network"))

    def test_http_error_and_rate_limit(self):
        self.assertEqual(self.ask(MagicMock(return_value=resp(500)))["kind"], "http")
        r = self.ask(MagicMock(return_value=resp(429)))
        self.assertEqual((r["mode"], r["kind"]), ("rule", "limit"))
        self.assertGreater(ss.llm_cooldown_until, 0)
        self.assertEqual(self.ask(MagicMock())["kind"], "cooldown")  # 쿨다운 중엔 호출하지 않고 폴백

    def test_empty_response_falls_back(self):
        r = self.ask(MagicMock(return_value=resp(200, {"candidates": [{"content": {"parts": [{"text": " "}]}}]})))
        self.assertEqual((r["mode"], r["kind"]), ("rule", "empty"))

    def test_emergency_keeps_notice_and_still_uses_llm(self):
        with patch.object(E.requests, "post", MagicMock(return_value=resp(200, GEMINI_OK))):
            r = E.answer_ex("숨쉬기 힘들어요")
        self.assertEqual(r["mode"], "llm")
        self.assertTrue(r["text"].startswith("🚨"))

    def test_handle_question_records_mode(self):
        spin = patch.object(E.st, "spinner", MagicMock(), create=True)  # fake streamlit에는 spinner가 없다
        spin.start(); self.addCleanup(spin.stop)
        with patch.object(E.requests, "post", MagicMock(return_value=resp(200, GEMINI_OK))):
            E.handle_question("귤 먹어도 돼?")
        last = ss.chat_history[-1]
        self.assertEqual((last["mode"], ss.llm_last["mode"]), ("llm", "llm"))
        with patch.object(E.requests, "post", MagicMock(return_value=resp(500))):
            E.handle_question("귤 먹어도 돼?")
        self.assertEqual(ss.chat_history[-1]["mode"], "rule")

    def test_answer_tuple_compat(self):
        with patch.object(E.requests, "post", MagicMock(return_value=resp(200, GEMINI_OK))):
            text, source = E.answer("귤 먹어도 돼?")
        self.assertIn("🤖", source)


class ThemeTokenTests(unittest.TestCase):
    css = U.CSS
    # 버튼·배지·칩 규칙 안에 하드코딩 헥스 색이 없어야 한다(테마 변수만 사용)
    def rules(self, needle):
        return [l for l in self.css.split("\n") if needle in l]

    def test_primary_buttons_use_tokens_including_form_submit(self):
        joined = " ".join(self.rules("stBaseButton-primary") + self.rules("stBaseButton-secondary"))
        self.assertIn("stBaseButton-primaryFormSubmit", joined)
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{3,6}\b", joined))

    def test_badges_and_chips_have_no_hex(self):
        for l in self.rules(".chip") + self.rules(".badge"):
            if l.strip().startswith("/*"):
                continue
            self.assertIsNone(re.search(r"#[0-9A-Fa-f]{3,6}\b", l), l)

    def test_native_widgets_bridged_to_accent(self):
        for sel in ("stTab", "SelectionIndicator", "stMultiSelectTagsContainer", "stCheckbox", "stExpander\"] summary"):
            self.assertIn(sel, self.css)


if __name__ == "__main__":
    unittest.main()
