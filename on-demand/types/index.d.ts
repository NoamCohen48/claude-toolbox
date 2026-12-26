/** Each moved entry's full instructions, by entry name. */
export type Moved = Record<string, string>

declare module 'claude-code' {
  interface PluginState {
    'on-demand': { moved: Shaped<Moved> }
  }
}
