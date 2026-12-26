import { expect, test } from 'claude-code/testing'

import { claudeMdParts, isDeferred, mcpParts, mergeEntries, moveOut, sizes } from '../hooks/entries'

const entry = (name: string, from: string) => ({ name, from, trigger: `About ${name}.` })

test('an MCP server keeps its heading and gets a trigger', () => {
  const text = '# Servers\n\n## docs\nLong.\n## Inner\nMore.\n\n## hub\nStart.'
  const { text: out, moved } = moveOut(mcpParts(text, ['docs', 'hub']), [entry('d', 'mcp:docs')])
  expect(moved.d).toBe('Long.\n## Inner\nMore.')
  expect(out.includes('Long.')).toBe(false)
  expect(out.includes('## docs\nAbout d.')).toBe(true)
  expect(out.endsWith('\n\n## hub\nStart.')).toBe(true)
})

test('a CLAUDE.md section moves with its subsections, and no further', () => {
  const text = [
    'Contents of /a/CLAUDE.md (mine):', '', '# Rules', 'Intro.', '## Deploying', 'Blue.', '```', '# not a heading', '```',
    '### Rollback', 'Undo.', '## Style', 'Tabs.', '', 'Contents of /b/CLAUDE.md (theirs):', 'Other file.',
  ].join('\n')
  const lines = claudeMdParts(text)
  const { text: out, moved } = moveOut(lines, [entry('deploy', 'claude-md:Deploying')])
  expect(moved.deploy).toBe('Blue.\n```\n# not a heading\n```\n### Rollback\nUndo.')
  expect(out.includes('## Style\nTabs.')).toBe(true)
  const last = moveOut(lines, [entry('style', 'claude-md:Style')])
  expect(last.moved.style).toBe('Tabs.')
  expect(last.text.includes('Contents of /b/CLAUDE.md (theirs):\nOther file.')).toBe(true)
  expect(sizes(lines)['claude-md:Style']).toBe(5)
})

test('text with nothing to move is untouched', () => {
  const text = '# A\n\nB\n'
  expect(moveOut(claudeMdParts(text), [entry('x', 'claude-md:Nope')]).text).toBe(text)
})

test('the user config adds, changes and drops entries', () => {
  const defaults = { a: { from: 'mcp:a', trigger: 'A.' }, b: { from: 'mcp:b', trigger: 'B.', deferTools: ['mcp__b__*'] } }
  const list = mergeEntries(defaults, { a: false, b: { trigger: 'Mine.' }, c: { from: 'system:memory', trigger: 'C.' } })
  expect(list.map(e => `${e.name}=${e.trigger}`).join()).toBe('b=Mine.,c=C.')
  expect(isDeferred(list, 'mcp__b__x')).toBe(true)
  expect(isDeferred(list, 'Bash')).toBe(false)
})

test('a wrong config names the entry', () => {
  let said = ''
  try {
    mergeEntries({}, { x: { from: 'nowhere', trigger: 'X.' } })
  } catch (error) {
    said = String(error)
  }
  expect(said.includes('"x": "from" must be')).toBe(true)
})
