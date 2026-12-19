export type PcmCapture = { port: MessagePort; sampleRate: number }

export type CaptureCommand =
  | { type: 'start'; turnId: string; chunkSamples: number; handsFree?: boolean }
  | { type: 'stop' | 'cancel'; turnId: string }
  | { type: 'endpoint'; turnId: string; complete: boolean; hasWords?: boolean }
  | { type: 'listen'; listenerId: number | null; predictive?: boolean }

export type CaptureMessage =
  | { type: 'pcm'; turnId: string; bytes: ArrayBuffer }
  | { type: 'stopped'; turnId: string; endpointMs?: number }

export type SpeechMessage = { type: 'speech_started' | 'speech_ended'; listenerId: number }
