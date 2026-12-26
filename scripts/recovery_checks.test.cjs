const { test } = require('node:test')
const assert = require('node:assert/strict')
const { assertIncomplete, assertRepaired, assertUnconfirmed } = require('./recovery_checks.cjs')
const before = { draft_version: 1, draft: { date: null, time: '7PM', party_size: 4, guest_name: 'Priya' } }

test('recovery preserves details and needs a new version', () => {
  assertIncomplete(before, 'date')
  const after = { draft_version: 2, draft: { ...before.draft, date: 'Tomorrow' } }
  assertRepaired(before, after, 'date')
  assert.throws(() => assertRepaired(before, { ...after, draft: { ...after.draft, party_size: 6 } }, 'date'))
  assert.throws(() => assertRepaired(before, { ...after, draft_version: 1 }, 'date'))
})

test('incomplete requests reject guessed details and early consent', () => {
  assertUnconfirmed([{ type: 'booking_question' }])
  assert.throws(() => assertIncomplete({ ...before, draft: { ...before.draft, date: 'Tomorrow' } }, 'date'))
  for (const event of [
    { type: 'booking_readback' }, { type: 'booking_confirmation', status: 'confirmed' },
    { status: 'booked' }, { type: 'booking_trace', events: [{ event: 'reservation_committed' }] },
  ]) assert.throws(() => assertUnconfirmed([event]))
})
