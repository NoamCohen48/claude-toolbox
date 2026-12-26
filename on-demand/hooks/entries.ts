/** One set of instructions to move out of the context. */
export type Entry = {
  name: string
  /** `mcp:<server>`, `system:<section id>` or `claude-md:<heading>`. */
  from: string
  /** What stays in the context: when Claude needs the rest. */
  trigger: string
  /** An existing skill that already holds the instructions. */
  skill?: string
  /** Added to the instructions when they load. */
  note?: string
  /** Tools to put behind ToolSearch: names, or prefixes ending in `*`. */
  deferTools?: string[]
}

export const TOOL = 'mcp__on-demand__load_instructions'

const FROM = /^(mcp|system|claude-md):.+/

/** The shipped entries with the user's on top: `false` drops one, fields replace fields. */
export function mergeEntries(defaults: unknown, own: unknown): Entry[] {
  if (typeof own !== 'object' || own === null || Array.isArray(own)) throw new Error('the config must be an object')
  const base = defaults as Record<string, object>
  const merged: Record<string, unknown> = { ...base }
  for (const [name, value] of Object.entries(own)) {
    merged[name] = value === false ? false : { ...base[name], ...(value as object) }
  }
  return Object.entries(merged).flatMap(([name, value]) => {
    if (value === false) return []
    const e = { ...(value as Entry), name }
    if (typeof e.from !== 'string' || !FROM.test(e.from)) {
      throw new Error(`"${name}": "from" must be mcp:<server>, system:<section> or claude-md:<heading>`)
    }
    if (typeof e.trigger !== 'string' || e.trigger.trim() === '') throw new Error(`"${name}" needs a "trigger"`)
    if (e.skill !== undefined && typeof e.skill !== 'string') throw new Error(`"${name}": "skill" must be a name`)
    if (e.note !== undefined && typeof e.note !== 'string') throw new Error(`"${name}": "note" must be text`)
    if (e.deferTools !== undefined && !(Array.isArray(e.deferTools) && e.deferTools.every(t => typeof t === 'string'))) {
      throw new Error(`"${name}": "deferTools" must be a list of tool names`)
    }
    return [e]
  })
}

export const isDeferred = (entries: Entry[], tool: string) =>
  entries.some(e => e.deferTools?.some(p => (p.endsWith('*') ? tool.startsWith(p.slice(0, -1)) : p === tool)))

/** What stands in the context in place of the instructions. */
export const stub = (e: Entry) =>
  `${e.trigger.trim()} ${
    e.skill === undefined
      ? `The full instructions are not shown here: call ${TOOL} with {"name": "${e.name}"} FIRST to read them.`
      : `The full instructions are not shown here: load the ${e.skill} skill FIRST to read them.`
  }`


/** Splits the MCP attachment at `## <server>`; `servers` tells those from a heading in someone's text. */
export function mcpParts(text: string, servers: readonly string[]) {
  return split(text, line => {
    const name = /^## (.+)$/.exec(line)?.[1]
    return name !== undefined && servers.includes(name) ? { source: `mcp:${name}`, level: 1 } : undefined
  })
}

/** Splits CLAUDE.md files at every heading; a section runs to the next one as high. */
export function claudeMdParts(text: string) {
  let isCode = false
  return split(text, line => {
    if (/^\s*(```|~~~)/.test(line)) isCode = !isCode
    if (isCode) return undefined
    if (/^Contents of .+:$/.test(line)) return { source: '', level: 0 }
    const m = /^(#{1,6}) (.+?)\s*#*$/.exec(line)
    return m ? { source: `claude-md:${m[2]}`, level: (m[1] ?? '').length } : undefined
  })
}

type Mark = { source: string; level: number }
type Line = { line: string; mark: Mark | undefined }

const split = (text: string, mark: (line: string) => Mark | undefined): Line[] =>
  text.split('\n').map(line => ({ line, mark: mark(line) }))

/** Each source in the text with the size of its section. */
export function sizes(lines: Line[]): Record<string, number> {
  const out: Record<string, number> = {}
  lines.forEach(({ mark }, i) => {
    if (mark?.source) out[mark.source] = (out[mark.source] ?? 0) + sectionAt(lines, i, mark).length
  })
  return out
}

const sectionEnd = (lines: Line[], start: number, mark: Mark) => {
  const end = lines.findIndex((l, i) => i > start && l.mark !== undefined && l.mark.level <= mark.level)
  return end < 0 ? lines.length : end
}

const sectionAt = (lines: Line[], start: number, mark: Mark) =>
  lines.slice(start + 1, sectionEnd(lines, start, mark)).map(l => l.line).join('\n').trim()

/** Swaps each entry's section for its stub, and hands back what it took out. */
export function moveOut(lines: Line[], entries: Entry[]) {
  const moved: Record<string, string> = {}
  const out: string[] = []
  for (let i = 0; i < lines.length; i++) {
    const { line, mark } = lines[i]!
    out.push(line)
    const entry = mark?.source ? entries.find(e => e.from === mark.source) : undefined
    const body = entry && mark ? sectionAt(lines, i, mark) : ''
    if (!entry || !mark || body === '') continue
    moved[entry.name] = moved[entry.name] === undefined ? body : `${moved[entry.name]}\n\n${body}`
    const end = sectionEnd(lines, i, mark)
    out.push(stub(entry), ...(end < lines.length ? [''] : []))
    i = end - 1
  }
  return { text: out.join('\n'), moved }
}
