import { expect, test } from 'claude-code/testing'

const NOTE = "The Kotlin server doesn't know these files"

const lookUp = async ($: any, on: any, file: string, answer: string, ran = { exitCode: 0, stdout: `${NOTE}\n` }) => {
  on('process.run', () => ({ value: { stderr: '', ...ran } }))
  on('tool.call', () => ({ result: { result: answer } }))
  on('tool.register', (_: unknown, e: any) => ({ value: { tool: e.name } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const { context } = await $.tool.call({ tool: 'LSP', operation: 'findReferences', filePath: file, line: 1, character: 5 })
  return (context ?? []).join('\n')
}

test('usages come with the files the server does not know', async ($, on) => {
  expect(await lookUp($, on, '/p/A.kt', 'No references found.')).toBe(NOTE)
})

test('other languages get no note', async ($, on) => {
  expect(await lookUp($, on, '/p/a.ts', 'Found 1 reference')).toBe('')
})

test('an error gets no note', async ($, on) => {
  expect(await lookUp($, on, '/p/A.kt', 'Error performing findReferences: still loading')).toBe('')
})

test('a failed check is not passed over', async ($, on) => {
  const note = await lookUp($, on, '/p/A.kt', 'Found 1 reference', { exitCode: 1, stdout: '' })
  expect(note.startsWith("Couldn't check")).toBe(true)
})
