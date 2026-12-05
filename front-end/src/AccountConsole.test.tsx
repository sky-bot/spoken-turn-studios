import { StrictMode } from 'react'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AccountConsole } from './AccountConsole'

const unverified = { id: 'account-id', username: 'Akash', email: 'guest@example.com', email_verified: false }
const verified = { ...unverified, email_verified: true }
const connectionOpened = vi.fn()

function openAccountDialog(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
  return within(screen.getByRole('dialog'))
}

function enterCredentials(dialog: ReturnType<typeof within>) {
  fireEvent.change(dialog.getByLabelText('Email'), { target: { value: unverified.email } })
  fireEvent.change(dialog.getByLabelText('Password'), { target: { value: 'example test passphrase' } })
}

beforeEach(() => {
  connectionOpened.mockClear()
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value(this: HTMLDialogElement) { this.open = true } },
    close: { configurable: true, value(this: HTMLDialogElement) { this.open = false } },
  })
  vi.stubGlobal('WebSocket', class extends EventTarget {
    static CLOSING = 2
    readyState = 0
    close = vi.fn()
    constructor(url: string) {
      super()
      connectionOpened(url)
    }
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

it('opens sign-in only on a protected click and waits for a new mic action after login', async () => {
  const fetch = vi.fn(async (path: string) => path === '/auth/login'
    ? Response.json(verified)
    : Response.json({}, { status: 401 }))
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)
  const pushToTalk = screen.getByRole<HTMLButtonElement>('button', { name: 'Push to talk' })
  expect(pushToTalk.disabled).toBe(false)
  fireEvent.mouseOver(pushToTalk)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(connectionOpened).not.toHaveBeenCalled()

  const dialog = openAccountDialog('Push to talk')
  await dialog.findByLabelText('Email')
  enterCredentials(dialog)
  fireEvent.click(dialog.getByRole('button', { name: 'Sign in' }))

  await waitFor(() => expect(connectionOpened).toHaveBeenCalledOnce())
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.getByRole('button', { name: 'Enable microphone' })).toBe(document.activeElement)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Push to talk' }).disabled).toBe(true)
})

it('signs up, resends verification and returns to My reservations after verification', async () => {
  let account = null as typeof unverified | null
  const fetch = vi.fn(async (path: string) => {
    if (path === '/auth/signup') {
      account = unverified
      return Response.json({ ...unverified, verification_email_sent: true }, { status: 201 })
    }
    if (path === '/auth/me') return account ? Response.json(account) : Response.json({}, { status: 401 })
    if (path === '/auth/resend-verification' || path === '/auth/logout') return new Response(null, { status: 204 })
    throw Error('Unexpected request')
  })
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)

  const dialog = openAccountDialog('My reservations')
  fireEvent.click(await dialog.findByRole('button', { name: 'Create account' }))
  fireEvent.change(dialog.getByLabelText('Username'), { target: { value: unverified.username } })
  enterCredentials(dialog)
  fireEvent.click(dialog.getByRole('button', { name: 'Create account' }))

  fireEvent.click(await dialog.findByRole('button', { name: 'Resend verification email' }))
  expect(await dialog.findByText('Verification email sent.')).toBeTruthy()
  expect(connectionOpened).not.toHaveBeenCalled()
  account = verified
  fireEvent.click(dialog.getByRole('button', { name: 'Check verification' }))
  expect(await screen.findByRole('dialog', { name: 'My reservations' })).toBeTruthy()
  await waitFor(() => expect(connectionOpened).toHaveBeenCalledOnce())
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }))
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByText('Account verification required')).toBeTruthy()
})

it('consumes a verification link once and removes the token from the address bar', async () => {
  const token = 'sample-token'
  window.history.replaceState(null, '', `/#verify-email=${token}`)
  const fetch = vi.fn(async (path: string) => path === '/auth/verify-email'
    ? new Response(null, { status: 204 })
    : Response.json(verified))
  vi.stubGlobal('fetch', fetch)
  render(<StrictMode><AccountConsole /></StrictMode>)
  expect(await screen.findByText('Email verified.')).toBeTruthy()
  expect(fetch.mock.calls.filter(([path]) => path === '/auth/verify-email')).toHaveLength(1)
  expect(window.location.hash).toBe('')
})

it('offers signup from the verification dialog after restoring an unverified session', async () => {
  const fetch = vi.fn(async () => Response.json(unverified))
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)
  openAccountDialog('Push to talk')
  const verification = await screen.findByRole('dialog', { name: 'Verify your email' })
  fireEvent.click(within(verification).getByRole('button', { name: 'Create account' }))
  const signup = screen.getByRole('dialog', { name: 'Create account' })
  expect(within(signup).getByLabelText('Username')).toBeTruthy()
  expect(connectionOpened).not.toHaveBeenCalled()
  fireEvent.click(within(signup).getByRole('button', { name: 'Back to verification' }))
  expect(screen.getByRole('dialog', { name: 'Verify your email' })).toBeTruthy()
})
