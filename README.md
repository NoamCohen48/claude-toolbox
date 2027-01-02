# claude-toolbox

One marketplace for my Claude Code plugins.

| Plugin | What it does | Code |
| --- | --- | --- |
| `on-demand` | Moves instructions you choose out of the context until Claude needs them | [on-demand](on-demand/) |
| `lspool` | Shares one pool of language servers between sessions, gets Claude to use them, and adds renaming and other refactorings (needs Python) | [own repo](https://github.com/NoamCohen48/lspool) |
| `repository-navigator` | Code navigation over MCP, from text search to CodeQL (needs [its command](https://github.com/NoamCohen48/repository-navigator#install)) | [own repo](https://github.com/NoamCohen48/repository-navigator) |
| `skill-folders` | Groups skills into folders Claude opens on demand | [own repo](https://github.com/NoamCohen48/skill-folders) |
| `mcp-hub` | Starts MCP servers only when the model needs them (needs [Bun](https://bun.sh)) | [own repo](https://github.com/NoamCohen48/mcp-hub) |

## Install

    claude plugin marketplace add NoamCohen48/claude-toolbox
    claude plugin install <plugin>@claude-toolbox

`lsp-assist` is now `lspool`. [How to move](https://github.com/NoamCohen48/lspool#moving-from-lsp-assist)

`skill-folders` is meant to be edited, so clone its repo and install from there.

## Adding a plugin

Small mods live here in their own folder. Anything that is useful outside Claude
Code gets its own repo. Either way, add it to
[.claude-plugin/marketplace.json](.claude-plugin/marketplace.json).

## License

[MIT](LICENSE)
