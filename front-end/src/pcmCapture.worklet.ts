import type { CaptureCommand, CaptureMessage, SpeechMessage } from './pcmCaptureProtocol'

declare class AudioWorkletProcessor {
  readonly port: MessagePort
}
declare const sampleRate: number
declare function registerProcessor(name: string, processor: typeof AudioWorkletProcessor): void

class PcmCaptureProcessor extends AudioWorkletProcessor {
  private turn: { id: string; chunk: DataView; usedBytes: number } | null = null

  private listenerId: number | null = null
  private preRoll = new Float32Array(0)
  private preRollOffset = 0
  private preRollLength = 0
  private voicedSamples = 0
  private quietSamples = 0
  private turnSamples = 0
  private speech: 'waiting' | 'speaking' | 'ended' = 'waiting'

  constructor() {
    super()
    this.port.onmessage = ({ data }: MessageEvent<CaptureCommand>) => {
      if (data.type === 'listen') {
        this.listenerId = data.listenerId
        this.speech = 'waiting'
        this.voicedSamples = 0
        this.quietSamples = 0
        this.turnSamples = 0
        this.preRollOffset = 0
        this.preRollLength = 0
        this.preRoll = new Float32Array(this.listenerId !== null ? Math.round(sampleRate * 0.2) : 0)
      } else if (data.type === 'start') {
        this.turn = { id: data.turnId, chunk: new DataView(new ArrayBuffer(2 * data.chunkSamples)), usedBytes: 0 }
        if (data.handsFree) {
          const first = (this.preRollOffset - this.preRollLength + this.preRoll.length) % this.preRoll.length
          for (let offset = 0; offset < this.preRollLength; offset++) {
            this.write(this.turn, this.preRoll[(first + offset) % this.preRoll.length])
          }
        }
      } else if (this.turn?.id === data.turnId) {
        if (data.type === 'stop') {
          this.flush(this.turn)
          this.port.postMessage({ type: 'stopped', turnId: data.turnId } satisfies CaptureMessage)
        }
        this.turn = null
      }
    }
  }

  private flush(turn: NonNullable<PcmCaptureProcessor['turn']>) {
    if (turn.usedBytes === 0) return
    const buffer = turn.chunk.buffer as ArrayBuffer
    const bytes = turn.usedBytes === buffer.byteLength ? buffer : buffer.slice(0, turn.usedBytes)
    this.port.postMessage({ type: 'pcm', turnId: turn.id, bytes } satisfies CaptureMessage, [bytes])
    turn.usedBytes = 0
  }

  private write(turn: NonNullable<PcmCaptureProcessor['turn']>, input: number) {
    const sample = Math.max(-1, Math.min(1, input))
    turn.chunk.setInt16(turn.usedBytes, Math.round(sample * (sample < 0 ? 32768 : 32767)), true)
    turn.usedBytes += 2
    if (turn.usedBytes === turn.chunk.byteLength) {
      const chunkBytes = turn.chunk.byteLength
      this.flush(turn)
      turn.chunk = new DataView(new ArrayBuffer(chunkBytes))
    }
  }

  private detectSpeech(samples: Float32Array, listenerId: number) {
    let energy = 0
    for (const sample of samples) energy += sample * sample
    const rms = Math.sqrt(energy / samples.length)
    if (this.speech === 'waiting') {
      this.voicedSamples = rms >= 0.015 ? this.voicedSamples + samples.length : 0
      if (this.voicedSamples >= sampleRate * 0.035) {
        this.speech = 'speaking'
        this.port.postMessage({ type: 'speech_started', listenerId } satisfies SpeechMessage)
      }
    } else if (this.speech === 'speaking') {
      this.turnSamples += samples.length
      this.quietSamples = rms < 0.010 ? this.quietSamples + samples.length : 0
      if (this.quietSamples >= sampleRate * 0.8 || this.turnSamples >= sampleRate * 30) {
        this.speech = 'ended'
        this.port.postMessage({ type: 'speech_ended', listenerId } satisfies SpeechMessage)
      }
    }
  }

  process(inputs: Float32Array[][]) {
    const samples = inputs[0]?.[0]
    if (!samples?.length) return true
    if (this.turn) {
      for (const sample of samples) this.write(this.turn, sample)
    } else if (this.listenerId !== null) {
      for (const sample of samples) {
        this.preRoll[this.preRollOffset] = sample
        this.preRollOffset = (this.preRollOffset + 1) % this.preRoll.length
      }
      this.preRollLength = Math.min(this.preRoll.length, this.preRollLength + samples.length)
    }
    if (this.listenerId !== null) this.detectSpeech(samples, this.listenerId)
    return true
  }
}

registerProcessor('pcm-capture', PcmCaptureProcessor)
