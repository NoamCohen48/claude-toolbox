# How lsp-assist compares

What Claude Code's built-in `LSP` tool, [Serena](https://github.com/oraios/serena)
and [Pi Lens](https://github.com/apmantza/pi-lens) offer, what `lsp-assist` took
from them, and what it leaves out and why.

Written on 2026-12-26, for `lsp-assist` 0.3.0. Java was added in 0.5.0.

| Compared | Version | How |
| --- | --- | --- |
| Built-in `LSP` tool | Claude Code 2.1.358 | Used and measured |
| Serena | Commit `4ae5e87` | Its README and tool source, not run |
| Pi Lens | 4.4.10 | Its docs. Only its reference lookup was run. |

"Not found" means that these sources don't mention it, not that it can't be done.

## Summary

All four use the same kind of language servers, so none understands code better
than the others. They differ in four ways:

1. **Who starts a lookup.** With the built-in tool and Serena, the model has to
   choose the tool. Pi Lens and `lsp-assist` also act by themselves.
2. **Whether they change code.** The built-in tool only looks.
3. **How much else they bring.** Pi Lens adds linters, formatters and scanners.
   Serena adds memory and project management.
4. **Who shares a server.** `lsp-assist` runs one per project for all sessions.

`lsp-assist` stays with what a language server is good at. Checks that depend on
the project, such as `mypy`, `bun test` or a linter, stay with the project.

## Feature by feature

Serena has two versions of its tools: one with language servers, which is free,
and one that needs a paid JetBrains IDE plugin.

### Finding and reading

| Feature | Built-in | Serena | Serena + JetBrains | Pi Lens | lsp-assist |
| --- | --- | --- | --- | --- | --- |
| Definition, references | Yes | Yes | Yes | Yes | Built-in tool |
| Implementations | Yes | Some languages | Yes | Yes | Built-in tool |
| Callers and callees | Yes | Not found | Not found | Yes | Built-in tool |
| Type hierarchy | No | Optional tool, some languages | Yes | Not found | No |
| Outline of a file | Yes, names only | Yes | Yes | Yes, with usage and risk notes | **Yes** |
| Code of one symbol, by name | No | Yes | Yes | Yes | **Yes** |
| Usages added to a text search | No | No | No | Not found | **Yes** |
| Ranked search for identifiers | No | No | No | Yes | No |
| Search in dependencies | No | No | Yes | Not found | No |

### Changing code

| Feature | Built-in | Serena | Serena + JetBrains | Pi Lens | lsp-assist |
| --- | --- | --- | --- | --- | --- |
| Rename a symbol | No | Yes | Yes | Yes | **Yes**, undone if it causes errors |
| Move a file, updating imports | No | No | Yes | Yes | **Yes**, except Python and Kotlin |
| Move a folder | No | No | Yes | Not found | No |
| Move a symbol to another file | No | No | Yes | Through code actions | Through code actions |
| Delete a symbol if nothing uses it | No | Yes | Yes | Not found | **Yes** |
| Delete what becomes unused too | No | No | Yes | Not found | No |
| Quick fixes, imports, extract function | No | Not found | Inline only | Yes | **Yes** |
| Replace a whole symbol, insert next to it | No | Yes | Yes | Not found | No |
| Structural search and replace | No | No | No | Yes, with `ast-grep` | No |

### Checking

| Feature | Built-in | Serena | Pi Lens | lsp-assist |
| --- | --- | --- | --- | --- |
| Errors after an edit | Yes, for files its server has open | Built, but off by default | Yes | Built-in tool |
| Errors when asked | No | Yes | Yes | **Yes** |
| Errors a refactoring would cause | No | No | Not found | **Yes** |
| Errors in files that use what changed | No | On request, for one symbol | Yes, at the end of a turn | No |
| Linters, formatters, automatic fixes | No | No | Yes, 35 formatters | No |
| Security, secret and unused-code scans | No | No | Yes | No |

### Running it

| Feature | Built-in | Serena | Pi Lens | lsp-assist |
| --- | --- | --- | --- | --- |
| Languages | Any, through plugins | Over 40 | 51 server definitions | 4 |
| Installs language servers | No | Not checked | Some, and it asks | Yes, pinned with checksums |
| Waits until the project is loaded | No | Not checked | Lookup was right the first time | Yes |
| One server for all sessions | No | Not checked | Not found | Yes, per checkout |
| Works in Claude Code | Yes | Yes, over MCP | Experimental MCP server | Yes |
| Project memory, onboarding | Separate feature | Yes | No | No |
| Debugger | No | With JetBrains | No | No |

## What was measured

### The first answer of a language server

Three of the four servers answer before they have loaded the project, with part
of the result and no warning. These are references to one symbol, asked for
right after the start:

| Server | First answer | Right answer | After |
| --- | --- | --- | --- |
| `typescript-language-server` | 1 | 6 | About 2 s |
| `pyright` | 1 | 16 | About 5 s |
| `rust-analyzer` | 0 | 5 | About 28 s |

The built-in tool passes on the first answer. That is dangerous before deleting
something. `lsp-assist` holds lookups until the server says it is ready.

### Whether Claude uses language servers

Five questions, such as "which code uses this class?", asked three times each:

| | Built-in | lsp-assist 0.1.0 |
| --- | --- | --- |
| Sessions that got a language server's result | 3 of 15 | 14 of 15 |
| Of those, complete results | 0 of 3 | 14 of 14 |

The final answers were as good without it. The names were easy to search for as
text, so this shows that the results arrive, not that the answers improve.

### The newer tools

One run each, so these are examples and not statistics:

- Claude chose `refactor` in all four requests to rename or move something.
- Renaming a Rust function changed its 5 uses and left 20 variables, fields and
  parameters of the same name alone.
- A question about one method: 8,663 characters read with `read_symbol`, 19,358
  without. It took 16 seconds instead of 8.
- An overview of a whole class: 21,047 characters with it, 17,947 without, as
  Claude read the outline and then the file anyway.

So `read_symbol` saves context for narrow questions, not for broad ones, and it
adds a step.

## What was taken from where

| In lsp-assist | From |
| --- | --- |
| Acting without being asked: usages added to searches | Pi Lens, which reacts to edits the same way |
| `rename`, `delete`, `read_symbol`, naming symbols as `Outer.name` | Serena |
| `moveFile`, code actions, `diagnostics` on request | Pi Lens |
| Using the project's own Python environment | Pi Lens |
| One daemon for many clients | [lspmux](https://codeberg.org/p2502/lspmux) (formerly ra-multiplex) |

## What was left out

| Feature | Why |
| --- | --- |
| A check when Claude finishes its turn | Each project has its own: `mypy`, `bun test`, a type check in CI. A second opinion could disagree with it. |
| Errors after every edit | Serena keeps this off, as half-finished work often has errors that the next edit fixes. |
| Formatting and automatic fixes | They change files Claude has just read. Better set up per project. |
| Security, secret and unused-code scans | Slow, and at home in CI. |
| Structural search and replace | [ast-grep](https://ast-grep.github.io) does this well by itself. |
| Replacing or inserting whole symbols | Claude's own edit tool does this. |
| Refusing edits to code that wasn't read | Pi Lens blocks these. Claude Code allowed one in a test, and warned about it. |
| Memory and onboarding | Claude Code has its own memory. |
| Debugger, IDE inspections, search in dependencies | Need a JetBrains IDE. |

## Could be added

| Feature | Work | Worth it when |
| --- | --- | --- |
| More languages | Small for each: a profile, file extensions and a pinned download. Finding how each server says it is ready takes longest. | You use one |
| Moving a folder | Small for TypeScript and Rust, as their servers support it | Folders move often |
| Type hierarchy | Small, but only the Kotlin and Java servers have it | Large Kotlin class trees |
| TypeScript 7's own server | Medium. Pi Lens uses it for projects on TypeScript 7; `lsp-assist` uses TypeScript 6 for them, so errors can differ. | The two disagree in practice |

## Known limits

- **Untyped code.** In Python and JavaScript, a use on a value without a known
  type is invisible to the server. `delete` says so, and lists where the name
  still appears as text.
- **Python and Kotlin files** can't be moved with their imports, as their servers
  don't offer it.
- **Rust** errors are those of `rust-analyzer`. `cargo check` finds more.
- **A Rust type with its own `impl` block** counts as used, so `delete` refuses it.
- **Mixed Java and Kotlin** projects have two servers. Java's doesn't see usages in
  Kotlin, so changes to a Java name that Kotlin mentions are refused. Kotlin's does
  see usages in Java, but can't rename them.
- **Kotlin** takes a minute or more each time its server starts, as Gradle sets up
  the project again. Outlines work before that.
- **macOS** is untested, and Kotlin's server isn't installed there.

## Sources

- Serena: [README](https://github.com/oraios/serena),
  [symbol tools](https://github.com/oraios/serena/blob/main/src/serena/tools/symbol_tools.py),
  [JetBrains tools](https://github.com/oraios/serena/blob/main/src/serena/tools/jetbrains_tools.py),
  [why checks after edits are off](https://github.com/oraios/serena/blob/main/src/serena/tools/tools_base.py)
- Pi Lens: [features](https://github.com/apmantza/pi-lens/blob/HEAD/docs/features.md),
  [agent tools](https://github.com/apmantza/pi-lens/blob/HEAD/docs/agent-tools.md)
- [lspmux](https://codeberg.org/p2502/lspmux)
