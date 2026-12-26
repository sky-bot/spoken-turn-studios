import importlib.util
import sys
import unittest
from pathlib import Path

scripts = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location("deterministic_report", scripts / "report_deterministic.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class ComparisonTests(unittest.TestCase):
    def test_failed_calls_and_interrupted_rule_attempts_remain_visible(self):
        calls = [
            dict(configuration="deterministic", scenario="party", round=1, status="passed",
                 interruptedTurn="old", latency=[
                     dict(turnId="old", scenario="correction", lastWordToPlaybackMs=3000, extractionMs=1000),
                     dict(turnId="new", scenario="correction", lastWordToPlaybackMs=1800, extractionMs=.1)],
                 wire=[dict(type="extraction_timing", method="fallback"),
                       dict(type="extraction_timing", method="deterministic")]),
            dict(configuration="deterministic", scenario="time", round=1, status="failed")]
        result = report.compare(calls)["deterministic"]
        self.assertEqual(result["calls"], 2)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["readback"]["n"], 1)
        self.assertEqual(result["readback"]["median_ms"], 1800)
        self.assertEqual(result["rule_attempts"], 2)
        self.assertEqual(result["rule_hits"], 1)
        self.assertEqual(result["fallbacks"], 1)


if __name__ == "__main__":
    unittest.main()
