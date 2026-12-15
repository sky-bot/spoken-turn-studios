import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AccountConsole } from './AccountConsole'

const account = { id: 'account-id', username: 'Akash', email: 'guest@example.com' }
const connectionOpened = vi.fn()

function openAccountDialog(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
  return within(screen.getByRole('dialog'))
}

function enterCredentials(dialog: ReturnType<typeof within>) {
  fireEvent.change(dialog.getByLabelText('Username'), { target: { value: account.username } })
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

it.each([
  'Sign in to start',
  'Sign in',
])('opens sign-in from %s and waits for a new microphone action after login', async (action) => {
  const fetch = vi.fn(async (path: string, _options?: RequestInit) => path === '/auth/login'
    ? Response.json(account)
    : Response.json({}, { status: 401 }))
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)
  const pushToTalk = screen.getByRole<HTMLButtonElement>('button', { name: 'Push to talk' })
  expect(pushToTalk.disabled).toBe(true)
  fireEvent.mouseOver(pushToTalk)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(connectionOpened).not.toHaveBeenCalled()

  const dialog = openAccountDialog(action)
  await dialog.findByLabelText('Username')
  expect(dialog.queryByLabelText('Email')).toBeNull()
  enterCredentials(dialog)
  fireEvent.click(dialog.getByRole('button', { name: 'Sign in' }))

  await waitFor(() => expect(connectionOpened).toHaveBeenCalledOnce())
  expect(screen.queryByRole('dialog')).toBeNull()
  if (action === 'Sign in to start') expect(screen.getByRole('button', { name: 'Enable microphone' })).toBe(document.activeElement)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Push to talk' }).disabled).toBe(false)
  const loginRequest = fetch.mock.calls.find(([path]) => path === '/auth/login')?.[1]
  expect(JSON.parse(String(loginRequest?.body))).toEqual({ username: account.username, password: 'example test passphrase' })
})

it('creates an account and puts account actions inside the header menu', async () => {
  const fetch = vi.fn(async (path: string, _options?: RequestInit) => {
    if (path === '/auth/signup') return Response.json(account, { status: 201 })
    if (path === '/auth/me') return Response.json({}, { status: 401 })
    if (path === '/auth/logout') return new Response(null, { status: 204 })
    throw Error('Unexpected request')
  })
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)

  expect(screen.queryByRole('button', { name: 'My reservations' })).toBeNull()
  const dialog = openAccountDialog('Sign in')
  fireEvent.click(await dialog.findByRole('button', { name: 'Create account' }))
  expect(dialog.getByLabelText('Password').getAttribute('minlength')).toBe('8')
  expect(dialog.getByText('Use at least 8 characters.')).toBeTruthy()
  enterCredentials(dialog)
  fireEvent.change(dialog.getByLabelText('Email'), { target: { value: account.email } })
  fireEvent.click(dialog.getByRole('button', { name: 'Create account' }))

  const menu = await screen.findByRole('button', { name: 'Account' })
  expect(menu.getAttribute('aria-expanded')).toBe('false')
  expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull()
  await waitFor(() => expect(connectionOpened).toHaveBeenCalledOnce())
  const signupRequest = fetch.mock.calls.find(([path]) => path === '/auth/signup')?.[1]
  expect(JSON.parse(String(signupRequest?.body))).toEqual({
    username: account.username, email: account.email, password: 'example test passphrase',
  })
  fireEvent.click(menu)
  const profile = openAccountDialog('Profile')
  expect(profile.getByText(account.username)).toBeTruthy()
  expect(profile.getByText(account.email)).toBeTruthy()
  fireEvent.click(profile.getByRole('button', { name: 'Close' }))
  fireEvent.click(menu)
  const reservations = openAccountDialog('My reservations')
  fireEvent.click(reservations.getByRole('button', { name: 'Close' }))
  fireEvent.click(menu)
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('button', { name: 'Sign in to start' })).toBeTruthy()
})

it('restores a signed-in session after reload without opening a dialog', async () => {
  const fetch = vi.fn(async () => Response.json(account))
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)
  expect(await screen.findByRole('button', { name: 'Account' })).toBeTruthy()
  await waitFor(() => expect(connectionOpened).toHaveBeenCalledOnce())
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('confirms the inventory reset and displays refreshed daily capacity', async () => {
  const fetch = vi.fn(async (path: string) => {
    if (path === '/auth/me') return Response.json(account)
    if (path === '/auth/demo-reservations') return Response.json([{ date: '2026-12-07', reservations: 4, guests: 0 }])
    if (path === '/auth/demo-reservations/reset') return Response.json([{ date: '2026-12-07', reservations: 5, guests: 20 }])
    throw Error('Unexpected request')
  })
  vi.stubGlobal('fetch', fetch)
  render(<AccountConsole />)

  fireEvent.click(await screen.findByRole('button', { name: 'Account' }))
  const dialog = openAccountDialog('Demo inventory')
  expect(await dialog.findByRole('cell', { name: '0' })).toBeTruthy()
  fireEvent.click(dialog.getByRole('button', { name: 'Reset demo reservations' }))
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }))
  expect(fetch.mock.calls.some(([path]) => path.endsWith('/reset'))).toBe(false)
  fireEvent.click(dialog.getByRole('button', { name: 'Reset demo reservations' }))
  fireEvent.click(dialog.getByRole('button', { name: 'Confirm reset' }))
  expect(await dialog.findByRole('cell', { name: '20' })).toBeTruthy()
  expect(dialog.getByRole('cell', { name: '5' })).toBeTruthy()
})
