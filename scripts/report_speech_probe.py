"""Summarize speculative-speech feasibility without treating bounds as savings."""
import json
import statistics
import sys
from collections import Counter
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
        readback_turns = {e["turn_id"] for c in group for e in c.get("wire", [])
                          if e.get("type") == "booking_readback"}
        readbacks = [r for r in rows if r["turnId"] in readback_turns]
        probes = [e for c in group for e in c.get("wire", []) if e.get("type") == "speech_probe"]
        by_turn = {e["turn_id"]: e for e in probes}
        drafts = [e for c in group for e in c.get("wire", []) if e.get("type") == "draft_timing"]
        bounds = [min(by_turn.get(r["turnId"], {}).get("overlap_ms", 0), r.get("firstAudioMs") or 0)
                  if by_turn.get(r["turnId"], {}).get("matched") else 0 for r in readbacks]
        output[label] = {
            "attempts": len(group), "passed": sum(c["status"] == "passed" for c in group),
            "failed": sum(c["status"] != "passed" for c in group),
            "readback": stats([r["lastWordToPlaybackMs"] for r in readbacks]),
            "confirmation": stats([r["lastWordToPlaybackMs"] for r in rows if r["kind"] == "confirmation"]),
            "first_audio": stats([r["firstAudioMs"] for r in readbacks if r.get("firstAudioMs") is not None]),
            "readback_by_startup_order": {
                t: stats([r["lastWordToPlaybackMs"] for r in readbacks if r["temperature"] == t])
                for t in ("cold", "warm")},
            "candidate_checks": len(probes), "matching_checks": sum(e["matched"] for e in probes),
            "offered": sum(e["offered"] for e in probes),
            "discarded": sum(e["discarded"] for e in probes),
            "interim_revisions": sum(e.get("revisions", 0) for e in probes),
            "deterministic_eligible_revisions": sum(e.get("eligible_revisions", 0) for e in probes),
            "reasons": dict(Counter(e["reason"] for e in probes)),
            "matching_overlap": stats([e["overlap_ms"] for e in probes if e["matched"]]),
            "optimistic_hidden_startup_bound": stats(bounds) if probes else None,
            "provisional_requests": sum(e["speculative_calls"] for e in drafts),
            "provisional_reuses": sum(bool(e["hit"]) for e in drafts),
        }
    return output


if __name__ == "__main__":
    calls = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    data = json.dumps(report(calls), indent=2)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(data + "\n")
    print(data)
