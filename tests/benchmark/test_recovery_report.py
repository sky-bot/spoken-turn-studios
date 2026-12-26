import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from report_recovery import report


class RecoveryReportTests(unittest.TestCase):
    def test_failed_attempts_remain_visible_and_questions_are_not_readbacks(self):
        calls = [
            dict(configuration="fixed", scenario="recovery_date", round=1,
                 status="passed", recovery={"verified": True},
                 latency=[dict(turnId="q", scenario="correction", lastWordToPlaybackMs=1000),
                          dict(turnId="r", scenario="correction", lastWordToPlaybackMs=2000)],
                 wire=[dict(type="booking_question", turn_id="q"),
                       dict(type="booking_readback", turn_id="r")]),
            dict(configuration="fixed", scenario="recovery_date", round=1, status="failed")]
        row = report(calls)["fixed"]
        self.assertEqual((row["attempts"], row["passed"], row["failed"]), (2, 1, 1))
        self.assertEqual(row["verified_recoveries"], 1)
        self.assertEqual(row["reply_latency"]["clarification"]["median_ms"], 1000)
        self.assertEqual(row["reply_latency"]["verified_readback"]["median_ms"], 2000)


if __name__ == "__main__":
    unittest.main()
