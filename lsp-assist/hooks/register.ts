import type { Register } from 'claude-code'

import { assist } from './assist'
import type { Session } from './assist'
import { withoutTool } from './notes'
import { TOOLS, argumentsOf, runTool } from './tools'
import { listsUsages, unseen } from './unseen'

const WHEN =
  'Use it instead of text search to find who uses a function, class or other symbol, and before renaming, deleting or ' +
  'changing the signature of one: findReferences on its name returns every usage in the project. The first call in a ' +
  'project may take a while; on "still loading", call again.'

export const register: Register = on => {
  const session: Session = { cwd: '', known: new Set(), late: [], running: 0 }

  on('session.start', async ($, e, next) => {
    session.cwd = e.cwd
    for (const tool of TOOLS) await $.tool.register(tool)
    return next(e)
  })

  // tool.run comes after the permission check, unlike tool.call.
  on('tool.run', { tool: ['mcp__lsp-assist__refactor', 'mcp__lsp-assist__read_symbol', 'mcp__lsp-assist__diagnostics'] }, async ($, e) => {
    const tool = TOOLS.find(one => e.tool.endsWith(`__${one.name}`))!
    const { text, isError } = await runTool($, session.cwd, tool.name, argumentsOf(e, tool))
    return isError ? { deny: text } : { result: text, content: [{ type: 'text', text }] }
  })

  on('tool.describe', { tool: 'LSP' }, async ($, e, next) => {
    const { description } = await next(e)
    return { description: `${description}\n\n${WHEN}`, isDeferred: false }
  })

  // The engine still names LSP among the tools to load first.
  on('prompt.attachment', { type: 'deferred_tools_delta' }, async ($, e, next) => {
    const { text } = await next(e)
    return { text: text === null ? null : withoutTool(text, 'LSP') }
  })

  // Our own lookups skip this hook.
  on('tool.call', { tool: 'LSP' }, async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny !== undefined || ran.isError || !listsUsages(e.operation, ran.result.result)) return ran
    const notes = await unseen($, session.cwd, { path: e.filePath, line: e.line, character: e.character })
    return notes.length === 0 ? ran : { ...ran, context: [...(ran.context ?? []), ...notes] }
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const [ran, notes] = await Promise.all([next(e), assist($, session, e.command).catch(() => [])])
    if (ran.deny !== undefined) return ran
    const context = [...(ran.context ?? []), ...session.late, ...notes]
    session.late = []
    return context.length === 0 ? ran : { ...ran, context }
  }).catch(($, e, next) => next(e))
}
