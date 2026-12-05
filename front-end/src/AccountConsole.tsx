import { useEffect, useRef, useState } from 'react'
import { AccountDialog, AccountModal } from './AccountDialog'
import { accountError, loadAccount, logout, verifyEmail, type Account } from './accountApi'
import { RecordingConsole } from './RecordingConsole'

type Intent = 'account' | 'record' | 'reservations'

async function initializeAccount() {
  const token = new URLSearchParams(window.location.hash.slice(1)).get('verify-email')
  let notice = ''
  let error = ''
  if (token !== null) {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search)
    try {
      await verifyEmail(token)
      notice = 'Email verified.'
    } catch (cause) {
      error = accountError(cause)
    }
  }
  const account = await loadAccount()
  return { account, notice, error }
}

export function AccountConsole() {
  const [account, setAccount] = useState<Account | null>(null)
  const [checking, setChecking] = useState(true)
  const [intent, setIntent] = useState<Intent | null>(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [signingOut, setSigningOut] = useState(false)
  const initialRequest = useRef<ReturnType<typeof initializeAccount> | null>(null)
  const authorized = account?.email_verified === true

  useEffect(() => {
    let active = true
    initialRequest.current ??= initializeAccount()
    void initialRequest.current.then(
      (result) => {
        if (!active) return
        setAccount(result.account)
        setNotice(result.notice)
        setError(result.error)
      },
      (cause) => { if (active) setError(accountError(cause)) },
    ).finally(() => { if (active) setChecking(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!authorized || intent !== 'record') return
    setIntent(null)
    document.getElementById('enable-microphone')?.focus()
  }, [authorized, intent])

  function receiveAccount(next: Account | null) {
    setAccount(next)
    if (intent === 'account' && next?.email_verified) setIntent(null)
  }

  async function signOut() {
    setSigningOut(true)
    setError('')
    try {
      await logout()
      setAccount(null)
      setIntent(null)
      setNotice('')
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
          {!authorized && <button type="button" onClick={() => setIntent('account')}>Verify email</button>}
          <button type="button" disabled={signingOut} onClick={() => { void signOut() }}>Sign out</button>
        </>
      ) : <button type="button" onClick={() => setIntent('account')}>Sign in</button>}
    </div>
  )

  return (
    <>
      <RecordingConsole key={authorized ? account.id : 'guest'} authorized={authorized}
        accountControls={accountControls} onAuthRequired={() => setIntent('record')}
        accountStatus={error ? <p role="alert" className="account-error">{error}</p>
          : notice ? <p role="status">{notice}</p> : undefined} />
      {intent && !authorized && (
        <AccountDialog account={account} checking={checking} close={() => setIntent(null)} onAccount={receiveAccount} />
      )}
      {intent === 'reservations' && authorized && (
        <AccountModal title="My reservations" close={() => setIntent(null)}>
          <p>Reservation history will be available once booking is enabled.</p>
        </AccountModal>
      )}
    </>
  )
}
