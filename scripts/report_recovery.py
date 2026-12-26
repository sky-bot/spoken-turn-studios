"""Summarize live clarification recovery without including caller transcripts."""
import json
import statistics
import sys
from pathlib import Path
from report_main_live import summarize, p95


def stats(values):
    return {"n": len(values), "median_ms": statistics.median(values) if values else None,
            "p95_ms": p95(values)}


def report(calls):
    output = {}
    for label in sorted({c["configuration"] for c in calls}):
        group = [c for c in calls if c["configuration"] == label]
        rows, _ = summarize(group)
        scenarios = {}
        for name in sorted({c["scenario"] for c in group}):
            cases = [c for c in group if c["scenario"] == name]
            scenarios[name] = {"attempts": len(cases),
                               "passed": sum(c["status"] == "passed" for c in cases)}
        output[label] = {
            "attempts": len(group),
            "passed": sum(c["status"] == "passed" for c in group),
            "failed": sum(c["status"] != "passed" for c in group),
            "verified_recoveries": sum(c.get("recovery", {}).get("verified", False) for c in group),
            "by_scenario": scenarios,
            "reply_latency": {
                "clarification": stats([r["lastWordToPlaybackMs"] for r in rows if r["kind"] == "clarification"]),
                "verified_readback": stats([r["lastWordToPlaybackMs"] for r in rows if r["kind"].endswith("_readback")]),
                "confirmation": stats([r["lastWordToPlaybackMs"] for r in rows if r["kind"] == "confirmation"]),
            },
        }
    return output


if __name__ == "__main__":
    calls = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    data = json.dumps(report(calls), indent=2)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(data + "\n")
    print(data)
