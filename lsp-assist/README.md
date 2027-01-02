# lsp-assist

A Claude Code plugin that gets Claude to use language servers instead of relying
on text search alone, adds renaming and other refactorings, and runs one server
per project for all your sessions.

| Problem | What it does |
| --- | --- |
| Claude greps and never calls the `LSP` tool | When a `grep` or `rg` looks for a symbol, looks up its usages and adds them to the result |
| `LSP` has to be loaded before it can be called | Keeps it loaded, and says when to use it |
| The first answers are wrong, as the project is still loading | Holds lookups until the server is ready |
| The `LSP` tool can only look | Adds tools that change code and check it |
| Every session starts its own server | Sessions in the same checkout share one |

## Tools

These are added to Claude Code's own `LSP` tool, which finds definitions,
references, implementations and callers.

| Tool | What it does |
| --- | --- |
| `refactor` `rename` | Renames a symbol and all its usages, and lists where the old name is left in docs and strings. Undone if it causes errors. |
| `refactor` `moveFile` | Moves a file and updates imports. TypeScript, JavaScript, Rust and Java. |
| `refactor` `listActions`, `applyAction` | What an editor offers at that place: add missing imports, organize imports, extract a function, quick fixes |
| `refactor` `delete` | Deletes a symbol with its comments if nothing uses it, and lists the uses otherwise |
| `read_symbol` | Shows the code of one symbol, found by name, or the outline of a file |
| `diagnostics` | Errors and warnings for the files you name, or for all that git reports as changed |

An edit is made in every file or in none, and never outside the project or in
files git ignores. Claude Code asks for permission as it does for other tools.

[How this compares](docs/comparison.md) with the built-in tool, Serena and Pi
Lens, and what was left out. [What is left to do](docs/follow-up.md).

## Install

    claude plugin marketplace add NoamCohen48/claude-toolbox
    claude plugin install lsp-assist@claude-toolbox

That's all: a server that isn't on your `PATH` is downloaded the first time a
project needs it. It needs Python 3.9 or later and git, on Linux or macOS.

| Language | Command looked for | Downloaded otherwise |
| --- | --- | --- |
| TypeScript, JavaScript | `typescript-language-server` | From npm, with Node.js if yours is missing or older than 23 |
| Python | `pyright-langserver` | The same |
| Rust | `rust-analyzer` | From its GitHub releases. You need the Rust toolchain yourself. |
| Java | `jdtls` | Eclipse JDT LS, from Eclipse. You need a JDK 21 or later yourself. |
| Kotlin | `intellij-server`, then `kotlin-lsp` | From JetBrains, 1.2 GB unpacked. Linux only: on macOS, install it yourself. |

To download them ahead of time, run `bin/lsp-install`, or `bin/lsp-install rust`
for one. Versions and checksums are pinned in
[downloads.json](server/downloads.json) and
[package-lock.json](server/node/package-lock.json). The files go to
`~/.local/share/lsp-assist`. After an update you can delete the older versions there.

Disable other plugins for the same languages, such as `typescript-lsp`. Claude
Code uses only one server per file type.

## Good to know

- Each symbol is looked up once per session. A search waits at most 1.5 seconds
  for it; a slower answer comes with a later command.
- A project that takes over 50 seconds to load answers "still loading", and
  Claude tries again.
- A shared server stops 15 minutes after its last session ends. Set
  `LSP_SHARED_IDLE` to another number of seconds, or `LSP_SHARED=0` to give each
  session its own server.
- The checks after a refactoring cover the files it changed. Rust's leave out what
  only `cargo check` finds.
- Untyped Python and JavaScript can use a symbol in ways no language server sees.
  `delete` lists where the name still appears, so look at that.
- Python uses the project's `.venv` or `venv` when there is one.
- The Java server doesn't see usages in Kotlin code, so `refactor` refuses to change
  a Java name that also appears in Kotlin files. Kotlin's server does see usages in
  Java code. It refuses to rename those.
- The Java server loads the project again on each start, as it can miss usages
  when it relies on what it saved before. It picks a JDK that fits your Gradle
  version from those installed. Set `JDTLS_JAVA_HOME` to choose the one it runs on.
- Java code that a build generates in a folder git ignores is only noticed when
  the server starts.
- Kotlin's and Java's servers only understand files in the source folders of a
  project they loaded. For others, such as `build.gradle.kts` and Java in Android
  projects, `LSP` lookups of usages and `refactor` are refused, as are definitions
  the server can't find. `diagnostics` lists the files as not checked. When code
  elsewhere is looked up or renamed, the files of this kind that mention its name
  are listed, and `delete` refuses.
- Each git worktree gets its own server, as its files differ.
- After an update, a server that is already running keeps the old code until it
  stops. To stop them all: `pkill -f lsp-assist/server/daemon.py`.
- A Kotlin index takes about 1 GB per checkout, in `~/.cache/JetBrains`. When a
  server starts, the indexes of checkouts that no longer exist are removed. That
  covers those `lsp-assist` has opened since 0.6.0.
- Logs are in `$XDG_RUNTIME_DIR/lsp-assist`, or `~/.cache/lsp-assist/run`.

## Kotlin Gradle model cache

Opt in from a trusted Gradle repository with
`git config --local lsp-assist.kotlin-model-cache true`. The setting applies to
its linked worktrees. On the first successful import the server exports its
project model. Later starts can reuse it when the build inputs and generated
source layout match. Missing Kotlin DSL accessors generated by Gradle can be
read from a private cache. Each worktree still has its own index. A Kotlin server
started before this setting was enabled needs to stop before it will use it.

When a lookup detects a build change while using a saved model, the server
returns to Gradle and holds project-wide requests until the import finishes.
The cache tracks build scripts, local and user Gradle settings, source layout,
and selected environment variables. Builds that derive their model from other
inputs, such as the current branch, dynamic dependency versions, or a script
outside the repository, should use normal Gradle imports. To disable the cache, set the same option to
`false` and restart the language server.

With the model cache enabled, `git config --local lsp-assist.kotlin-index-copy true`
also lets JetBrains seed a new worktree from a completed index for the same
model in another linked worktree. Open one checkout with this option first
to register its index. A source is eligible after its language server has
stopped and released the database. The new worktree still scans its files
and keeps its own database. If a copy fails during initialization, the
daemon retries with the saved Gradle model alone.

For Android projects, `git config --local lsp-assist.kotlin-android-sdk /path/to/sdk`
can select the SDK for the shared Kotlin server in every worktree.

## How it works

`bin/shared-lsp` joins the project's daemon over a Unix socket, or starts it.
The daemon (`server/`) is the language server's only client: it renumbers
requests, merges the files sessions have open, and passes on what changed on
disk before each lookup. `server/profiles.py` holds what differs per language.

The new tools run `bin/lsp-tool`, a short-lived client of the same daemon. It
reads JSON, so other agents can use it too:

    echo '{"operation": "rename", "file": "a.ts", "symbol": "f", "newName": "g"}' | bin/lsp-tool refactor
    echo '{"symbol": "Store.load"}' | bin/lsp-tool read_symbol

## Other editors and agents

`bin/shared-lsp kotlin` (or `typescript`, `python`, `rust`, `java`) is an ordinary
language server over stdio. Set it as the server command in another editor or
agent, and it shares the project's server with your Claude Code sessions.

## Test

    claude plugin validate .
    claude plugin test .
    python3 -m unittest discover tests
