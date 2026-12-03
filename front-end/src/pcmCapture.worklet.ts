import type { CaptureCommand, CaptureMessage } from './pcmCaptureProtocol'

declare class AudioWorkletProcessor {
  readonly port: MessagePort
}
declare function registerProcessor(name: string, processor: typeof AudioWorkletProcessor): void

class PcmCaptureProcessor extends AudioWorkletProcessor {
  private turn: { id: string; chunk: DataView; usedBytes: number } | null = null

  constructor() {
    super()
    this.port.onmessage = ({ data }: MessageEvent<CaptureCommand>) => {
      if (data.type === 'start') {
        this.turn = { id: data.turnId, chunk: new DataView(new ArrayBuffer(2 * data.chunkSamples)), usedBytes: 0 }
      } else if (this.turn?.id === data.turnId) {
        this.flush(this.turn)
        this.turn = null
        this.port.postMessage({ type: 'stopped', turnId: data.turnId } satisfies CaptureMessage)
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

  process(inputs: Float32Array[][]) {
    const turn = this.turn
    const samples = inputs[0]?.[0]
    if (turn && samples) {
      for (const input of samples) {
        const sample = Math.max(-1, Math.min(1, input))
        turn.chunk.setInt16(turn.usedBytes, Math.round(sample * (sample < 0 ? 32768 : 32767)), true)
        turn.usedBytes += 2
        if (turn.usedBytes === turn.chunk.byteLength) {
          const chunkBytes = turn.chunk.byteLength
          this.flush(turn)
          turn.chunk = new DataView(new ArrayBuffer(chunkBytes))
        }
      }
    }
    return true
  }
}

registerProcessor('pcm-capture', PcmCaptureProcessor)
