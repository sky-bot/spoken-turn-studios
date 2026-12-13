// Live integration check. Use a dedicated local demo with empty inventory.
const { chromium } = require('playwright-core')
const { randomUUID } = require('node:crypto')
const { readFileSync } = require('node:fs')
const assert = require('node:assert/strict')

const origin = 'http://127.0.0.1:' + Number(process.argv[2] || 8143)
const clips = ['hands-free/pause', 'latency/interrupt', 'latency/confirmation']
  .map(name => readFileSync('tests/fixtures/' + name + '.wav').toString('base64'))

async function run(browser) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const id = randomUUID().slice(0, 8)
  const signup = await context.request.post(origin + '/auth/signup', {
    headers: { Origin: origin },
    data: { username: 'demo' + id, email: id + '@example.com', password: randomUUID() },
  })
  assert.ok(signup.ok(), 'Test signup failed')
  async function inventory() {
    const result = await context.request.get(origin + '/auth/demo-reservations')
    return (await result.json())[1]
  }
  const before = await inventory()
  assert.ok(before.guests >= 6 && before.reservations >= 1, 'Need space for six tomorrow')
  const page = await context.newPage()
  page.setDefaultTimeout(48000)
  await page.addInitScript(clips => {
    navigator.mediaDevices.getUserMedia = async () => new MediaStream()
    AudioContext.prototype.createMediaStreamSource = function () {
      const input = this.createGain()
      const silence = this.createConstantSource()
      silence.offset.value = 0
      silence.connect(input)
      silence.start()
      window.playClip = async index => {
        const bytes = Uint8Array.from(atob(clips[index]), c => c.charCodeAt(0))
        const source = this.createBufferSource()
        source.buffer = await this.decodeAudioData(bytes.buffer)
        source.connect(input)
        source.start(this.currentTime + 0.1)
      }
      return input
    }
  }, clips)
  const events = []
  page.on('websocket', socket => socket.on('framereceived', ({ payload }) => {
    if (typeof payload !== 'string') return
    const event = JSON.parse(payload)
    if (event.type.endsWith('_audio_chunk')) return
    events.push(event)
    if (event.text) console.log(event.type, event.text)
  }))
  const drafts = () => events.filter(e => e.type === 'booking_draft' && !e.restored)
  const button = name => page.getByRole('button', { name, exact: true })
  const playing = page.getByText(/Playing response/)
  const speak = index => page.evaluate(i => window.playClip(i), index)
  await page.goto(origin + '/?latency=1')
  await page.getByText('Connected', { exact: true }).waitFor()
  await button('Enable microphone').click()
  await button('Hands-free').click()
  await page.waitForTimeout(1400)
  await speak(0)
  await playing.waitFor()
  assert.equal(drafts().length, 1)
  const original = drafts()[0]
  assert.equal(original.draft.party_size, 4)
  await page.waitForTimeout(1600)
  assert.ok(await playing.isVisible())
  await speak(1)
  await page.getByText(/^Recording…$/).waitFor({ timeout: 2400 })
  assert.ok(!await playing.isVisible(), 'Old reply continued during speech')
  await playing.waitFor()
  const changed = drafts()[1]
  assert.ok(changed.draft_version > original.draft_version)
  assert.deepEqual(changed.draft, { ...original.draft, party_size: 6 })
  assert.equal(events.filter(e => e.type === 'booking_readback').length, 2)
  assert.deepEqual(await inventory(), before)
  await playing.waitFor({ state: 'hidden' })
  await button('Simulate disconnect after booking').click()
  await page.getByText(/next successful booking/).waitFor()
  await speak(2)
  await button('Reconnect').waitFor()
  const saved = await inventory()
  assert.deepEqual(saved, { ...before, guests: before.guests - 6, reservations: before.reservations - 1 })
  await page.waitForTimeout(1800)
  await button('Reconnect').click()
  await page.getByText('Call ended', { exact: true }).waitFor()
  const after = await inventory()
  assert.deepEqual(after, saved)
  const trace = events.filter(e => e.type === 'booking_trace').at(-1).events
  const commits = trace.filter(e => e.event === 'reservation_committed')
  assert.equal(commits.length, 1)
  assert.equal(trace.find(e => e.event === 'outcome_recovered').reservation_id, commits[0].reservation_id)
  assert.equal(events.find(e => e.type === 'booking_response' && e.restored).reservation_id, commits[0].reservation_id)
  console.log(JSON.stringify({ before, saved, after, trace }, null, 2))
}

;(async () => {
  const browser = await chromium.launch({ channel: 'msedge', args: ['--autoplay-policy=no-user-gesture-required'] })
  try { await run(browser) } finally { await browser.close() }
})().catch(error => { console.error(error); process.exitCode = 1 })
