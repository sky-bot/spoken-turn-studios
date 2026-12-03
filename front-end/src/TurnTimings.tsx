import { useLayoutEffect, useState } from 'react'
import type { TurnTiming } from './useRecording'

function milliseconds(value: number) {
  return value < 1 ? '<1 ms' : `${Math.round(value).toLocaleString()} ms`
}

export function TurnTimings({ timing }: { timing: TurnTiming }) {
  const [committedAt, setCommittedAt] = useState<number>()
  const { transcriptReceivedAt, transcriptSucceeded } = timing

  useLayoutEffect(() => {
    if (transcriptSucceeded) setCommittedAt(performance.now())
  }, [transcriptReceivedAt, transcriptSucceeded])

  const stages = [
    { label: 'Push-to-talk held', duration: timing.heldMs },
    { label: 'Final audio flush', duration: timing.flushMs },
    { label: 'Server acknowledgement', duration: timing.acknowledgementMs },
    { label: 'WAV delivery', duration: timing.wavDeliveryMs },
    {
      label: 'Transcript wait',
      duration: transcriptReceivedAt === undefined ? undefined : transcriptReceivedAt - timing.wavReceivedAt,
    },
    {
      label: 'Transcript UI update',
      duration: committedAt === undefined || transcriptReceivedAt === undefined ? undefined : committedAt - transcriptReceivedAt,
    },
  ]

  return (
    <section className="turn-timings" aria-labelledby="timings-title">
      <h3 id="timings-title">Turn timings</h3>
      {committedAt !== undefined && (
        <p className="timings-summary">
          Release to transcript <strong>{milliseconds(committedAt - timing.releasedAt)}</strong>
          {' · '}Press to transcript <strong>{milliseconds(committedAt - timing.startedAt)}</strong>
        </p>
      )}
      <dl className="timings-list">
        {stages.map(({ label, duration }) => duration === undefined ? null : (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{milliseconds(duration)}</dd>
          </div>
        ))}
      </dl>
      {(timing.wavEncodeMs !== undefined || timing.transcriptionRequestMs !== undefined) && (
        <>
          <h4>Backend measurements</h4>
          <dl className="timings-list">
            {timing.wavEncodeMs !== undefined && (
              <div><dt>WAV encoding</dt><dd>{milliseconds(timing.wavEncodeMs)}</dd></div>
            )}
            {timing.transcriptionRequestMs !== undefined && (
              <div>
                <dt>{timing.transcriptionProvider ?? 'Transcription provider'} request</dt>
                <dd>{milliseconds(timing.transcriptionRequestMs)}</dd>
              </div>
            )}
          </dl>
        </>
      )}
    </section>
  )
}
