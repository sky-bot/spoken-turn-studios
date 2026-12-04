export type BookingDraft = {
  date: string | null
  time: string | null
  party_size: number | null
  guest_name: string | null
}

export type BookingDraftState =
  | { phase: 'pending' }
  | { phase: 'received'; draft: BookingDraft }
  | { phase: 'error'; message: string }

function isSpokenDetail(value: unknown): value is string | null {
  return value === null || (typeof value === 'string' && value.trim().length > 0)
}

export function readBookingDraft(value: unknown): BookingDraft | null {
  if (typeof value !== 'object' || value === null) return null
  const { date, time, party_size, guest_name } = value as Record<string, unknown>
  if (!isSpokenDetail(date) || !isSpokenDetail(time) || !isSpokenDetail(guest_name)) return null
  if (party_size !== null && (typeof party_size !== 'number' || !Number.isSafeInteger(party_size) || party_size < 1)) {
    return null
  }
  return { date, time, party_size, guest_name }
}
