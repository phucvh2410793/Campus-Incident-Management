import { spawnSync } from 'node:child_process'
import { readdirSync } from 'node:fs'

// Discover all test files so new regression suites are included automatically.
const files = readdirSync(import.meta.dirname)
  .filter(name => /^test-.*\.ts$/.test(name))
  .sort()
let failed = false
for (const file of files) {
  const result = spawnSync(process.execPath, ['--experimental-strip-types', file], {
    cwd: import.meta.dirname,
    stdio: 'inherit',
  })
  if (result.status !== 0) failed = true
}
process.exitCode = failed ? 1 : 0
