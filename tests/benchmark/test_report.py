import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("report", Path(__file__).resolve().parents[2] / "scripts/report_main_live.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

class ReportTests(unittest.TestCase):
    def test_percentiles_keep_outlier(self):
        self.assertEqual(report.p95([100] * 18 + [8000]), 8000)
        self.assertEqual(report.median([100, 300]), 200)
        self.assertIsNone(report.p95([]))

    def test_interrupted_reply_excluded_and_confirmation_separate(self):
        call = dict(scenario="interruption", round=1, interruptedTurn="old",
                    latency=[dict(turnId=t, scenario=k, lastWordToPlaybackMs=1000)
                             for t, k in [("old", "readback"), ("new", "readback"), ("yes", "confirmation")]])
        rows, playback = report.summarize([call])
        self.assertEqual([r["kind"] for r in rows], ["corrected_readback", "confirmation"])
        self.assertEqual(playback, [])


class ClarificationTests(unittest.TestCase):
    def test_questions_are_separate_from_verified_readback(self):
        calls = [dict(scenario="recovery_date", round=1, latency=[
            dict(turnId="question", scenario="correction", lastWordToPlaybackMs=2000),
            dict(turnId="answer", scenario="correction", lastWordToPlaybackMs=3000)],
            wire=[dict(type="booking_question", turn_id="question"),
                  dict(type="booking_readback", turn_id="answer")])]
        rows, _ = report.summarize(calls)
        self.assertEqual([r["kind"] for r in rows], ["clarification", "recovery_date_readback"])

if __name__ == "__main__":
    unittest.main()
