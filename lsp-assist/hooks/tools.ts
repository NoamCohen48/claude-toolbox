import type { EngineInterface, ToolSpec } from 'claude-code'

const FILE = { type: 'string', description: 'Path of a TypeScript, JavaScript, Python, Rust, Java or Kotlin file' }

export const TOOLS: ToolSpec[] = [
  {
    name: 'refactor',
    title: 'Refactor',
    description: [
      'Changes code through the language server, in every file it affects. Use it instead of editing by hand or with sed.',
      '- rename: a symbol and all its usages. Name it with `symbol`, as declared in `file` (`Outer.name` for a member). Undone if it causes errors. Lists where the old name is left in docs and strings.',
      '- moveFile: to `newPath`, updating imports. TypeScript, JavaScript, Rust and Java only.',
      '- listActions: the fixes and refactorings offered for the file, a `symbol` or a `line`, such as adding missing imports, organizing imports or extracting a function.',
      '- applyAction: one of those, by its title.',
      '- delete: a symbol with its comments, only if nothing uses it. Otherwise lists the uses, so it also answers whether something is safe to delete.',
      'Read a changed file again before you edit it.',
    ].join('\n'),
    inputSchema: {
      type: 'object',
      properties: {
        operation: { type: 'string', enum: ['rename', 'moveFile', 'listActions', 'applyAction', 'delete'] },
        file: FILE,
        symbol: { type: 'string' },
        line: { type: 'integer', minimum: 1, description: 'Only for a local variable, or when the name is ambiguous' },
        newName: { type: 'string' },
        newPath: { type: 'string' },
        action: { type: 'string' },
      },
      required: ['operation', 'file'],
    },
    isDeferred: false,
    runsCode: true,
  },
  {
    name: 'read_symbol',
    title: 'Read symbol',
    description:
      'Shows the code of one function, class or other symbol, with its comments and line numbers, without the rest of the file. Pass `symbol` alone to find it anywhere in the repository, as `Outer.name` for a member. Pass `file` alone for an outline: every declaration with its lines. Use it instead of reading a long file or grepping for a definition.',
    inputSchema: {
      type: 'object',
      properties: { symbol: { type: 'string' }, file: FILE, line: { type: 'integer', minimum: 1 } },
    },
    isDeferred: false,
    isReadOnly: true,
    isConcurrencySafe: true,
  },
  {
    name: 'diagnostics',
    title: 'Diagnostics',
    description:
      'Compiler errors and warnings from the language server, faster than a build. Checks `files`, or without them every file git reports as changed. Use it after editing code; a build or type check still has the last word.',
    inputSchema: { type: 'object', properties: { files: { type: 'array', items: FILE } } },
    isDeferred: false,
    runsCode: true,
  },
]

/** The arguments a call gave, without what the engine carries beside them. */
export const argumentsOf = (call: object, tool: ToolSpec) => {
  const names = Object.keys((tool.inputSchema as { properties: object }).properties)
  return Object.fromEntries(Object.entries(call).filter(([name]) => names.includes(name)))
}

export async function runTool($: EngineInterface, cwd: string, tool: string, input: object): Promise<{ text: string; isError: boolean }> {
  const { exitCode, stdout, stderr } = await $.process.run([`${$.plugin.root}/bin/lsp-tool`, tool], {
    cwd,
    stdin: JSON.stringify(input),
    timeoutMs: 600_000,
  })
  const text = stdout.trim() || stderr.trim().split('\n').slice(-3).join('\n')
  return { text, isError: exitCode !== 0 }
}
