import { expect, mock, test } from 'claude-code/testing'

const ROW = 'src/config.ts\x0042\x00export function loadConfig() {\n'
const FOUND = 'Found 2 references across 2 files:\n\nsrc/config.ts:\n  Line 42:17\n\nsrc/hub.ts:\n  Line 79:19'

/** Runs the same search twice, with `answer` standing for the language server. */
const searchTwice = async ($: any, on: any, answer: () => unknown, between = () => {}) => {
  const clock = mock.clock(on)
  on('tool.register', (_: unknown, e: any) => ({ value: { tool: e.name } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: ROW, stderr: '' } }))
  on('tool.call', (_: unknown, e: any) => (e.tool === 'LSP' ? answer() : { result: {} }))
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const search = async (): Promise<string> =>
    ((await $.tool.call({ tool: 'Bash', command: 'grep -rn loadConfig .' })).context ?? []).join('\n')
  const first = search()
  await clock.advance(2000)
  const shown = await first
  between()
  await clock.advance(0)
  return [shown, await search()] as const
}

test('LSP is kept in the prompt', async ($, on) => {
  on('tool.describe', () => ({ description: 'Core.', isDeferred: true }))
  const { description, isDeferred } = await $.tool.describe({ tool: 'LSP', description: 'Core.' } as never)
  expect(isDeferred).toBe(false)
  expect(description.startsWith('Core.')).toBe(true)
})

test('a search for a symbol brings its usages, once', async ($, on) => {
  const [first, second] = await searchTwice($, on, () => ({ result: { result: FOUND } }))
  expect(first.includes('src/hub.ts:\n  Line 79:19')).toBe(true)
  expect(second).toBe('')
})

test('while the project loads, Claude gets the call to make', async ($, on) => {
  const [first] = await searchTwice($, on, () => ({ result: { result: 'Error: still loading. Retry.' } }))
  expect(first.includes('"filePath": "/p/src/config.ts", "line": 42, "character": 17')).toBe(true)
})

test('without a server for the file, nothing is added', async ($, on) => {
  const [first] = await searchTwice($, on, () => ({ result: { result: 'No LSP server available for .ts' } }))
  expect(first).toBe('')
})

test('an answer that takes too long comes with the next command', async ($, on) => {
  let reply: (value: unknown) => void = () => undefined
  const slow = new Promise(resolve => {
    reply = resolve
  })
  const [first, second] = await searchTwice($, on, () => slow, () => reply({ result: { result: FOUND } }))
  expect(first.includes('is loading this project')).toBe(true)
  expect(second.includes('Line 79:19')).toBe(true)
})
