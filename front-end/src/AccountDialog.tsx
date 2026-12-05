import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { accountError, login, signup, type Account } from './accountApi'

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

export function AccountDialog({ checking, onAccount, close }: {
  checking: boolean
  onAccount: (account: Account) => void
  close: () => void
}) {
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const title = creating ? 'Create account' : 'Sign in'

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const username = String(values.get('username'))
    const password = String(values.get('password'))
    setBusy(true)
    setError('')
    try {
      onAccount(creating
        ? await signup({ username, email: String(values.get('email')), password })
        : await login({ username, password }))
    } catch (cause) {
      setError(accountError(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AccountModal title={title} close={close}>
      {checking ? <p role="status">Checking your session…</p> : (
        <>
          <form key={title} className="account-form" onSubmit={submit}>
            <label>Username <input name="username" autoComplete="username" maxLength={80} required autoFocus /></label>
            {creating && <label>Email <input type="email" name="email" autoComplete="email" required /></label>}
            <label>Password <input type="password" name="password"
              autoComplete={creating ? 'new-password' : 'current-password'}
              minLength={creating ? 15 : undefined} maxLength={128} required /></label>
            {creating && <p className="hint">Use at least 15 characters.</p>}
            <button className="primary-control" type="submit" disabled={busy}>
              {busy ? 'Please wait…' : title}
            </button>
          </form>
          <button type="button" disabled={busy} onClick={() => { setCreating(!creating); setError('') }}>
            {creating ? 'Back to sign in' : 'Create account'}
          </button>
        </>
      )}
      {error && <p role="alert" className="account-error">{error}</p>}
    </AccountModal>
  )
}
