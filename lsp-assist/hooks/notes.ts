/** What Claude reads after a search. */
import type { Place } from './search'

const MAX_LENGTH = 3000

const at = (p: Place) => `${p.path}:${p.line}:${p.character}`

/** The usages the language server found for one symbol. */
export const usages = (place: Place, answer: string) => {
  const isLong = answer.length > MAX_LENGTH
  const shown = isLong ? answer.slice(0, answer.lastIndexOf('\n', MAX_LENGTH)) : answer
  return [
    `LSP findReferences for \`${place.symbol}\`, declared at ${at(place)} (looked up for you, declaration included):`,
    shown.trim(),
    ...(isLong ? ['(cut short: call LSP yourself for the full list)'] : []),
    'Unlike text search, this tells the symbol from others with its name. It leaves out strings, docs, reflection and generated code.',
  ].join('\n')
}

const call = (p: Place) =>
  `- ${p.symbol}: {"operation": "findReferences", "filePath": "${p.path}", "line": ${p.line}, "character": ${p.character}}`

/** The calls Claude can make for symbols that were not looked up. */
export const hint = (places: readonly Place[]) =>
  [
    'To find who uses these, or before you rename, delete or change one, check with the LSP tool: text search misses',
    'aliases and matches unrelated names.',
    ...places.map(call),
  ].join('\n')

/** For a symbol whose project the language server is still loading. */
export const loading = (place: Place) =>
  [
    `The language server is loading this project, which can take a minute or more. The usages of \`${place.symbol}\` will come with`,
    'a later command once it is ready, so carry on meanwhile. Only before you edit, or advise on, a rename, deletion or signature',
    'change of it is it worth waiting for them, with the LSP tool:',
    call(place),
  ].join('\n')

/** The list of tools behind ToolSearch, without one that is already loaded. */
export const withoutTool = (text: string, tool: string) =>
  text.split('\n').filter(line => line.trim() !== tool).join('\n')
