import { expect, test } from 'claude-code/testing'

import { usages, withoutTool } from '../hooks/notes'

const place = { symbol: 'run', path: '/p/a.ts', line: 1, character: 5 }

test('a long answer is cut at a line and says so', () => {
  const text = usages(place, Array.from({ length: 900 }, (_, i) => `  Line ${i}:1`).join('\n'))
  expect(text.length < 3500).toBe(true)
  expect(/Line \d+:1\n\(cut short/.test(text)).toBe(true)
})

test('only the named tool leaves the list', () => {
  expect(withoutTool('Load with ToolSearch:\nCronList\nLSP\nLSPX', 'LSP')).toBe('Load with ToolSearch:\nCronList\nLSPX')
})
