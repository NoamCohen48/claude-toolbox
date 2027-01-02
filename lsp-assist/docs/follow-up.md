# Follow-up

What is left to do on `lsp-assist`, written on 2026-12-27 for 0.6.5. How it
compares with other tools, and what was left out on purpose, is in
[comparison.md](comparison.md).

## Where it stands

| Language | Lookups | Rename, delete | Move a file | Errors |
| --- | --- | --- | --- | --- |
| TypeScript, JavaScript | Yes | Yes | Yes | Yes |
| Python | Yes | Yes | No | Yes |
| Rust | Yes | Yes | Yes | Those of `rust-analyzer` |
| Kotlin, also for Android | Yes | Yes | No | Yes |
| Java | Yes | Yes | Yes | Yes |
| Java in Android projects | Refused | Refused | Refused | Not checked |

Files that Kotlin's or Java's server doesn't know are refused or reported, so an
incomplete answer no longer looks complete.

## First real use

Two long sessions in a large Kotlin and Python project, on 2026-12-26 and 27:

- **The notes arrive and are small.** 140 notes on searches, about 120 tokens each
  (median).
- **A third of them had no usages yet**, only that the project was still loading
  (48 of 140). The usages came with a later command.
- **Some are about common words**, such as `file`, `Flow` and `Install`.
- **Claude called none of the tools itself:** not `LSP`, `refactor`, `read_symbol`
  or `diagnostics`. In tests, which asked for a rename or a move, it did.

So the automatic part works, and the tools are unproven outside of tests.

## Next, in this order

1. **Find out whether the tools get used.** After a week of normal work, count the
   calls to each tool, and the renames and deletions done by hand instead. Remove
   what nobody uses: every tool takes up context in every session.
2. **Fewer empty notes.** Start the server when a session opens in a project, not at
   the first search. Measure the memory first: Kotlin's server takes 3-4 GB.
3. **Skip common words.** Leave out short, lowercase names that match in many files.
   Measure on saved sessions how many useful notes that would lose.
4. **Say which mentions matter.** Usages in files the server doesn't know are found as
   text, so `id` or `name` lists unrelated lines. Leaving out comments and strings
   would remove most of them.
5. **Faster checks for unknown files.** They take 1.4 s for a name in 14 folders and
   3.3 s for one in 31, as each folder is asked about separately. The daemon already
   remembers known folders, but `lsp-tool` asks again on each call.

## Only if needed

| What | Why not now |
| --- | --- |
| Java in Android projects | Its server finds no source folders with Android's Gradle plugin 9, even with its Android setting on. Older versions of the plugin weren't tried. |
| Maven for Kotlin | A test project was refused, on a computer without `mvn`. Not tried with it. |
| macOS | Never run there. Kotlin's server has to be installed by hand. |
| Renaming Kotlin that Java uses | Kotlin's server refuses it. Nothing is changed. |
| Moving Python and Kotlin files | Their servers don't offer it. |

## Not checked

- Python and Rust weren't run against real servers after the 0.6 changes, only in
  unit tests. TypeScript, Kotlin and Java were.
- The cleanup of old indexes hasn't yet met a worktree removed in normal work.
