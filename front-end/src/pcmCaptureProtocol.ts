export type PcmCapture = { port: MessagePort; sampleRate: number }

export type CaptureCommand =
  | { type: 'start'; turnId: string; chunkSamples: number }
  | { type: 'stop'; turnId: string }

export type CaptureMessage =
  | { type: 'pcm'; turnId: string; bytes: ArrayBuffer }
  | { type: 'stopped'; turnId: string }
