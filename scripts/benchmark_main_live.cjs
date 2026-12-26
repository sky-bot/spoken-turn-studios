
// Live API benchmark. Run from the repository root against an isolated demo server.
const { createRequire } = require('node:module')
const path = require('node:path')
process.chdir(path.resolve(__dirname, '..'))
const { chromium } = createRequire(path.resolve('front-end/package.json'))('playwright-core')
const fs = require('node:fs/promises')
const { randomUUID } = require('node:crypto')
const assert = require('node:assert/strict')
const { missingField, assertIncomplete, assertUnconfirmed, assertRepaired } = require('./recovery_checks.cjs')
const origin = process.env.DEMO_URL || 'http://127.0.0.1:8250'
const output = path.resolve(process.env.LIVE_BASELINE_DIR || '.tmp/live-baseline')
const rounds = Number(process.env.ROUNDS || 10)

async function main() {
  const target = new URL(origin)
  assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(target.hostname),
    'Use an isolated loopback server with disposable accounts and inventory')
  assert.ok(Number.isInteger(rounds) && rounds > 0, 'ROUNDS must be a positive integer')
  await fs.mkdir(output, { recursive: true })
  await fs.writeFile(path.join(output, 'samples.jsonl'), '', { flag: 'wx' })

  await fs.mkdir(output, { recursive: true })
  const clips = {}
  for (const file of ['hands-free/pause.wav', 'hands-free/correction.wav', 'conversation/interrupt.wav', 'latency/confirmation.wav', 'deterministic/party.wav', 'deterministic/time.wav', 'recovery/missing-date.wav', 'recovery/ambiguous-time.wav', 'recovery/date-answer.wav', 'recovery/time-answer.wav'])
    clips[file] = (await fs.readFile(path.resolve('tests/fixtures', file))).toString('base64')
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge', headless: true,
    args: ['--autoplay-policy=no-user-gesture-required'] })
  const results = []
  try {
    for (let round = Number(process.env.START_ROUND || 1); round <= rounds; round++) {
      for (const scenario of (process.env.SCENARIOS || 'pause,correction,interruption').split(',')) {
        const context = await browser.newContext({ viewport: { width: 1280, height: 960 } })
        const page = await context.newPage()
        page.setDefaultTimeout(45000)
        page.on('pageerror', error => console.log('PAGE_ERROR', error.message))
        const started = performance.now()
        const result = { round, scenario, configuration: process.env.BENCHMARK_CONFIGURATION || 'baseline', temperature: round === 1 ? 'cold' : 'warm', status: 'failed' }
        let callUrl
        try {
          const id = randomUUID().slice(0, 8)
          assert.ok((await context.request.post(origin + '/auth/signup', { data: {
            username: 'live' + id, email: id + '@example.com', password: randomUUID(),
          } })).ok())
          assert.ok((await context.request.post(origin + '/auth/demo-reservations/reset')).ok())
          await page.addInitScript(clips => {
            window.wire = []
            window.schedule = []
            window.stops = []
            window.vad = []
            window.injected = []
            const NativeSocket = WebSocket
            window.RawSocket = NativeSocket
            window.WebSocket = class extends NativeSocket {
              constructor(...args) {
                super(...args)
                this.addEventListener('message', ({ data }) => {
                  if (typeof data !== 'string') return
                  const msg = JSON.parse(data)
                  const { pcm_base64, wav_base64, mp3_base64, ...fields } = msg
                  if (msg.type.endsWith('_audio_chunk')) {
                    window.audioTurn = msg.turn_id
                    fields.pcmDuration = atob(pcm_base64).length / 48000
                  }
                  window.wire.push({ ...fields, at: performance.now(), contextAt: window.ac?.currentTime })
                })
              }
            }
            const NativeWorklet = AudioWorkletNode
            window.AudioWorkletNode = class extends NativeWorklet {
              constructor(...args) {
                try { super(...args) } catch(error) {console.log('WORKLET_ERROR',error.message);throw error}
                this.port.addEventListener('message', ({ data }) => {
                  if (['speech_started', 'speech_ended'].includes(data.type))
                    window.vad.push({ type: data.type, at: performance.now() })
                })
              }
            }
            navigator.mediaDevices.getUserMedia = async () => new MediaStream()
            AudioContext.prototype.createMediaStreamSource = function () {
              
              window.ac = this
              const input = this.createGain()
              const make = this.createBufferSource.bind(this)
              this.createBufferSource = () => {
                const source = make(), start = source.start.bind(source), stop = source.stop.bind(source)
                source.start = (when = 0) => {
                  window.schedule.push({ turnId: window.audioTurn, at: performance.now(),
                    contextAt: this.currentTime, when: Math.max(when, this.currentTime),
                    duration: source.buffer.duration, rate: source.buffer.sampleRate })
                  return start(when)
                }
                source.stop = (...args) => {
                  window.stops.push({ at: performance.now(), contextAt: this.currentTime })
                  return stop(...args)
                }
                return source
              }
              const silence = this.createConstantSource()
              silence.offset.value = 0
              silence.connect(input)
              silence.start()
              window.feed = async file => {
                await this.resume()
                const bytes = Uint8Array.from(atob(clips[file]), x => x.charCodeAt(0))
                const source = make()
                source.buffer = await this.decodeAudioData(bytes.buffer)
                const pcm = source.buffer.getChannelData(0), step = Math.round(source.buffer.sampleRate / 100)
                let firstVoice = 0
                for (let i = 0; i < pcm.length; i += step) {
                  let energy = 0
                  for (let j = i; j < Math.min(i + step, pcm.length); j++) energy += pcm[j] * pcm[j]
                  if (Math.sqrt(energy / step) > 0.03) { firstVoice = i / source.buffer.sampleRate; break }
                }
                const when = this.currentTime + 0.1
                window.injected.push({ file, at: performance.now(),
                  voiceAt: performance.now() + (when - this.currentTime + firstVoice) * 1000 })
                source.connect(input)
                source.start(when)
              }
              return input
            }
          }, clips)
          page.on('websocket', socket => { callUrl = socket.url() })
          const inventory = async () => (await (await context.request.get(origin + '/auth/demo-reservations')).json())[1]
          const before = await inventory()
          await page.goto(origin + '/?latency=1&deterministic=' + (process.env.DETERMINISTIC || '0'))
          await page.evaluate(() => sessionStorage.setItem('booking-latency-scenario', 'correction'))
          assert.equal(await page.locator('#booking-model').inputValue(), 'gpt-5.4-mini')
          await page.getByText('Connected', { exact: true }).waitFor()
          await page.getByRole('button', { name: 'Enable microphone', exact: true }).click()
          await page.getByRole('button', { name: 'Disable microphone', exact: true }).waitFor({ timeout: 5000 })
          await page.getByRole('switch', { name: 'Hands-free' }).click()
          await page.waitForFunction(() => document.body.innerText.includes('Listening'))
          await page.waitForTimeout(300)
          await page.evaluate(file => window.feed(file), missingField(scenario) === 'date' ? 'recovery/missing-date.wav'
            : missingField(scenario) === 'time' ? 'recovery/ambiguous-time.wav'
            : scenario === 'correction' ? 'hands-free/correction.wav' : 'hands-free/pause.wav')
          const playing = page.getByText(/^Playing response/)
          await playing.waitFor()
          const drafts = () => page.evaluate(() => window.wire.filter(e => e.type === 'booking_draft' && !e.restored))
          let initial = await drafts()
          assert.equal(initial.length, 1)
          const recoveryField = missingField(scenario) ||
            (process.env.RECOVER_MISSING === '1' && initial[0].draft.date === null ? 'date' : null)
          if (recoveryField) {
            const incomplete = initial[0]
            assertIncomplete(incomplete, recoveryField)
            const questions = await page.evaluate(() => window.wire.filter(e => e.type === 'booking_question'))
            assert.equal(questions.length, 1)
            assert.equal(questions[0].field, recoveryField)
            assertUnconfirmed(await page.evaluate(() => window.wire))
            assert.deepEqual(await inventory(), before)
            result.recovery = { field: recoveryField, questionTurn: incomplete.turn_id,
              earlyYes: scenario === 'recovery_early_yes' }
            await playing.waitFor({ state: 'hidden' })
            await page.waitForFunction(() => document.body.innerText.includes('Listening'))
            if (result.recovery.earlyYes) {
              const count = await page.evaluate(() => window.wire.filter(e => e.type === 'turn_processed').length)
              await page.waitForTimeout(300)
              await page.evaluate(() => window.feed('latency/confirmation.wav'))
              await page.waitForFunction(count => window.wire.filter(e => e.type === 'turn_processed').length > count, count)
              await page.waitForFunction(() => document.body.innerText.includes('Listening'))
              assertUnconfirmed(await page.evaluate(() => window.wire))
              assert.deepEqual((await drafts()).at(-1).draft, incomplete.draft)
              assert.deepEqual(await inventory(), before)
            }
            const count = (await drafts()).length
            await page.waitForTimeout(300)
            await page.evaluate(file => window.feed(file), recoveryField === 'date' ? 'recovery/date-answer.wav' : 'recovery/time-answer.wav')
            await playing.waitFor()
            await page.waitForFunction(count => window.wire.filter(e => e.type === 'booking_draft' && !e.restored).length > count, count)
            const repaired = (await drafts()).at(-1)
            assertRepaired(incomplete, repaired, recoveryField)
            assert.deepEqual(await inventory(), before)
            result.recovery.answerTurn = repaired.turn_id
            result.recovery.verified = true
            initial = [repaired]
          }
          assert.deepEqual({ ...initial[0].draft, time: '7 PM' }, { date: 'Tomorrow', time: '7 PM', party_size: 4, guest_name: 'Priya' })
          assert.match(initial[0].draft.time.toLowerCase().replace(/[ .]/g, ''), /^(7|seven)pm$/)
          assert.deepEqual(await inventory(), before)
          if (['interruption', 'party', 'time'].includes(scenario)) {
            const oldTurn = initial[0].turn_id
            const stops = await page.evaluate(() => window.stops.length)
            await page.waitForTimeout(200)
            await page.evaluate(file => window.feed(file), scenario === 'party' ? 'deterministic/party.wav' : scenario === 'time' ? 'deterministic/time.wav' : 'conversation/interrupt.wav')
            await page.waitForFunction(count => window.stops.length > count, stops)
            result.interruption = await page.evaluate(count => {
              const detected = window.vad.filter(e => e.type === 'speech_started')[1].at
              const injected = window.injected.find(e => e.file === 'conversation/interrupt.wav' || e.file === 'deterministic/party.wav' || e.file === 'deterministic/time.wav')
              const stopped = window.stops[count].at
              return { detectedToStopMs: stopped - detected, callerOnsetToStopMs: stopped - injected.voiceAt,
                detectionMs: detected - injected.voiceAt, baseLatencyMs: (window.ac.baseLatency || 0) * 1000,
                outputLatencyMs: (window.ac.outputLatency || 0) * 1000 }
            }, stops)
            await page.waitForFunction(scenario => window.wire.filter(e => e.type === 'booking_draft' && !e.restored).length === 2, scenario)
            await playing.waitFor()
            const revised = await drafts()
            assert.equal(revised.length, 2)
            if (scenario === 'time') {
              assert.deepEqual({ ...revised[1].draft, time: initial[0].draft.time }, initial[0].draft)
              assert.match(revised[1].draft.time.toLowerCase().replace(/[ .]/g, ''), /^(8|eight)pm$/)
            } else {
              assert.deepEqual(revised[1].draft, { ...initial[0].draft, party_size: 6 })
            }
            assert.ok(revised[1].draft_version > initial[0].draft_version)
            const stale = await page.evaluate(oldTurn => {
              const start = window.wire.findIndex(e => e.type === 'turn_started' && e.interrupted_readback)
              return { start, late: window.wire.slice(start + 1).filter(e => e.type.endsWith('_audio_chunk') && e.turn_id === oldTurn).length }
            }, oldTurn)
            assert.ok(stale.start >= 0)
            assert.equal(stale.late, 0)
            result.interruptedTurn = oldTurn
            assert.deepEqual(await inventory(), before)
          }
          await playing.waitFor({ state: 'hidden' })
          await page.waitForFunction(() => document.body.innerText.includes('Listening'))
          await page.waitForTimeout(300)
          await page.evaluate(() => window.feed('latency/confirmation.wav'))
          await page.getByText('Call ended', { exact: true }).waitFor()
          const after = await inventory(), guests = ['interruption', 'party'].includes(scenario) ? 6 : 4
          assert.deepEqual(after, { ...before, reservations: before.reservations - 1, guests: before.guests - guests })
          const measured = await page.evaluate(() => ({
            wire: window.wire, schedule: window.schedule, vad: window.vad,
            latency: JSON.parse(sessionStorage.getItem('booking-latency-samples') || '[]'),
          }))
          Object.assign(result, measured, { before, after })
          const trace = measured.wire.filter(e => e.type === 'booking_trace').at(-1).events
          const commits = trace.filter(e => e.event === 'reservation_committed')
          assert.equal(commits.length, 1)
          result.reservationId = commits[0].reservation_id
          const replay = clips['latency/confirmation.wav']
          result.duplicateProbe = await page.evaluate(async ({ url, clip }) => {
            const socket = new window.RawSocket(url)
            socket.binaryType = 'arraybuffer'
            const events = []
            const done = new Promise((resolve, reject) => {
              const timer = setTimeout(() => reject(new Error('Duplicate probe timed out')), 25000)
              socket.addEventListener('error', () => { clearTimeout(timer); reject(new Error('Duplicate probe socket failed')) })
              let sent = false
              socket.addEventListener('message', async ({ data }) => {
                if (typeof data !== 'string') return
                const msg = JSON.parse(data)
                if (msg.type === 'booking_trace') events.push(...msg.events.filter(e => e.event === 'reservation_committed'))
                if (msg.type === 'booking_response' && msg.restored && !sent) {
                  sent = true
                  events.push({ type: 'restored', reservationId: msg.reservation_id })
                  const decoded = Uint8Array.from(atob(clip), x => x.charCodeAt(0))
                  const audio = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(decoded.buffer)
                  const channel = audio.getChannelData(0)
                  const pcm = new DataView(new ArrayBuffer(channel.length * 2))
                  for (let i = 0; i < channel.length; i++) pcm.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, channel[i])) * 32767), true)
                  socket.send(JSON.stringify({ type: 'turn_start', turn_id: 'duplicate-yes',
                    sample_rate: audio.sampleRate, channels: 1, format: 'pcm_s16le', hands_free: true }))
                  socket.send(pcm.buffer)
                  socket.send(JSON.stringify({ type: 'turn_end', turn_id: 'duplicate-yes', pcm_bytes: pcm.byteLength }))
                }
                if (msg.type === 'transcript') events.push({ type: 'transcript', text: msg.text })
                if (msg.type === 'booking_response' && !msg.restored) events.push({ type: 'response', status: msg.status })
                if (msg.type === 'turn_processed' && msg.turn_id === 'duplicate-yes') {
                  clearTimeout(timer)
                  resolve(events)
                }
              })
            })
            try { return await done } finally { socket.close() }
          }, { url: callUrl, clip: replay })
          assert.equal(result.duplicateProbe.find(e => e.type === 'restored')?.reservationId, result.reservationId)
          assert.ok(/^yes[.!]?$/i.test(result.duplicateProbe.find(e => e.type === 'transcript')?.text || ''))
          assert.equal(new Set(result.duplicateProbe.filter(e => e.event === 'reservation_committed').map(e => e.reservation_id)).size, 1)
          assert.ok(!result.duplicateProbe.some(e => e.type === 'response' && e.status === 'booked'))
          assert.deepEqual(await inventory(), after)
          result.status = 'passed'
        } catch (error) {
          result.error = error.stack
          Object.assign(result, await page.evaluate(() => ({
            wire: window.wire || [], schedule: window.schedule || [],
            latency: JSON.parse(sessionStorage.getItem('booking-latency-samples') || '[]'),
          })).catch(() => ({})))
          await page.screenshot({ path: path.join(output, round + '-' + scenario + '.png') }).catch(() => {})
        } finally {
          result.durationMs = performance.now() - started
          results.push(result)
          await fs.appendFile(path.join(output, 'samples.jsonl'), JSON.stringify(result) + String.fromCharCode(10))
          console.log(JSON.stringify({ round, scenario, status: result.status, error: result.error,
            samples: result.latency?.length, interruption: result.interruption }))
          await context.close()
        }
      }
    }
  } finally {
    await browser.close()
  }
  assert.ok(results.every(r => r.status === 'passed'), 'Live baseline includes failed calls')
}
main().catch(error => { console.error(error); process.exitCode = 1 })
