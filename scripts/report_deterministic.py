"""Aggregate paired deterministic-update results without publishing raw transcripts."""
import json
import statistics
import sys
from pathlib import Path

from report_main_live import summarize, p95


def stats(values):
    return {"n": len(values), "median_ms": statistics.median(values) if values else None,
            "p95_ms": p95(values)}


def compare(calls):
    result = {}
    for label in sorted({c.get("configuration", "baseline") for c in calls}):
        selected = [c for c in calls if c.get("configuration", "baseline") == label]
        rows, playback = summarize(selected)
        readbacks = [s for s in rows if s["kind"] not in ("confirmation", "clarification")]
        markers = [e for c in selected for e in c.get("wire", [])
                   if e.get("type") == "extraction_timing"]
        result[label] = {
            "calls": len(selected), "passed": sum(c["status"] == "passed" for c in selected),
            "failed": sum(c["status"] != "passed" for c in selected),
            "readback": stats([s["lastWordToPlaybackMs"] for s in readbacks]),
            "confirmation": stats([s["lastWordToPlaybackMs"] for s in rows if s["kind"] == "confirmation"]),
            "readback_extraction": stats([s["extractionMs"] for s in readbacks if s.get("extractionMs") is not None]),
            "by_scenario": {scenario: stats([s["lastWordToPlaybackMs"] for s in readbacks if s["callScenario"] == scenario])
                            for scenario in sorted({c["scenario"] for c in selected})},
            "by_startup_order": {temperature: stats([s["lastWordToPlaybackMs"] for s in readbacks if s["temperature"] == temperature])
                                 for temperature in ("cold", "warm")},
            "rule_attempts": len(markers),
            "rule_hits": sum(m["method"] == "deterministic" for m in markers),
            "fallbacks": sum(m["method"] == "fallback" for m in markers),
            "scheduled_gaps": sum(s["gaps"] for s in playback),
        }
    return result


if __name__ == "__main__":
    calls = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    report = json.dumps(compare(calls), indent=2)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(report + "\n")
    print(report)
