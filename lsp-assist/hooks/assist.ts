import type { EngineInterface } from 'claude-code'

import { hint, loading, usages } from './notes'
import { declarations, mentionsCommand, searched } from './search'
import type { Place } from './search'
import { unseen } from './unseen'

// A name declared in many places is too common for this to help.
const MAX_PLACES = 3
const MAX_LOOKUPS = 2
// How long a search may be held up for the language server.
const WAIT_MS = 1500

export type Session = {
  cwd: string
  /** Symbols Claude has been told about. */
  known: Set<string>
  /** Answers that took too long, for the next command's result. */
  late: string[]
  /** Lookups the language server hasn't answered yet. */
  running: number
}

/** Where the names a command searches for are declared. */
async function find($: EngineInterface, session: Session, command: string): Promise<Place[]> {
  const search = searched(command)
  const symbols = search.symbols.filter(symbol => !session.known.has(symbol))
  if (symbols.length === 0) return []
  const folder = search.folder ?? session.cwd
  const { stdout } = await $.process.run(mentionsCommand(symbols), { cwd: folder, timeoutMs: 3000 })
  const places = declarations(stdout, symbols, folder)
  return places.filter(p => places.filter(other => other.symbol === p.symbol).length <= MAX_PLACES)
}

/** The symbol's usages, how to wait while the project loads, or nothing without a server for the file. */
async function lookUp($: EngineInterface, session: Session, place: Place): Promise<string | undefined> {
  const { path: filePath, line, character } = place
  session.running += 1
  try {
    const ran = await $.tool.call({ tool: 'LSP', operation: 'findReferences', filePath, line, character })
    if (ran.deny !== undefined) return undefined
    const text = ran.isError ? String(ran.result) : ran.result.result
    if (/still loading/i.test(text)) return loading(place)
    if (!/^Found \d/.test(text)) return undefined
    return [usages(place, text), ...(await unseen($, session.cwd, place))].join('\n')
  } catch {
    return undefined
  } finally {
    session.running -= 1
  }
}

/** The usages if they come quickly, else how to wait for them now and the usages later. */
async function lookUpInTime($: EngineInterface, session: Session, place: Place): Promise<string | undefined> {
  let isLate = false
  const answer = lookUp($, session, place).then(text => {
    if (isLate && text !== undefined) session.late.push(text)
    return text
  })
  const timeout = $.clock.sleep(WAIT_MS).then(() => {
    isLate = true
    return loading(place)
  })
  return Promise.race([answer, timeout])
}

/** Notes on the symbols a command searches for. */
export async function assist($: EngineInterface, session: Session, command: string): Promise<string[]> {
  const places = await find($, session, command)
  for (const place of places) session.known.add(place.symbol)
  // Elsewhere, a lookup of ours could raise a permission question.
  const local = session.running > 0 ? [] : places.filter(p => p.path.startsWith(`${session.cwd}/`)).slice(0, MAX_LOOKUPS)
  const rest = places.filter(place => !local.includes(place))
  const notes = await Promise.all(local.map(place => lookUpInTime($, session, place)))
  return [...notes.filter(note => note !== undefined), ...(rest.length > 0 ? [hint(rest)] : [])]
}
