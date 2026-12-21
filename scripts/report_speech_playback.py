
import json
import math
import statistics
import sys
from pathlib import Path


def replies(calls):
    for call_index, call in enumerate(calls, 1):
        scheduled = [s for s in call['schedule'] if s['rate'] == 24000]
        turns = list(dict.fromkeys(s['turnId'] for s in scheduled))
        for index, turn_id in enumerate(turns):
            sources = [s for s in scheduled if s['turnId'] == turn_id]
            gaps = [(b['when'] - a['when'] - a['duration']) * 1000
                    for a, b in zip(sources, sources[1:])]
            arrivals = [a for a in call['arrivals'] if a['turnId'] == turn_id]
            first_packet = arrivals[0]
            received_ms = sum(a['duration'] for a in arrivals) * 1000
            scheduled_ms = sum(s['duration'] for s in sources) * 1000
            if abs(received_ms - scheduled_ms) > 1000 / 24000:
                raise ValueError("Received and scheduled PCM lengths differ")

            first = sources[0]
            latency = next((s for s in call['latency'] if s['turnId'] == turn_id), {})
            yield {
                'condition': call['condition'], 'call': call_index,
                'reply': 'readback' if index == 0 else 'confirmation',
                'chunks': len(sources), 'received_audio_ms': received_ms, 'scheduled_audio_ms': scheduled_ms, 'gaps_over_5ms': sum(g > 5 for g in gaps),
                'total_gap_ms': sum(g for g in gaps if g > 5),
                'max_gap_ms': max([0, *gaps]), 'overlaps': sum(g < -0.01 for g in gaps),
                'onset_ms': first['requestedAt'] + (first['when'] - first['contextAt']) * 1000 - first_packet['at'],
                'last_word_to_playback_ms': latency.get('lastWordToPlaybackMs'),
            }


def table(rows):
    lines = [
        '| Mode | Replies | Chunks | Gaps >5 ms | Total gap ms | Largest gap ms | Median onset ms | p95 onset ms |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for condition in dict.fromkeys(r['condition'] for r in rows):
        group = [r for r in rows if r['condition'] == condition]
        onset = sorted(r['onset_ms'] for r in group)
        values = [condition, len(group), sum(r['chunks'] for r in group),
                  sum(r['gaps_over_5ms'] for r in group),
                  round(sum(r['total_gap_ms'] for r in group), 1),
                  round(max(r['max_gap_ms'] for r in group), 1),
                  round(statistics.median(onset), 1),
                  round(onset[math.ceil(0.95 * len(onset)) - 1], 1)]
        lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return '\n'.join(lines)


if __name__ == '__main__':
    calls = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding='utf8').splitlines() if line.strip()]
    rows = list(replies(calls))
    print(table(rows))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(rows, indent=2), encoding='utf8')
