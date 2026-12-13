export type PcmStream = { chunks: Uint8Array[]; done: boolean }
export const speechRate = 24_000

export function decodePcm(encoded: unknown) {
  if (typeof encoded !== 'string' || !encoded || encoded.length > 5120) return
  try {
    const data = atob(encoded)
    if (data.length % 2 === 0) return Uint8Array.from(data, c => c.charCodeAt(0))
  } catch {
    return
  }
}

// Keep a native replay control without decoding or playing the stream twice.
export function replayWav(chunks: Uint8Array[]) {
  const size = chunks.reduce((total, chunk) => total + chunk.length, 0)
  const bytes = new Uint8Array(44 + size)
  const header = new DataView(bytes.buffer)
  const tag = (offset: number, text: string) => bytes.set(new TextEncoder().encode(text), offset)
  tag(0, 'RIFF')
  header.setUint32(4, size + 36, true)
  tag(8, 'WAVEfmt ')
  header.setUint32(16, 16, true)
  header.setUint16(20, 1, true)
  header.setUint16(22, 1, true)
  header.setUint32(24, speechRate, true)
  header.setUint32(28, speechRate * 2, true)
  header.setUint16(32, 2, true)
  header.setUint16(34, 16, true)
  tag(36, 'data')
  header.setUint32(40, size, true)
  let offset = 44
  for (const chunk of chunks) {
    bytes.set(chunk, offset)
    offset += chunk.length
  }
  return new Blob([bytes], { type: 'audio/wav' })
}
