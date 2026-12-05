import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { accountError, loadAccount, login, resendVerification, signup, type Account } from './accountApi'

export function AccountModal({ title, close, children }: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  return (
    <dialog ref={dialog} className="account-dialog" aria-labelledby="account-dialog-title"
      onCancel={(event) => { event.preventDefault(); close() }}>
      <div className="account-dialog-header">
        <h2 id="account-dialog-title">{title}</h2>
        <button type="button" onClick={close}>Close</button>
      </div>
      {children}
    </dialog>
  )
}

export function AccountDialog({ account, checking, onAccount, close }: {
  account: Account | null
  checking: boolean
  onAccount: (account: Account | null) => void
  close: () => void
}) {
  const [mode, setMode] = useState<'signup' | 'signin' | null>(null)
  const creating = mode === 'signup'
  const verificationAccount = mode === null ? account : null
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const title = verificationAccount ? 'Verify your email' : creating ? 'Create account' : 'Sign in'

  function changeMode(next: typeof mode) {
    setMode(next)
    setError('')
    setNotice('')
  }

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
    } catch (cause) {
      setError(accountError(cause))
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const email = String(values.get('email'))
    const password = String(values.get('password'))
    void run(async () => {
      if (creating) {
        const result = await signup({ username: String(values.get('username')), email, password })
        onAccount(result)
        setMode(null)
        if (!result.verification_email_sent) setError('Email delivery failed. Use Resend verification email to try again.')
      } else {
        onAccount(await login({ email, password }))
        setMode(null)
      }
    })
  }

  return (
    <AccountModal title={title} close={close}>
      {checking ? <p role="status">Checking your session…</p> : verificationAccount ? (
        <>
          <p>Open the verification link sent to <strong>{verificationAccount.email}</strong>.</p>
          <div className="account-actions">
            <button type="button" disabled={busy} onClick={() => { void run(async () => {
              const result = await loadAccount()
              onAccount(result)
              if (result && !result.email_verified) setNotice('Your email is still awaiting verification.')
            }) }}>Check verification</button>
            <button type="button" disabled={busy} onClick={() => { void run(async () => {
              await resendVerification()
              setNotice('Verification email sent.')
            }) }}>Resend verification email</button>
            <button type="button" disabled={busy} onClick={() => changeMode('signup')}>Create account</button>
          </div>
        </>
      ) : (
        <>
          <form key={title} className="account-form" onSubmit={submit}>
            {creating && (
              <label>Username <input name="username" autoComplete="nickname" maxLength={80} required autoFocus /></label>
            )}
            <label>Email <input type="email" name="email" autoComplete="username" required autoFocus={!creating} /></label>
            <label>Password <input type="password" name="password"
              autoComplete={creating ? 'new-password' : 'current-password'}
              minLength={creating ? 15 : undefined} maxLength={128} required /></label>
            {creating && <p className="hint">Use at least 15 characters.</p>}
            <button className="primary-control" type="submit" disabled={busy}>
              {busy ? 'Please wait…' : title}
            </button>
          </form>
          <div className="account-actions">
            <button type="button" disabled={busy} onClick={() => changeMode(creating ? 'signin' : 'signup')}>
              {creating ? 'Back to sign in' : 'Create account'}
            </button>
            {account && <button type="button" disabled={busy} onClick={() => changeMode(null)}>Back to verification</button>}
          </div>
        </>
      )}
      {error && <p role="alert" className="account-error">{error}</p>}
      {notice && <p role="status">{notice}</p>}
    </AccountModal>
  )
}
