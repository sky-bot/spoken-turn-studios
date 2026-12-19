const { chromium } = require('playwright-core')
const fs = require('fs')
const crypto = require('crypto')
const path = require('path')

async function main() {
  const baseUrl = process.env.DEMO_URL || 'http://127.0.0.1:5174'
  const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true, args: ['--autoplay-policy=no-user-gesture-required'] })
  const context = await browser.newContext({ permissions: ['microphone'] })
  const page = await context.newPage()
  await page.addInitScript(() => {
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
  const signup = await context.request.post(`${baseUrl}/auth/signup`, { data: { username: user, email: `${user}@example.com`, password: 'DemoPassword123!' } })
  if (!signup.ok()) throw new Error(`signup ${signup.status()} ${await signup.text()}`)
  await page.reload()
  await page.evaluate(() => sessionStorage.setItem('booking-latency-scenario', 'correction'))
  await page.goto(`${baseUrl}/?latency=1`)
  await page.getByRole('button', { name: 'Enable microphone' }).click()
  await page.getByRole('switch', { name: 'Hands-free' }).click()
  await page.waitForFunction(() => document.body.innerText.includes('Listening'), undefined, { timeout: 15000 })
  const clip = fs.readFileSync(path.resolve(__dirname, '../tests/fixtures/hands-free/pause.wav')).toString('base64')
  const duration = await page.evaluate((data) => window.feedFixture(data), clip)
  console.log('fixture_seconds', duration)
  await page.waitForFunction(() => (JSON.parse(sessionStorage.getItem('booking-latency-samples') || '[]')).length > 0, undefined, { timeout: 40000 })
  const samples = await page.evaluate(() => sessionStorage.getItem('booking-latency-samples'))
  console.log('samples', samples)
  if (process.env.BENCHMARK_OUT) fs.appendFileSync(process.env.BENCHMARK_OUT,
    JSON.stringify({ condition: process.env.BENCHMARK_CONDITION, sample: JSON.parse(samples)[0] }) + '\n')
  await page.waitForFunction(() => !document.body.innerText.includes('Playing response…') &&
    document.body.innerText.includes('Listening'), undefined, { timeout: 15000 })
  console.log('readback', (await page.locator('body').innerText()).slice(-1800))
  await browser.close()
}
main().catch((error) => { console.error(error); process.exitCode = 1 })
