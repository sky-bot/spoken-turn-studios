import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from report_speech_probe import report

class SpeechProbeReportTests(unittest.TestCase):
    def test_missing_candidates_are_zero_bounds_and_failures_remain_counted(self):
        calls = [dict(configuration="probe", scenario="party", round=1, status="passed",
            latency=[dict(turnId="a", scenario="correction", lastWordToPlaybackMs=2000, firstAudioMs=300)],
            wire=[dict(type="booking_readback", turn_id="a"), dict(type="speech_probe", turn_id="a", matched=False, reason="no_complete_candidate",
                       overlap_ms=0, offered=0, discarded=0)]),
            dict(configuration="probe", scenario="party", round=1, status="failed")]
        result = report(calls)["probe"]
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["matching_checks"], 0)
        self.assertEqual(result["optimistic_hidden_startup_bound"]["median_ms"], 0)

    def test_hypothetical_bound_is_limited_by_measured_startup(self):
        calls = [dict(configuration="probe", scenario="party", round=1, status="passed",
            latency=[dict(turnId="a", scenario="correction", lastWordToPlaybackMs=2000, firstAudioMs=300)],
            wire=[dict(type="booking_readback", turn_id="a"), dict(type="speech_probe", turn_id="a", matched=True, reason="matched",
                       overlap_ms=600, offered=1, discarded=0)])]
        result = report(calls)["probe"]
        self.assertEqual(result["optimistic_hidden_startup_bound"]["median_ms"], 300)
