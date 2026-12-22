
// Run from the repository root after building front-end. No provider credentials needed.
const { createRequire } = require('node:module')
const path = require('node:path')
process.chdir(path.resolve(__dirname, '../..'))
const { chromium } = createRequire(path.resolve('front-end/package.json'))('playwright-core')
const fs = require('node:fs/promises')
const net = require('node:net')
const os = require('node:os')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const { randomUUID } = require('node:crypto')
const assert = require('node:assert/strict')

const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
async function run() {
  const allocator = net.createServer()
  await new Promise(resolve => allocator.listen(0, '127.0.0.1', resolve))
  const port = allocator.address().port
  await new Promise(resolve => allocator.close(resolve))
  const origin = 'http://127.0.0.1:' + port
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'spoken-conversation-'))
  const database = path.join(temp, 'test.sqlite3')
  const output = path.resolve(process.env.CONVERSATION_RESULTS_DIR || 'tests/conversation/artifacts')
  await fs.mkdir(output, { recursive: true })
  const server = spawn(process.env.CONVERSATION_PYTHON || 'python',
    [path.join(__dirname, 'server.py'), String(port), database],
    { cwd: process.cwd(), windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] })
  let serverLog = '', spawnError
  server.stdout.on('data', data => { serverLog += data })
  server.stderr.on('data', data => { serverLog += data })
  server.on('error', error => { spawnError = error })
  let browser
  const results = []
  try {
    let healthy = false
    for (let attempt = 0; attempt < 100; attempt++) {
      if (spawnError) throw spawnError
      if (server.exitCode !== null) throw new Error(serverLog)
      try {
        if ((await fetch(origin + '/health', { signal: AbortSignal.timeout(1000) })).ok) { healthy = true; break }
      } catch {}
      await wait(200)
    }
    assert.ok(healthy, 'Test server did not become healthy')
    browser = await chromium.launch({
      headless: true,
      ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}),
      args: ['--autoplay-policy=no-user-gesture-required'],
    })
    const cases = JSON.parse(await fs.readFile(path.join(__dirname, 'scenarios.json'), 'utf8'))
    const clips = {}
    for (const file of [...new Set([...cases.map(c => c.fixture), 'conversation/interrupt.wav', 'latency/confirmation.wav'])])
      clips[file] = (await fs.readFile(path.resolve('tests/fixtures', file))).toString('base64')

    for (const scenario of cases) {
      const started = performance.now()
      const context = await browser.newContext({ viewport: { width: 1280, height: 960 } })
      const page = await context.newPage()
      page.setDefaultTimeout(15000)
      const events = []
      try {
        assert.ok((await context.request.post(origin + '/_test/scenario/' + scenario.id)).ok())
        const id = randomUUID().slice(0, 8)
        assert.ok((await context.request.post(origin + '/auth/signup', { data: {
          username: 'test' + id, email: id + '@example.com', password: randomUUID(),
        } })).ok())
        await page.addInitScript(clips => {
          window.captureEvents = []
          window.stops = []
          const NativeWorklet = AudioWorkletNode
          window.AudioWorkletNode = class extends NativeWorklet {
            constructor(...args) {
              super(...args)
              this.port.addEventListener('message', ({ data }) => {
                if (data.type === 'speech_started' || data.type === 'speech_ended')
                  window.captureEvents.push({ type: data.type, at: performance.now() })
              })
            }
          }
          navigator.mediaDevices.getUserMedia = async () => new MediaStream()
          AudioContext.prototype.createMediaStreamSource = function () {
            const input = this.createGain()
            const make = this.createBufferSource.bind(this)
            this.createBufferSource = () => {
              const source = make(), stop = source.stop.bind(source)
              source.stop = (...args) => {
                if (source.buffer?.sampleRate === 24000) window.stops.push(performance.now())
                return stop(...args)
              }
              return source
            }
            const silence = this.createConstantSource()
            silence.offset.value = 0
            silence.connect(input)
            silence.start()
            window.feedFixture = async file => {
              await this.resume()
              const bytes = Uint8Array.from(atob(clips[file]), x => x.charCodeAt(0))
              const source = this.createBufferSource()
              source.buffer = await this.decodeAudioData(bytes.buffer)
              source.connect(input)
              source.start(this.currentTime + 0.1)
            }
            return input
          }
        }, clips)
        page.on('websocket', socket => socket.on('framereceived', ({ payload }) => {
          if (typeof payload === 'string') events.push(JSON.parse(payload))
        }))
        const inventory = async () => (await (await context.request.get(origin + '/auth/demo-reservations')).json())[1]
        const before = await inventory()
        await page.goto(origin)
        await page.selectOption('#booking-model', 'local')
        await page.getByText('Connected', { exact: true }).waitFor()
        await page.getByRole('button', { name: 'Enable microphone', exact: true }).click()
        await page.getByRole('switch', { name: 'Hands-free' }).click()
        await page.waitForFunction(() => document.body.innerText.includes('Listening'))
        await page.waitForTimeout(300)
        await page.evaluate(file => window.feedFixture(file), scenario.fixture)
        const playing = page.getByText(/^Playing response/)
        await playing.waitFor()
        const drafts = () => events.filter(e => e.type === 'booking_draft' && !e.restored)
        assert.equal(drafts().length, 1, 'Caller pause or correction split into multiple drafts')
        const original = drafts()[0]
        assert.deepEqual(original.draft, { date: 'Tomorrow', time: '7 PM', party_size: 4, guest_name: 'Priya' })
        assert.deepEqual(await inventory(), before, 'Read-back booked without confirmation')
        let interruptionMs
        if (scenario.id === 'interruption') {
          const oldTurn = original.turn_id
          const stoppedBefore = await page.evaluate(() => window.stops.length)
          await page.evaluate(() => window.feedFixture('conversation/interrupt.wav'))
          await page.waitForFunction(count => window.stops.length > count, stoppedBefore)
          interruptionMs = await page.evaluate(count => {
            const onset = window.captureEvents.filter(e => e.type === 'speech_started')[1].at
            return window.stops[count] - onset
          }, stoppedBefore)
          assert.ok(interruptionMs <= 500, 'Read-back did not stop promptly after speech detection')
          await page.waitForFunction(() => document.body.innerText.includes('for 6 guests'))
          await playing.waitFor()
          assert.equal(drafts().length, 2)
          assert.deepEqual(drafts()[1].draft, { ...original.draft, party_size: 6 })
          assert.ok(drafts()[1].draft_version > original.draft_version)
          const turnStart = events.findIndex(e => e.type === 'turn_started' && e.interrupted_readback)
          assert.ok(turnStart >= 0, 'Barge-in flag missing')
          assert.ok(!events.slice(turnStart + 1).some(e => e.type.endsWith('_audio_chunk') && e.turn_id === oldTurn),
            'Stale reply kept sending audio after interruption')
          assert.deepEqual(await inventory(), before)
          const diagnostics = await (await context.request.get(origin + '/_test/diagnostics')).json()
          assert.ok(diagnostics.speech_cancelled >= 1, 'Old synthesis task was not cancelled')
        }
        await playing.waitFor({ state: 'hidden' })
        await page.waitForFunction(() => document.body.innerText.includes('Listening'))
        await page.evaluate(() => window.feedFixture('latency/confirmation.wav'))
        await page.getByText('Call ended', { exact: true }).waitFor()
        await page.getByRole('button', { name: 'Enable microphone', exact: true }).waitFor()
        const after = await inventory()
        const expectedSize = scenario.expected.party_size
        assert.deepEqual(after, { ...before, reservations: before.reservations - 1, guests: before.guests - expectedSize })
        const trace = events.filter(e => e.type === 'booking_trace').at(-1).events
        assert.equal(trace.filter(e => e.event === 'reservation_committed').length, 1)
        assert.equal(drafts().length, scenario.turns.length)
        const diagnostics = await (await context.request.get(origin + '/_test/diagnostics')).json()
        assert.equal(diagnostics.remaining, 0)
        assert.equal(diagnostics.extractions.length, scenario.turns.length - 1, 'Clean yes invoked extraction')
        const turns = events.filter(e => e.type === 'turn_started').length
        assert.equal(turns, scenario.turns.length)
        results.push({ scenario: scenario.id, status: 'passed', turns, commits: 1,
          ...(interruptionMs !== undefined ? { interruptionMs } : {}),
          durationMs: performance.now() - started })
      } catch (error) {
        results.push({ scenario: scenario.id, status: 'failed', error: error.stack,
          durationMs: performance.now() - started })
        await fs.writeFile(path.join(output, scenario.id + '-events.json'), JSON.stringify(events, null, 2))
        await page.screenshot({ path: path.join(output, scenario.id + '.png') }).catch(() => {})
      } finally {
        await context.close()
      }
    }
  } finally {
    if (browser) await browser.close()
    if (server.exitCode === null && !spawnError) {
      const exited = once(server, 'exit')
      server.kill()
      await exited
    }
    await fs.writeFile(path.join(output, 'results.json'), JSON.stringify(results, null, 2))
    await fs.writeFile(path.join(output, 'server.log'), serverLog)
    // Only remove this run's explicitly named temporary database files.
    for (const suffix of ['', '-wal', '-shm', '-journal']) await fs.rm(database + suffix, { force: true }).catch(() => {})
    await fs.rmdir(temp).catch(() => {})
  }
  console.log(JSON.stringify(results, null, 2))
  assert.equal(results.length, 3)
  assert.ok(results.every(r => r.status === 'passed'), 'Conversation browser suite failed')
}
run().catch(error => { console.error(error); process.exitCode = 1 })
