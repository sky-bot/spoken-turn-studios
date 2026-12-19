const { chromium } = require('playwright-core')
const fs = require('fs')
const crypto = require('crypto')
const path = require('path')

async function main() {
  const baseUrl = process.env.DEMO_URL || 'http://127.0.0.1:5174'
  const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true, args: ['--autoplay-policy=no-user-gesture-required'] })
  try {
    const context = await browser.newContext({ permissions: ['microphone'] })
    const page = await context.newPage()
    await page.addInitScript(() => {
      window.trace = []
      window.turns = 0
      window.WebSocket = class extends WebSocket {
        constructor(...args) {
          super(...args)
          this.addEventListener('message', ({data}) => {
            if (typeof data !== 'string') return
            const msg = JSON.parse(data)
          if (msg.type === 'turn_started') window.turns++
          if (msg.speech_connection && window.trace.length) window.trace.at(-1).speech = msg.speech_connection
          if (msg.type === 'draft_timing' && window.trace.length) {
            Object.assign(window.trace.at(-1), { hit: msg.hit, speculativeCalls: msg.speculative_calls })
          }
          if (msg.live_timing_ms) window.trace.push(msg.live_timing_ms)
          })
        }
      }
      const ctx = new AudioContext()
      const dest = ctx.createMediaStreamDestination()
      navigator.mediaDevices.getUserMedia = async () => dest.stream
      window.feedFixture = async (data) => {
        await ctx.resume()
        const binary = atob(data)
        const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0))
        const audio = await ctx.decodeAudioData(bytes.buffer)
        const source = ctx.createBufferSource()
        source.buffer = audio
        source.connect(dest)
        source.start()
        return audio.duration
      }
    })
    const user = `stream${crypto.randomBytes(4).toString('hex')}`
    await page.goto(baseUrl)
    const signup = await context.request.post(`${baseUrl}/auth/signup`, { data: { username: user, email: `${user}@example.com`, password: crypto.randomUUID() } })
    if (!signup.ok()) throw new Error(`signup ${signup.status()} ${await signup.text()}`)
    await page.reload()
    await page.evaluate(() => sessionStorage.setItem('booking-latency-scenario', 'correction'))
    await page.goto(`${baseUrl}/?latency=1&lead=${process.env.LEAD ?? 1}&adaptive=${process.env.ADAPTIVE || 0}&precompute=${process.env.PRECOMPUTE || 0}`)
    await page.getByRole('button', { name: 'Enable microphone' }).click()
    await page.getByRole('switch', { name: 'Hands-free' }).click()
    await page.waitForFunction(() => document.body.innerText.includes('Listening'), undefined, { timeout: 15000 })
    const fixture = process.env.FIXTURE || 'pause'
    if (!['pause', 'correction', 'fan', 'silence'].includes(fixture)) throw new Error('Unknown fixture')
    const clip = fs.readFileSync(path.resolve(__dirname, `../tests/fixtures/hands-free/${fixture}.wav`)).toString('base64')
    for (let i = 0; i < Number(process.env.TURNS || 1); i++) {
      const input = i === 0 && process.env.TURNS === '2'
        ? fs.readFileSync(path.resolve(__dirname, '../tests/fixtures/latency/follow-up.wav')).toString('base64')
        : clip
      await page.waitForTimeout(300)
      const duration = await page.evaluate((data) => window.feedFixture(data), input)
      console.log('fixture_seconds', duration)
      if (input === clip && ['fan', 'silence'].includes(fixture)) {
        await page.waitForTimeout(duration * 1000 + 1500)
        if (await page.evaluate(() => window.turns) !== i) throw new Error('Unexpected noise turn')
        return
      }
      await page.waitForFunction(count => (JSON.parse(sessionStorage.getItem('booking-latency-samples') || '[]')).length > count, i, { timeout: 40000 })
      const samples = await page.evaluate(() => sessionStorage.getItem('booking-latency-samples'))
      if (input === clip) {
        if (await page.evaluate(() => window.turns) !== i + 1) throw new Error('Split turn')
        const body = await page.locator('body').innerText()
        if (!/for 4 guests, under Priya/i.test(body)) throw new Error('Unexpected read-back')
      }
      const timing = await page.evaluate(() => window.trace.at(-1))
      if (process.env.BENCHMARK_OUT) fs.appendFileSync(process.env.BENCHMARK_OUT,
        JSON.stringify({ fixture, condition: process.env.BENCHMARK_CONDITION, timing, sample: {...JSON.parse(samples)[i], scenario: input === clip ? 'readback' : 'follow-up'} }) + '\n')
      await page.waitForFunction(() => !document.body.innerText.includes('Playing response…') &&
        document.body.innerText.includes('Listening'), undefined, { timeout: 15000 })
    }
  } finally {
  await browser.close()
  }
}
main().catch((error) => { console.error(error); process.exitCode = 1 })
