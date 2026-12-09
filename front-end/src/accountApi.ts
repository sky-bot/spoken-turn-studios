export type Account = {
  id: string
  username: string
  email: string
}

class AccountRequestError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/auth/${path}`, { cache: 'no-store', ...options })
  if (!response.ok) {
    const result = await response.json().catch(() => null)
    throw new AccountRequestError(response.status, typeof result?.detail === 'string'
      ? result.detail
      : response.status === 422 ? 'Check the information you entered and try again.' : 'The account service is unavailable.')
  }
  return response.status === 204 ? undefined as T : response.json()
}

function post<T>(path: string, body?: Record<string, string>) {
  return request<T>(path, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
}

export async function loadAccount() {
  try {
    return await request<Account>('me')
  } catch (error) {
    if (error instanceof AccountRequestError && error.status === 401) return null
    throw error
  }
}

export function accountError(error: unknown) {
  return error instanceof AccountRequestError ? error.message : 'Could not reach the account service. Try again.'
}

export const login = (credentials: Record<string, string>) => post<Account>('login', credentials)
export const signup = (credentials: Record<string, string>) => post<Account>('signup', credentials)
export const logout = () => post<void>('logout')

export type DayCapacity = { date: string; reservations: number; guests: number }

export const loadDemoInventory = () => request<DayCapacity[]>('demo-reservations')
export const resetDemoInventory = () => post<DayCapacity[]>('demo-reservations/reset')
