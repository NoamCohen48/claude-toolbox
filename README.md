# claude-toolbox

One marketplace for my Claude Code plugins.

| Plugin | What it does | Code |
| --- | --- | --- |
| `on-demand` | Moves instructions you choose out of the context until Claude needs them | [on-demand](on-demand/) |
| `lsp-assist` | Gets Claude to use language servers, adds renaming and other refactorings, and installs the servers (needs Python) | [lsp-assist](lsp-assist/) |
| `skill-folders` | Groups skills into folders Claude opens on demand | [own repo](https://github.com/NoamCohen48/skill-folders) |
| `mcp-hub` | Starts MCP servers only when the model needs them (needs [Bun](https://bun.sh)) | [own repo](https://github.com/NoamCohen48/mcp-hub) |

## Install

    claude plugin marketplace add NoamCohen48/claude-toolbox
    claude plugin install <plugin>@claude-toolbox

`skill-folders` is meant to be edited, so clone its repo and install from there.

## Adding a plugin

Small mods live here in their own folder. Anything that is useful outside Claude
Code gets its own repo. Either way, add it to
[.claude-plugin/marketplace.json](.claude-plugin/marketplace.json).

## License

[MIT](LICENSE)
