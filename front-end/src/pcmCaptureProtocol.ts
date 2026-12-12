export type PcmCapture = { port: MessagePort; sampleRate: number }

export type CaptureCommand =
  | { type: 'start'; turnId: string; chunkSamples: number; handsFree?: boolean }
  | { type: 'stop' | 'cancel'; turnId: string }
  | { type: 'listen'; listenerId: number | null }

export type CaptureMessage =
  | { type: 'pcm'; turnId: string; bytes: ArrayBuffer }
  | { type: 'stopped'; turnId: string }

export type SpeechMessage = { type: 'speech_started' | 'speech_ended'; listenerId: number }
