import { useEffect, useState } from 'react'
import { AccountDialog, AccountModal } from './AccountDialog'
import { accountError, loadAccount, logout, type Account } from './accountApi'
import { RecordingConsole } from './RecordingConsole'

type Intent = 'account' | 'record' | 'reservations'

export function AccountConsole() {
  const [account, setAccount] = useState<Account | null>(null)
  const [checking, setChecking] = useState(true)
  const [intent, setIntent] = useState<Intent | null>(null)
  const [error, setError] = useState('')
  const [signingOut, setSigningOut] = useState(false)
  const authorized = account !== null

  useEffect(() => {
    let active = true
    void loadAccount().then(
      (result) => { if (active) setAccount(result) },
      (cause) => { if (active) setError(accountError(cause)) },
    ).finally(() => { if (active) setChecking(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!authorized || intent !== 'record') return
    setIntent(null)
    document.getElementById('enable-microphone')?.focus()
  }, [authorized, intent])

  function receiveAccount(next: Account) {
    setAccount(next)
    if (intent === 'account') setIntent(null)
  }

  async function signOut() {
    setSigningOut(true)
    setError('')
    try {
      await logout()
      setAccount(null)
      setIntent(null)
    } catch (cause) {
      setError(accountError(cause))
    } finally {
      setSigningOut(false)
    }
  }

  const accountControls = (
    <div className="account-controls">
      <button type="button" onClick={() => setIntent('reservations')}>My reservations</button>
      {account ? (
        <>
          <span>{account.username}</span>
          <button type="button" disabled={signingOut} onClick={() => { void signOut() }}>Sign out</button>
        </>
      ) : <button type="button" onClick={() => setIntent('account')}>Sign in</button>}
    </div>
  )

  return (
    <>
      <RecordingConsole key={authorized ? account.id : 'guest'} authorized={authorized}
        accountControls={accountControls} onAuthRequired={() => setIntent('record')}
        accountStatus={error ? <p role="alert" className="account-error">{error}</p> : undefined} />
      {intent && !authorized && (
        <AccountDialog checking={checking} close={() => setIntent(null)} onAccount={receiveAccount} />
      )}
      {intent === 'reservations' && authorized && (
        <AccountModal title="My reservations" close={() => setIntent(null)}>
          <p>Reservation history will be available once booking is enabled.</p>
        </AccountModal>
      )}
    </>
  )
}
