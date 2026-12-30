# protheus-gridbuilder-mcp

Lets AI agents build reports in a **TOTVS Protheus Grid Builder** (report grids made of `SELECT`s, filters and links). You ask in your
language; the agent writes the SQL, tests it, saves the grid, sets permissions and exports the JSON.

It is an [MCP](https://modelcontextprotocol.io) server plus a `gridbuilder` terminal command. It works with **Claude Code**,
**Antigravity CLI (`agy`, Gemini)**, Gemini CLI and any other agent that supports MCP over stdio. Python only, no dependencies.

> Status: `gridbuilder install` registers the server in `agy`, but a full session with Gemini has not been tested yet.

```text
agent <--MCP--> gridbuilder <--HTTPS--> Protheus REST (zApiGridBuilder.tlpp) <--> grid table
```

## Install

### Let your agent do it

Paste this into Claude Code, `agy` or another agent:

```text
Install https://github.com/robertocjunior/protheus-gridbuilder-mcp for me. Follow the section "Steps for agents" of its README. Talk to me in my language.
```

### By hand

Requires [uv](https://docs.astral.sh/uv/) (or `pipx install git+https://...`).

```bash
uv tool install --managed-python git+https://github.com/robertocjunior/protheus-gridbuilder-mcp
gridbuilder config    # address, hml or prd, user, password
gridbuilder install   # registers in every agent found: claude, agy, gemini
```

Then open a new agent session. For other agents, `gridbuilder install print` shows the JSON to paste in their MCP settings.

### Steps for agents

1. Check `uv --version`. If it is missing, ask the user before installing it.
2. Run `uv tool install --managed-python git+https://github.com/robertocjunior/protheus-gridbuilder-mcp`. If `gridbuilder` is not found afterwards, run `uv tool update-shell`.
3. **Do not run `gridbuilder config` yourself and never ask for the password.** Ask the user to run it in their own terminal and tell you when it is done.
4. Run `gridbuilder status`. Explain any error using "Troubleshooting" below.
5. Run `gridbuilder install`, then tell the user to open a new session and ask, for example, "list the grids".

## Commands

| Command | What it does |
|---|---|
| `gridbuilder config` | Sets language, environment type (`hml` staging / `prd` production), REST address, user and password, and tests the connection. Run it once per environment. |
| `gridbuilder use hml\|prd` | Chooses the default environment |
| `gridbuilder status` | Tests the connection |
| `gridbuilder logout hml\|prd` | Removes the stored login |
| `gridbuilder install [claude\|agy\|gemini\|print]` | Registers the MCP server |
| `gridbuilder validate file.json` | Validates a grid file, offline |

## What you can ask

- "Create a report of invoices by period, with a link to the items"
- "Add the city column to SAL001"
- "Give group 000012 access to SAL001"
- "Export SAL001 with its linked grids to my Downloads folder"

## Safety

- **Deleting** a grid the agent did not create in the current session opens a window asking you. So does **every change in production**.
  If the window cannot open, nothing is done.
- Before replacing or deleting a grid or changing its permissions, a JSON copy is kept in `~/.local/share/gridbuilder/backup`
  (`%LOCALAPPDATA%\gridbuilder\backup` on Windows).
- If someone changed the grid after the agent read it, the change is refused.
- Queries are tested before saving. Only `SELECT` is accepted.
- The agent must ask you the code, the title and who gets access of every new grid. It may suggest, but the server refuses the grid until
  the agent states that you confirmed.
- The password never goes through the agent. On Windows and WSL you type it only in the Windows sign-in dialog, and it is encrypted with
  DPAPI for your Windows user. The dialog opens again if Protheus rejects the login. On other systems `gridbuilder config` asks for it in
  the terminal and stores it in a file only your user can read, **not encrypted**.
- Query results and report definitions are sent to the AI model you use. Consider this before testing queries with real data.

## Protheus side

You need a Grid Builder already running in Protheus. This repository does **not** include it: it is a custom module, not a standard TOTVS
product. The API relies on its user functions `U_ZGRALIAS`, `U_ZGRTABS`, `U_ZGRLINK`, `U_ZGRDEC`, `U_ZGRSQL`, `U_ZGRPARAM`, `U_ZGRQRY` and
`U_ZGRMEMO`, and on the table named in parameter `MV_ZGRIDTB`.

1. Compile [`protheus/zApiGridBuilder.tlpp`](protheus/zApiGridBuilder.tlpp) in the RPO used by the REST service, together with the source
   that has the functions above.
2. Create the parameter `MV_ZGRAPIB` (type C) with the name of the allowed database, or several separated by `;`. Without it the API
   answers 403. It prevents the API from working by accident in another environment.
3. Enable authentication in REST (`SECURITY=1`) and do **not** list these routes in `Public=`.
4. Restart the REST service: routes are only loaded at startup.
5. The user you configure must belong to the administrators group (`000000`).

## Troubleshooting

| Message | Cause |
|---|---|
| Route not found | Source not compiled in the REST RPO, REST not restarted, or wrong address |
| `SEM_MOTOR` | The Grid Builder engine is not in the REST RPO |
| `AMBIENTE_BLOQUEADO` | Database missing in `MV_ZGRAPIB` |
| `SEM_ACESSO` | User is not an administrator |
| HTTP 428 on every route | Broken file in the `http-root` folder of `protheus_data`: stop REST, empty the folder, start it |
| Could not open the authorization window | On Linux, install `python3-tk` (also gives nicer fonts). It needs a graphical session; WSLg works |

## Development

```bash
python3 -m unittest discover tests
```

The knowledge given to the agent (JSON format, SQL rules, parameters, links) is in [`src/gridbuilder/format.md`](src/gridbuilder/format.md).
Everything read by agents is in English to save tokens. Windows and terminal messages exist in English, Portuguese and Spanish, and reports
are written in the language of the user.

## License

MIT
