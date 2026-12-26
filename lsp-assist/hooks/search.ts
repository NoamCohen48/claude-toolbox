/** Finding, in a shell text search, the code symbol it is looking for. */

/** Files a language server covers. */
const SOURCES = ['ts', 'tsx', 'mts', 'cts', 'js', 'jsx', 'mjs', 'cjs', 'py', 'pyi', 'rs', 'java', 'kt', 'kts']

const KEYWORDS = new Set(
  ('abstract async await case class const data def else enum export extends final from func function import interface ' +
    'internal object open override private protected public return sealed self static struct super suspend this trait ' +
    'type typealias void while with true false null None').split(' '),
)

const MAX_SYMBOLS = 5

export type Place = { symbol: string; path: string; line: number; character: number }

/** Shell words, with quotes removed; operators are words of their own. */
const words = (command: string) => {
  const found: string[] = []
  const token = /\s*(\|\||&&|[|;&\n()]|(?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s|;&()"'\\])+)/g
  for (const [, word] of command.matchAll(token)) {
    found.push(
      word!.replace(/"((?:\\.|[^"\\])*)"|'([^']*)'/g, (_, double?: string, single?: string) =>
        double === undefined ? single ?? '' : double.replace(/\\(["\\$`])/g, '$1'),
      ),
    )
  }
  return found
}

const isOperator = (word: string) => /^(\|\||&&|[|;&\n()])$/.test(word)

/** The names a command's grep or rg calls search for, and the folder they run in. */
export const searched = (command: string): { symbols: string[]; folder?: string } => {
  const symbols = new Set<string>()
  let folder: string | undefined
  let part: string[] = []
  let isPiped = false

  const finish = () => {
    if (part[0] === 'cd' && part[1]?.startsWith('/')) folder = part[1]
    if (part[0] === 'git' && part[1] === '-C') {
      if (part[2]?.startsWith('/') && part[3] === 'grep') folder = part[2]
      part.splice(1, 2)
    }
    const start = part[0] === 'git' && part[1] === 'grep' ? 2 : /^(e|f|z)?grep$|^rg$/.test(part[0] ?? '') ? 1 : 0
    // A grep that filters another command's output isn't looking through code.
    if (start === 0 || isPiped) return
    const args = part.slice(start)
    const flagged = args.flatMap((arg, i) => (arg === '-e' || arg === '--regexp' ? [args[i + 1] ?? ''] : []))
    const patterns = flagged.length > 0 ? flagged : args.filter(arg => !arg.startsWith('-')).slice(0, 1)
    for (const pattern of patterns) {
      const plain = pattern.replace(/\\[a-zA-Z]|\[[^\]]*\]/g, ' ')
      for (const [name] of plain.matchAll(/[A-Za-z_$][\w$]{2,}/g)) {
        if (!KEYWORDS.has(name)) symbols.add(name)
      }
    }
  }

  for (const word of [...words(command), ';']) {
    if (!isOperator(word)) {
      part.push(word)
      continue
    }
    finish()
    part = []
    isPiped = word === '|'
  }
  return { symbols: [...symbols].slice(0, MAX_SYMBOLS), ...(folder === undefined ? {} : { folder }) }
}

/** Lists every line that mentions one of the symbols, as `path\0line\0text`. */
export const mentionsCommand = (symbols: readonly string[]) => [
  'git', 'grep', '--untracked', '-nzIwF', ...symbols.flatMap(s => ['-e', s]),
  '--', ...SOURCES.map(extension => `*.${extension}`),
]

const escape = (text: string) => text.replace(/[$]/g, '\\$&')

/** The declarations of the symbols among the lines `mentionsCommand` printed. */
export const declarations = (output: string, symbols: readonly string[], folder: string): Place[] => {
  const kinds = symbols.map(symbol => ({
    symbol,
    named: new RegExp(
      `\\b(?:function\\*?|class|interface|type|enum|record|namespace|object|typealias|def|fn|struct|trait|fun(?:\\s*<[^>]*>)?)\\s+(?:[\\w<>?, ]+\\.)?${escape(symbol)}(?![\\w$])`,
    ),
    // Only at the top level: a local variable is rarely worth a lookup.
    variable: new RegExp(`^(?:[a-z]+(?:\\([a-z]+\\))?\\s+)*(?:const|let|var|val|static)\\s+${escape(symbol)}(?![\\w$])`),
  }))
  const places: Place[] = []
  for (const row of output.split('\n')) {
    const [path, line, text] = row.split('\0')
    if (path === undefined || line === undefined || text === undefined) continue
    if (/^\s*(\/\/|\*|\/\*|#)/.test(text)) continue
    for (const { symbol, named, variable } of kinds) {
      const match = named.exec(text) ?? variable.exec(text)
      if (!match) continue
      const character = match.index + match[0].length - symbol.length + 1
      places.push({ symbol, path: `${folder}/${path}`, line: Number(line), character })
    }
  }
  return places
}
