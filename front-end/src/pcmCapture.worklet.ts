import type { CaptureCommand, CaptureMessage, SpeechMessage } from './pcmCaptureProtocol'

declare class AudioWorkletProcessor {
  readonly port: MessagePort
}
declare const sampleRate: number
declare function registerProcessor(name: string, processor: typeof AudioWorkletProcessor): void

const energyWindowSeconds = 0.01
const noiseSampleSeconds = 0.12
const onsetSeconds = 0.035
const trailingSilenceSeconds = 1

class PcmCaptureProcessor extends AudioWorkletProcessor {
  private turn: { id: string; chunk: DataView; usedBytes: number } | null = null

  private listenerId: number | null = null
  private preRoll = new Float32Array(0)
  private preRollOffset = 0
  private preRollLength = 0
  private energyWindowSize = 0
  private energy = 0
  private energySamples = 0
  private noiseFloor = Infinity
  private noiseSamples = 0
  private predictive = false
  private onsetPeak = 0
  private onsetMin = Infinity
  private voicedSamples = 0
  private hasWords = false
  private resumedAt = Infinity
  private endpointMs = 1000
  private complete = false
  private quietSamples = 0
  private turnSamples = 0
  private speech: 'waiting' | 'speaking' | 'ended' = 'waiting'

  constructor() {
    super()
    this.port.onmessage = ({ data }: MessageEvent<CaptureCommand>) => {
      if (data.type === 'listen') {
        this.complete = false
        this.hasWords = false
        this.resumedAt = Infinity
        this.endpointMs = 1000
        this.predictive = !!data.predictive
        this.listenerId = data.listenerId
        this.speech = 'waiting'
        this.energyWindowSize = data.listenerId === null ? 0 : Math.max(1, Math.round(sampleRate * energyWindowSeconds))
        this.energy = 0
        this.energySamples = 0
        this.noiseFloor = Infinity
        this.noiseSamples = 0
        this.voicedSamples = 0
        this.quietSamples = 0
        this.turnSamples = 0
        this.preRollOffset = 0
        this.preRollLength = 0
        this.preRoll = new Float32Array(this.listenerId !== null ? Math.round(sampleRate * 0.2) : 0)
      } else if (data.type === 'endpoint') {
        if (this.turn?.id === data.turnId) {
          this.complete = data.complete
          this.hasWords = !!data.hasWords
        }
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
          this.port.postMessage({ type: 'stopped', turnId: data.turnId, ...(this.listenerId !== null && { endpointMs: this.endpointMs }) } satisfies CaptureMessage)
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
    for (const sample of samples) {
      this.energy += sample * sample
      this.energySamples++
      if (this.energySamples === this.energyWindowSize) {
        const rms = Math.sqrt(this.energy / this.energySamples)
        this.energy = 0
        this.energySamples = 0
        this.updateSpeech(rms, listenerId)
      }
    }
  }

  private updateSpeech(rms: number, listenerId: number) {
    const windowSize = this.energyWindowSize
    if (this.speech === 'waiting') {
      // Sample the quietest block just after listening starts. Keep the floor fixed
      // through the utterance so background audio can count as quiet between words.
      const calibrating = this.noiseSamples < sampleRate * noiseSampleSeconds
      if (calibrating) {
        this.noiseFloor = Math.min(this.noiseFloor, rms)
        this.noiseSamples += windowSize
      }
      const startThreshold = Math.max(calibrating ? 0.065 : 0.015, this.noiseFloor * 2.5)
      if (!this.voicedSamples) {
        this.onsetPeak = 0
        this.onsetMin = Infinity
      }
      this.onsetPeak = Math.max(this.onsetPeak, rms)
      this.onsetMin = Math.min(this.onsetMin, rms)
      this.voicedSamples = rms >= startThreshold ? this.voicedSamples + windowSize : 0
      // A fan can start after calibration. Keep pre-roll while checking
      // for speech modulation or a stronger onset.
      if (this.predictive && this.onsetPeak < 0.03 && this.onsetPeak < this.onsetMin * 1.5) {
        if (this.voicedSamples >= sampleRate * 0.1) {
          this.noiseFloor = this.onsetMin
          this.voicedSamples = 0
        }
        return
      }
      if (this.voicedSamples >= sampleRate * onsetSeconds) {
        this.speech = 'speaking'
        this.port.postMessage({ type: 'speech_started', listenerId } satisfies SpeechMessage)
      }
    } else if (this.speech === 'speaking') {
      this.turnSamples += windowSize
      const quietThreshold = Math.max(0.010, this.noiseFloor * 1.6)
      if (rms >= quietThreshold && this.quietSamples >= sampleRate * 0.12) {
        this.complete = false
        if (this.quietSamples >= sampleRate * 0.6) this.resumedAt = this.turnSamples
      }
      this.quietSamples = rms < quietThreshold ? this.quietSamples + windowSize : 0
      // Preserve a long hesitation. After a sustained second clause, allow a
      // shorter endpoint even when recognition trails the microphone.
      const resumed = this.hasWords && this.turnSamples - this.quietSamples - this.resumedAt >= sampleRate * 0.6
      this.endpointMs = this.complete ? 400 : resumed ? 650 : trailingSilenceSeconds * 1000
      if (this.quietSamples >= sampleRate * this.endpointMs / 1000 || this.turnSamples >= sampleRate * 30) {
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
