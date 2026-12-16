import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median

STAGES = (
    ("endOfTurnMs", "End of turn"),
    ("transcriptionMs", "Transcription"),
    ("extractionMs", "Extraction"),
    ("reservationWriteMs", "Reservation write"),
    ("synthesisMs", "Synthesis"),
    ("browserPlaybackMs", "Browser playback"),
    ("lastWordToPlaybackMs", "Last word to playback"),
)


def summarize(samples):
    groups = defaultdict(list)
    for sample in samples:
        key = (sample.get("model", "unspecified"), sample["mode"], sample["scenario"], sample["firstAfterRefresh"])
        groups[key].append(sample)

    rows = []
    for (model, mode, scenario, first), group in sorted(groups.items()):
        for stage, label in STAGES:
            values = sorted(sample[stage] for sample in group if sample.get(stage) is not None)
            rows.append((
                model, mode, scenario, "first" if first else "later", len(group), label, len(values),
                median(values) if values else None,
                values[math.ceil(len(values) * 0.95) - 1] if values else None,
            ))
    return rows


def display_ms(value):
    return "--" if value is None else f"{value:.1f}"


def main():
    parser = argparse.ArgumentParser(description="Summarize exported booking latency samples.")
    parser.add_argument("samples", type=Path)
    parser.add_argument("--conditions", required=True, help="Browser, model, fixture input, network, and machine notes")
    args = parser.parse_args()

    samples = json.loads(args.samples.read_text(encoding="utf-8-sig"))
    if not samples:
        parser.error("the input contains no samples")
    print(f"Conditions: {args.conditions}")
    clocks = ", ".join(f"{clock}={sum(sample['clock'] == clock for sample in samples)}"
                       for clock in sorted({sample["clock"] for sample in samples}))
    print(f"Playback clocks: {clocks}")
    print("| Model | Mode | Scenario | After refresh | Turns | Stage | Stage n | Median (ms) | p95 (ms) |")
    print("| --- | --- | --- | --- | ---: | --- | ---: | ---: | ---: |")
    for model, mode, scenario, first, turns, stage, count, ms, p95 in summarize(samples):
        print(f"| {model} | {mode} | {scenario} | {first} | {turns} | {stage} | {count}"
              f" | {display_ms(ms)} | {display_ms(p95)} |")


if __name__ == "__main__":
    main()
