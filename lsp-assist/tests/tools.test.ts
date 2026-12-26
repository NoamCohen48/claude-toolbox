import { expect, test } from 'claude-code/testing'

import { TOOLS, argumentsOf } from '../hooks/tools'

test('only the arguments of the tool are passed on', () => {
  const call = { operation: 'rename', file: 'a.ts', symbol: 'a', newName: 'b' }
  expect(argumentsOf({ tool: 'mcp__lsp-assist__refactor', tool_use_id: 'x', ...call }, TOOLS[0]!)).toEqual(call)
})
