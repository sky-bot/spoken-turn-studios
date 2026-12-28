const { spawnSync } = require('node:child_process')
const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
process.chdir(path.resolve(__dirname, '..'))
const rounds = Number(process.env.ROUNDS || 2)
assert.ok(Number.isInteger(rounds) && rounds > 0, 'ROUNDS must be a positive integer')
const output = path.resolve(process.env.COMPARISON_DIR || '.tmp/speech-probe-comparison')
fs.mkdirSync(output, { recursive: true })
assert.ok(!fs.existsSync(path.join(output, 'samples.jsonl')), 'Use a fresh comparison directory')
let failed = false
const combined = []
for (let round = 1; round <= rounds; round++) {
  const modes = [['fixed', '0'], ['probe', '1']]
  if (round % 2 === 0) modes.reverse()
  for (const [label, mode] of modes) {
    const directory = path.join(output, label + '-' + round)
    const result = spawnSync(process.execPath, ['scripts/benchmark_main_live.cjs'], {
      stdio: 'inherit', env: { ...process.env, DETERMINISTIC: '1', PRECOMPUTE: '1', SPECULATION_PROBE: mode, SCENARIOS: 'pause,correction,interruption,party,time',
        START_ROUND: String(round), ROUNDS: String(round),
        BENCHMARK_CONFIGURATION: label, LIVE_BASELINE_DIR: directory }
    })
    failed ||= result.status !== 0
    const samples = path.join(directory, 'samples.jsonl')
    if (fs.existsSync(samples)) combined.push(fs.readFileSync(samples, 'utf8'))
    fs.writeFileSync(path.join(output, 'samples.jsonl'), combined.join(''))
  }
}
if (failed) process.exitCode = 1
