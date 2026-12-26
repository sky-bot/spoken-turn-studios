
import json
import math
import statistics
import sys
from pathlib import Path

def median(values):
    return statistics.median(values) if values else None

def p95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1] if values else None

def summarize(calls):
    samples, playback = [], []
    for call in calls:
        for sample in call.get('latency', []):
            if sample['turnId'] == call.get('interruptedTurn'):
                continue
            row = dict(sample, callScenario=call['scenario'], round=call['round'], configuration=call.get('configuration', 'baseline'), temperature=call.get('temperature', 'unknown'))
            row['kind'] = 'confirmation' if sample['scenario'] == 'confirmation' else ('corrected_readback' if call['scenario'] == 'interruption' else call['scenario'] + '_readback')
            components = [sample.get(k) or 0 for k in ('endOfTurnMs', 'transcriptionMs', 'extractionMs', 'reservationWriteMs', 'firstAudioMs', 'browserPlaybackMs')]
            row['lastWordToTranscriptMs'] = (sample.get('endOfTurnMs') or 0) + (sample.get('transcriptionMs') or 0)
            row['otherMs'] = sample['lastWordToPlaybackMs'] - sum(components)
            transcript = next((e for e in call.get('wire', []) if e['type'] == 'transcript' and e['turn_id'] == sample['turnId']), {})
            timing = transcript.get('live_timing_ms', {})
            if 'close_sent' in timing and 'turn_end' in timing:
                row['transcriptionSendTailMs'] = timing['close_sent'] - timing['turn_end']
            if 'closed' in timing and 'close_sent' in timing:
                row['transcriptionFinalizeTailMs'] = timing['closed'] - timing['close_sent']
            samples.append(row)
        sources = [s for s in call.get('schedule', []) if s['rate'] == 24000]
        for turn in dict.fromkeys(s['turnId'] for s in sources):
            if turn == call.get('interruptedTurn'):
                continue
            queue = [s for s in sources if s['turnId'] == turn]
            chunks = [e for e in call.get('wire', []) if e['type'].endswith('_audio_chunk') and e['turn_id'] == turn]
            gaps = [(b['when'] - a['when'] - a['duration']) * 1000 for a,b in zip(queue,queue[1:])]
            received = sum(c['pcmDuration'] for c in chunks)
            scheduled = sum(s['duration'] for s in queue)
            first = queue[0]
            assert abs(received - scheduled) * 1000 <= 1000 / 24000, 'Completed reply lost or duplicated PCM'
            playback.append(dict(round=call['round'],scenario=call['scenario'],turnId=turn,
                chunks=len(queue), gaps=sum(g>5 for g in gaps),gapMs=sum(g for g in gaps if g>5),
                largestGapMs=max([0,*gaps]),overlaps=sum(g<-.01 for g in gaps),
                audioDurationDifferenceMs=(scheduled-received)*1000,
                packetToScheduledOnsetMs=first['at']+(first['when']-first['contextAt'])*1000-chunks[0]['at']))
    return samples,playback

if __name__ == '__main__':
    calls=[json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    samples,playback=summarize(calls)
    for configuration in sorted({c.get('configuration', 'baseline') for c in calls}):
        group = [c for c in calls if c.get('configuration', 'baseline') == configuration]
        print('Configuration', configuration, 'calls', len(group), 'minimum_met', len(group) >= 30)
        for temperature in ('all', 'cold', 'warm', 'unknown'):
            for category in ('readback', 'confirmation'):
                values = [s['lastWordToPlaybackMs'] for s in samples
                          if s['configuration'] == configuration
                          and (temperature == 'all' or s['temperature'] == temperature)
                          and (s['kind'] == 'confirmation') == (category == 'confirmation')]
                transcripts = [s['lastWordToTranscriptMs'] for s in samples
                               if s['configuration'] == configuration
                               and (temperature == 'all' or s['temperature'] == temperature)
                               and (s['kind'] == 'confirmation') == (category == 'confirmation')]
                print(temperature, category, 'transcript_median_ms', median(transcripts), 'n', len(values), 'median_ms', median(values), 'p95_ms', p95(values))

    print('Calls',len(calls),'passed',sum(c['status']=='passed' for c in calls),'failed',sum(c['status']!='passed' for c in calls))
    for kind in dict.fromkeys(s['kind'] for s in samples):
        rows=[s for s in samples if s['kind']==kind]
        print(kind, len(rows), {k:round(median([s.get(k) or 0 for s in rows]),2) for k in
              ('endOfTurnMs','transcriptionMs','extractionMs','reservationWriteMs','firstAudioMs','browserPlaybackMs','otherMs','lastWordToPlaybackMs')},
              'p95',round(p95([s['lastWordToPlaybackMs'] for s in rows]),2))
    print('Playback', len(playback), 'chunks',sum(r['chunks'] for r in playback),'gaps',sum(r['gaps'] for r in playback),
          'total ms',round(sum(r['gapMs'] for r in playback),2),'max',round(max((r['largestGapMs'] for r in playback),default=0),2))
    print('Interruptions',[c.get('interruption') for c in calls if c.get('interruption')])
    if len(sys.argv)>2:
        Path(sys.argv[2]).write_text(json.dumps(dict(calls=len(calls),samples=samples,playback=playback),indent=2))
