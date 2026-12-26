import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { claudeMdParts, isDeferred, mcpParts, mergeEntries, moveOut, sizes, stub, TOOL } from './entries'
import type { Entry } from './entries'
import type { Moved } from '../types'

const moved = atom({ plugin: 'on-demand', key: 'moved' } as const, {} as Moved, { shape: 'moved-1' })

const configPath = async ($: EngineInterface) =>
  `${(await $.env.get('CLAUDE_CONFIG_DIR')) ?? `${await $.env.get('HOME')}/.claude`}/on-demand.json`

let loading: Promise<Entry[]> | undefined
let problem: string | undefined

// Read once: what a conversation was sent stays as it was sent.
const load = async ($: EngineInterface) => {
  const defaults: unknown = JSON.parse(await $.fs.read(`${$.plugin.root}/defaults.json`))
  const path = await configPath($)
  let text: string
  try {
    text = await $.fs.read(path)
  } catch {
    return mergeEntries(defaults, {})
  }
  try {
    return mergeEntries(defaults, JSON.parse(text))
  } catch (error) {
    problem = `${path} is ignored: ${error instanceof Error ? error.message : String(error)}`
    $.ui.toast(`on-demand: ${problem}`)
    return mergeEntries(defaults, {})
  }
}
const entries = ($: EngineInterface) => (loading ??= load($))

/** The entries whose instructions this loop can load back. */
const usable = (list: Entry[], tools: readonly string[]) =>
  list.filter(e => tools.includes(e.skill === undefined ? TOOL : 'Skill'))

// Kept with the conversation, as a resumed one is not sent them again.
const keep = async ($: EngineInterface, texts: Record<string, string>) => {
  const held = await read($, moved)
  if (Object.entries(texts).every(([name, text]) => held[name] === text)) return
  await update($, moved, now => ({ ...now, ...texts }), { lasts: 'transcript' })
}

// What /on-demand lists as movable.
const see = async ($: EngineInterface, kind: string, found: Record<string, number>) => {
  await $.store.set(`seen:${kind}`, found)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.tool.register({
      name: 'load_instructions',
      title: 'Load instructions',
      description:
        'Returns instructions that were moved out of the context to save room. Call it with the name the context gives, before doing the work they cover.',
      inputSchema: { type: 'object', properties: { name: { type: 'string' } }, required: ['name'] },
      isDeferred: false,
      isReadOnly: true,
      isConcurrencySafe: true,
    })
    await $.command.register({
      name: 'on-demand',
      description: 'Show which instructions can load on demand, and their size',
    })
    return next(e)
  })

  on('tool.describe', async ($, e, next) => {
    const described = await next(e)
    return isDeferred(await entries($), e.tool) ? { ...described, isDeferred: true } : described
  })

  on('prompt.compose', async ($, e, next) => {
    const { sections } = await next(e)
    await see($, 'system', Object.fromEntries(sections.map(s => [`system:${s.id}`, s.text.length])))
    const list = usable(await entries($), e.tools)
    const texts: Record<string, string> = {}
    const kept = sections.map(section => {
      const entry = list.find(one => one.from === `system:${section.id}`)
      if (!entry) return section
      texts[entry.name] = section.text
      return { ...section, text: stub(entry) }
    })
    await keep($, texts)
    return { sections: kept }
  })

  on('prompt.attachment', { type: ['mcp_instructions_delta', 'instructions'] }, async ($, e, next) => {
    // A subagent may lack the tool, and keeps the whole text.
    if (e.agentId !== undefined) return next(e)
    const tools = (await $.tool.list()).map(t => t.name)
    const isMcp = e.type === 'mcp_instructions_delta'
    const isServer = (name: string) => tools.some(t => t.startsWith(`mcp__${name.replace(/[^\w-]/g, '_')}__`))
    const lines = isMcp
      ? mcpParts(e.text, [...e.text.matchAll(/^## (.+)$/gm)].map(m => m[1] ?? '').filter(isServer))
      : claudeMdParts(e.text)
    await see($, isMcp ? 'mcp' : 'claude-md', sizes(lines))
    const { text, moved: texts } = moveOut(lines, usable(await entries($), tools))
    await keep($, texts)
    return next({ ...e, text })
  })

  // Answered here, ahead of the permission check: it only returns what Claude would have been shown.
  on('tool.call', { tool: TOOL }, async ($, e) => {
    const name = String((e as { name?: unknown }).name ?? '')
    const held = await read($, moved)
    const text = held[name]
    if (text === undefined) {
      return { deny: `No instructions named "${name}" in this conversation. Names: ${Object.keys(held).join(', ') || 'none'}` }
    }
    const note = (await entries($)).find(one => one.name === name)?.note
    const whole = note === undefined ? text : `${text}\n\n${note}`
    return { result: whole, content: [{ type: 'text', text: whole }] }
  })

  on('command.run', { command: 'on-demand' }, async $ => {
    const list = await entries($)
    const seen: Record<string, number> = {}
    for (const kind of ['mcp', 'system', 'claude-md']) {
      Object.assign(seen, (await $.store.get(`seen:${kind}`)) as Record<string, number> | undefined)
    }
    const rows = Object.entries(seen)
      .sort((a, b) => b[1] - a[1])
      .map(([source, size]) => {
        const entry = list.find(one => one.from === source)
        return `${entry ? 'on demand' : 'always   '}  ~${String(Math.round(size / 4)).padStart(5)} tokens  ${source}${entry ? `  (${entry.name})` : ''}`
      })
    return {
      text: [
        ...(problem === undefined ? [] : [problem, '']),
        ...(rows.length > 0 ? rows : ['Nothing seen yet: send a message first.']),
        '',
        `Config: ${await configPath($)}. Changes apply to new sessions.`,
      ].join('\n'),
      isTextDisplayOnly: true,
    }
  })
}
