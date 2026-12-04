import type { BookingDraftState } from './bookingDraft'

export function BookingDraftPanel({ state }: { state: BookingDraftState }) {
  const fields = state.phase === 'received' ? [
    { label: 'Date', value: state.draft.date },
    { label: 'Time', value: state.draft.time },
    { label: 'Party size', value: state.draft.party_size },
    { label: 'Guest name', value: state.draft.guest_name },
  ] : null

  return (
    <section className="booking-draft" aria-labelledby="booking-draft-title">
      <h3 id="booking-draft-title">Booking draft</h3>
      <div aria-live="polite">
        {state.phase === 'pending' && <p className="hint">Extracting reservation details…</p>}
        {state.phase === 'error' && <p className="hint">{state.message}</p>}
        {fields && (
          <dl className="booking-fields">
            {fields.map(({ label, value }) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd className={value === null ? 'missing-field' : undefined}>{value ?? 'Missing'}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </section>
  )
}
