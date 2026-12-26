# on-demand

A Claude Code mod that moves instructions you choose out of the context. A short
trigger stays behind, and Claude loads the full text when a request needs it.

## Choosing what to move

Run `/on-demand` to see what can be moved and roughly how big it is. Then list
your choices in `~/.claude/on-demand.json`:

```json
{
  "deploy": {
    "from": "claude-md:Deploying",
    "trigger": "How we deploy and roll back. Needed before any deploy work."
  },
  "browser": {
    "from": "mcp:playwright",
    "trigger": "Browser automation. Needed before opening or testing a page.",
    "deferTools": ["mcp__playwright__*"]
  },
  "artifacts": false
}
```

| Field | What it does |
| --- | --- |
| `from` | `mcp:<server>` for an MCP server's instructions, `claude-md:<heading>` for a `CLAUDE.md` section with its subsections, or `system:<section>` for a system prompt section |
| `trigger` | What stays in the context. Say when Claude needs the rest. |
| `skill` | Optional. An existing skill to load instead, when it already holds the instructions. |
| `note` | Optional. Text added to the instructions when they load. |
| `deferTools` | Optional. Tools to put behind ToolSearch: names, or prefixes ending in `*`. |

Changes apply to new sessions.

`artifacts` and `chrome` come ready made in [defaults.json](defaults.json). Set
one to `false` to leave it alone, or give it fields to change, such as your own
`trigger`.

## Good to know

- Only move what Claude can do without until it reads it. Leave safety rules and
  anything that applies to every request in the context.
- Small sections aren't worth moving: a trigger takes about 50 tokens.
- Subagents keep the full MCP and `CLAUDE.md` text.
- A config with a mistake is ignored, and `/on-demand` says what is wrong.
- Text an app adds to the system prompt itself can't be moved.
- Claude Code also puts Chrome guidance in its system prompt. To drop it, set
  `"env": { "CLAUDE_CODE_DISABLE_CFC_PROMPT": "1" }` in `~/.claude/settings.json`.

## Install

    claude plugin marketplace add NoamCohen48/claude-toolbox
    claude plugin install on-demand@claude-toolbox

## Test

    claude plugin validate .
    claude plugin test .
