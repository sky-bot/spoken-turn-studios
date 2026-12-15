import { useEffect, useRef, useState } from 'react'
import { AccountDialog, AccountModal } from './AccountDialog'
import { accountError, loadAccount, logout, type Account } from './accountApi'
import { DemoInventory } from './DemoInventory'
import { RecordingConsole } from './RecordingConsole'

type Intent = 'account' | 'record' | 'profile' | 'reservations' | 'inventory'

export function AccountConsole() {
  const [account, setAccount] = useState<Account | null>(null)
  const [checking, setChecking] = useState(true)
  const [intent, setIntent] = useState<Intent | null>(null)
  const [error, setError] = useState('')
  const [signingOut, setSigningOut] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [callNumber, setCallNumber] = useState(0)
  const menuButton = useRef<HTMLButtonElement>(null)
  const accountControlsRef = useRef<HTMLDivElement>(null)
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

  useEffect(() => {
    if (!menuOpen) return
    function dismissOnOutsideClick(event: PointerEvent) {
      if (event.target instanceof Node && !accountControlsRef.current?.contains(event.target)) setMenuOpen(false)
    }
    document.addEventListener('pointerdown', dismissOnOutsideClick)
    return () => document.removeEventListener('pointerdown', dismissOnOutsideClick)
  }, [menuOpen])

  function receiveAccount(next: Account) {
    setAccount(next)
    if (intent === 'account') setIntent(null)
  }

  async function signOut() {
    setMenuOpen(false)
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

  function openAccountPanel(panel: 'profile' | 'reservations' | 'inventory') {
    menuButton.current?.focus()
    setMenuOpen(false)
    setIntent(panel)
  }

  const accountControls = (
    <div className="account-controls" ref={accountControlsRef}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setMenuOpen(false)
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape' || !menuOpen) return
        menuButton.current?.focus()
        setMenuOpen(false)
      }}>
      {account ? (
        <>
          <button type="button" className="account-menu-trigger" ref={menuButton}
            aria-expanded={menuOpen} aria-controls="account-menu" disabled={signingOut}
            onClick={() => setMenuOpen((open) => !open)}>
            Account
          </button>
          <ul className="account-menu" id="account-menu" hidden={!menuOpen}>
            <li><button type="button" onClick={() => openAccountPanel('profile')}>Profile</button></li>
            <li><button type="button" onClick={() => openAccountPanel('reservations')}>My reservations</button></li>
            <li><button type="button" onClick={() => openAccountPanel('inventory')}>Demo inventory</button></li>
            <li><button type="button" onClick={() => { void signOut() }}>Sign out</button></li>
          </ul>
        </>
      ) : <button type="button" className="header-sign-in" onClick={() => setIntent('account')}>Sign in</button>}
    </div>
  )

  return (
    <>
      <RecordingConsole key={authorized ? `${account.id}:${callNumber}` : 'guest'} authorized={authorized}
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
      {intent === 'profile' && account && (
        <AccountModal title="Profile" close={() => setIntent(null)}>
          <dl className="account-profile">
            <dt>Username</dt>
            <dd>{account.username}</dd>
            <dt>Email</dt>
            <dd>{account.email}</dd>
          </dl>
        </AccountModal>
      )}
      {intent === 'inventory' && authorized && (
        <DemoInventory close={() => setIntent(null)} onReset={() => setCallNumber(current => current + 1)} />
      )}
    </>
  )
}
