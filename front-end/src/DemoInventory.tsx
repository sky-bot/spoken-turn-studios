import { useEffect, useState } from 'react'
import { AccountModal } from './AccountDialog'
import { loadDemoInventory, resetDemoInventory, type DayCapacity } from './accountApi'

export function DemoInventory({ close, onReset }: { close: () => void; onReset: () => void }) {
  const [days, setDays] = useState<DayCapacity[]>([])
  const [loading, setLoading] = useState(true)
  const [confirming, setConfirming] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void loadDemoInventory().then(
      (inventory) => { if (active) setDays(inventory) },
      () => { if (active) setError('Could not load demo inventory.') },
    ).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  async function reset() {
    setResetting(true)
    setError('')
    setMessage('')
    try {
      setDays(await resetDemoInventory())
      setConfirming(false)
      setMessage('Demo reservations reset. The booking window is available again.')
      onReset()
    } catch {
      setError('Could not reset demo reservations. Try again.')
    } finally {
      setResetting(false)
    }
  }

  return (
    <AccountModal title="Demo inventory" close={() => { if (!resetting) close() }}>
      {loading && <p>Loading inventory…</p>}
      {message && <p role="status">{message}</p>}
      {error && <p role="alert">{error}</p>}
      {confirming ? (
        <div>
          <p>This clears all mock reservations in the current booking window for everyone using this demo.</p>
          <button type="button" disabled={resetting} onClick={() => { void reset() }}>
            {resetting ? 'Resetting…' : 'Confirm reset'}
          </button>{' '}
          <button type="button" disabled={resetting} onClick={() => setConfirming(false)}>Cancel</button>
        </div>
      ) : (
        <button type="button" disabled={loading} onClick={() => setConfirming(true)}>Reset demo reservations</button>
      )}
      {days.length > 0 && (
        <table className="demo-capacity">
          <caption>Remaining daily capacity</caption>
          <thead><tr><th scope="col">Date</th><th scope="col">Reservations</th><th scope="col">Guests</th></tr></thead>
          <tbody>
            {days.map(day => <tr key={day.date}><th scope="row">{day.date}</th><td>{day.reservations}</td><td>{day.guests}</td></tr>)}
          </tbody>
        </table>
      )}
    </AccountModal>
  )
}
