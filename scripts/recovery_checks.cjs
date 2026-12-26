const assert = require('node:assert/strict')

const normalizeTime = value => (value || '').toLowerCase().replace(/[ .]/g, '')

function missingField(scenario) {
  return scenario === 'recovery_time' ? 'time'
    : ['recovery_date', 'recovery_early_yes'].includes(scenario) ? 'date' : null
}

function assertIncomplete(snapshot, field) {
  assert.equal(snapshot.draft[field], null, 'Missing detail must remain unset')
  assert.equal(snapshot.draft.party_size, 4)
  assert.equal(snapshot.draft.guest_name, 'Priya')
  if (field !== 'date') assert.equal(snapshot.draft.date.toLowerCase(), 'tomorrow')
  if (field !== 'time') assert.equal(normalizeTime(snapshot.draft.time), '7pm')
}

function assertUnconfirmed(events) {
  assert.ok(!events.some(e => e.type === 'booking_readback'), 'Incomplete request produced a read-back')
  assert.ok(!events.some(e => e.type === 'booking_confirmation' && e.status === 'confirmed'), 'Early yes accepted')
  assert.ok(!events.some(e => e.status === 'booked'), 'Reservation saved before complete read-back')
  assert.ok(!events.some(e => e.type === 'booking_trace' &&
    e.events.some(t => t.event === 'reservation_committed')), 'Premature commit')
}

function assertRepaired(before, after, field) {
  assert.ok(after.draft_version > before.draft_version)
  assert.deepEqual({ ...after.draft, [field]: before.draft[field] }, before.draft,
    'Clarification changed unrelated details')
  if (field === 'date') assert.equal(after.draft.date.toLowerCase(), 'tomorrow')
  else assert.match(normalizeTime(after.draft.time), /^(7|seven)pm$/)
}

module.exports = { missingField, assertIncomplete, assertUnconfirmed, assertRepaired }
