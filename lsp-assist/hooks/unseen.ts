/** Usages in Kotlin and Java files the language server doesn't know, which it leaves out. */
import type { EngineInterface } from 'claude-code'

import type { Place } from './search'

const TIMEOUT_MS = 20_000
const FAILED = "Couldn't check whether there are usages in files that the language server doesn't know."

/** Whether an LSP answer is about usages, and not an error. */
export const listsUsages = (operation: string, answer: string) =>
  ['findReferences', 'goToImplementation', 'incomingCalls'].includes(operation) && !/^(Error|No LSP server)/.test(answer)

/** A note on the files that mention the symbol, if there are any. */
export async function unseen($: EngineInterface, cwd: string, place: Omit<Place, 'symbol'>): Promise<string[]> {
  if (!/\.(kts?|java)$/.test(place.path)) return []
  try {
    const { exitCode, stdout } = await $.process.run([`${$.plugin.root}/bin/lsp-tool`, 'unseen_usages'], {
      cwd,
      stdin: JSON.stringify({ file: place.path, line: place.line, character: place.character }),
      timeoutMs: TIMEOUT_MS,
    })
    const note = stdout.trim()
    return exitCode !== 0 ? [FAILED] : note ? [note] : []
  } catch {
    return [FAILED]
  }
}
