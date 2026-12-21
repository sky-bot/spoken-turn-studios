// Measure live speech scheduling and response onset during a checked booking call.
const { chromium } = require('playwright-core')
const { randomUUID } = require('node:crypto')
const { readFileSync } = require('node:fs')
const assert = require('node:assert/strict')

const origin = 'http://127.0.0.1:' + Number(process.argv[2] || 8144)
const clips = ['hands-free/pause', 'latency/confirmation']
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
  assert.ok(before.guests >= 4 && before.reservations >= 1, 'Need space for four tomorrow')
  const page = await context.newPage()
  page.setDefaultTimeout(48000)
  await page.addInitScript(clips => {
    window.arrivals=[]
    window.WebSocket = class extends WebSocket {
      constructor(...args) {
        super(...args)
        this.addEventListener('message', ({data}) => {
          if(typeof data!=='string')return
          const message=JSON.parse(data)
          if(message.type?.endsWith('_audio_chunk')) {
            window.streamTurn=message.turn_id
            window.arrivals.push({turnId:message.turn_id, at:performance.now(),
              contextAt:window.demoAudioContext?.currentTime,
              duration:atob(message.pcm_base64).length/48000})
          }
        })
      }
    }
    navigator.mediaDevices.getUserMedia = async () => new MediaStream()
    AudioContext.prototype.createMediaStreamSource = function () {
      const ac=this
      window.demoAudioContext=ac

      const make=this.createBufferSource.bind(this)
      window.liveSchedule=[]
      
      window.startCapture = async () => {}
      this.createBufferSource=()=>{
        const source=make()
        const start=source.start.bind(source), stop=source.stop.bind(source)
        source.start=(when=0)=>{

          window.liveSchedule.push({turnId:window.streamTurn, requestedAt:performance.now(), contextAt:ac.currentTime, when:Math.max(when,ac.currentTime),
            duration:source.buffer.duration,rate:source.buffer.sampleRate})
          start(when)
        }
        source.stop=()=>stop()
        return source
      }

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
  await page.evaluate(()=>sessionStorage.setItem('booking-latency-scenario','correction'))
  await page.getByText('Connected', { exact: true }).waitFor()
  await button('Enable microphone').click()
  await page.getByRole('switch', { name: 'Hands-free' }).click()
  await page.waitForTimeout(1400)
  const fs = require('node:fs'), dir=(process.env.DEMO_CAPTURE_DIR || '.tmp/playback-check')+'/'
  fs.mkdirSync(dir,{recursive:true})
  await page.addStyleTag({content:`
  .model-helper,.model-summary,.model-pricing-note,.booking-draft:has(>button){display:none!important}.model-choices{padding:12px 20px!important;margin:0!important}.hands-free-status{margin-bottom:8px!important} body{width:850px;background:#edf2f6}main{margin:18px auto!important;padding:0!important;width:790px!important}
  h1,.intro,.turn-timings{display:none!important}.recording-stage{padding:16px!important}.mic-icon{display:none!important}
  .masthead-inner{min-height:54px!important}.recording-header,.recording-footer,.booking-draft,.transcript{padding:12px 20px!important}
  .recorder{width:100%!important} .booking-draft p{margin:5px 0}.booking-draft ol{font-size:12px}
  aside{position:fixed;top:0;right:0;width:590px;height:900px;background:#102d35;color:#fff;padding:68px 50px;display:flex;flex-direction:column}
  aside small{font:600 15px Segoe UI;letter-spacing:2px;color:#87e1bf}aside h2{font:46px Georgia;line-height:1.12;margin:28px 0 30px}
  aside p{font:23px/1.5 Segoe UI;color:#d6e8e9;margin:0 0 20px}
  aside footer{margin-top:auto;border-top:1px solid #41606a;padding-top:24px}aside b{display:block;font:38px Georgia;margin:12px 0}
  aside code{font:18px Consolas;display:block;margin:14px 0;color:#98f2ce}
  `})
  await page.evaluate(()=>document.body.append(document.createElement('aside')))
  async function card(step,title,caption,inv=before,receipt=''){
    await page.evaluate(({step,title,caption,inv,receipt})=>{
      document.querySelector('aside').innerHTML='<small>VOICE BOOKING &nbsp; / &nbsp; 0'+step+'</small><h2>'+title+'</h2><p>'+caption+'</p><code>'+receipt+'</code><footer><small>TOMORROW &nbsp; / &nbsp; AVAILABLE</small><b>'+inv.reservations+' bookings &nbsp; · &nbsp; '+inv.guests+' seats</b><p style="font-size:16px">Edge · Synthetic caller · Live Deepgram + GPT-5.4 mini</p></footer>'
    },{step,title,caption,inv,receipt})
  }
  await page.evaluate(()=>window.startCapture())
  await card(1,'A booking, spoken naturally','The caller pauses, then gives the party size and name. The agent keeps one booking draft.')
  await page.waitForTimeout(900)

  await speak(0)
  await playing.waitFor()
  assert.equal(drafts().length, 1)
  const original = drafts()[0]
  assert.equal(original.draft.party_size, 4)
  await card(2,'Check the details','The agent reads back tomorrow at 7 PM for four guests, under Priya. Nothing is booked until the caller confirms.')
  await playing.waitFor({ state: 'hidden' })
  await page.waitForFunction(() => document.body.innerText.includes('Listening'))
  await page.waitForTimeout(500)
  await card(3,'Confirm and close','A spoken yes saves the reservation. The agent thanks the caller and turns off the microphone.')
  await speak(1)
  await page.getByText('Call ended', { exact: true }).waitFor()
  const after = await inventory()
  assert.deepEqual(after, { ...before, guests: before.guests - 4, reservations: before.reservations - 1 })
  const trace = events.filter(e => e.type === 'booking_trace').at(-1).events
  assert.equal(trace.filter(e => e.event === 'reservation_committed').length, 1)
  await card(4,'Reservation confirmed','One booking saved. The microphone is off and the call has ended.', after)
  await page.waitForTimeout(2600)
  const measured=await page.evaluate(()=>({arrivals:window.arrivals, schedule:window.liveSchedule,
    latency:JSON.parse(sessionStorage.getItem('booking-latency-samples')||'[]')}))
  if(process.env.PLAYBACK_OUT) fs.appendFileSync(process.env.PLAYBACK_OUT,JSON.stringify({
    condition:process.env.PLAYBACK_CONDITION,...measured})+'\n')
  fs.writeFileSync(dir+'schedule.json',JSON.stringify(await page.evaluate(()=>window.liveSchedule)))
  fs.writeFileSync(dir+'trace.json',JSON.stringify({before,after,trace},null,2))
  console.log(JSON.stringify({ before, after, trace }, null, 2))
}

;(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--autoplay-policy=no-user-gesture-required'] })
  try { await run(browser) } finally { await browser.close() }
})().catch(error => { console.error(error); process.exitCode = 1 })

