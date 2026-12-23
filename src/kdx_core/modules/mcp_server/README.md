# mcp

Serves the project to AI agents over the [Model Context Protocol](https://modelcontextprotocol.io).
Every module command becomes a tool: its name, help, arguments, choices and required role
come from the declarative CLI contract, so a new module command is a new tool with no
extra code. Tools run through the same delegation path as `kdx rpc`, so they are parsed,
refused and audited exactly like a terminal call.

## Transports

| Transport | How | For |
| --- | --- | --- |
| stdio | `kdx mcp serve` | Claude Code, Cursor, VS Code, Windsurf, any desktop agent |
| Streamable HTTP | `POST /api/v1/mcp` on the control plane | n8n "MCP Client Tool", remote agents |

`kdx mcp serve` delegates every call to a running daemon (`kdx run`) when one answers, so
one process owns the work; with no daemon (or `--in-process`) it runs the call in its own
chassis. The HTTP endpoint needs a token (`X-Kdx-Token` or `Authorization: Bearer`).

## Tools and resources

- `kdx_health`, `kdx_logs`, `kdx_config`, `kdx_metrics` - read-only, for the viewer role.
- `kdx_proposal_draft` - writes a core-proposal note in this machine's proposal folder, outside the project (contributor role; never sends anything).
- One tool per runnable module command (`heartbeat status` -> `heartbeat_status`).
  `remote=False` commands are never tools; `danger` commands need the admin role.
  A tool needs the same role as the command on `POST /api/v1/rpc`: the command's own
  `role` (else `admin` for `danger`, else `operator`), raised by every group above it.
  A group only sets a floor: an unmarked command stays `operator` under a `viewer` group,
  and a `viewer` command under an unmarked group is `operator` too, so mark both.
- Resources: `kdx://playbook`, `kdx://conventions`, `kdx://core/guide` and `kdx://core/cli`
  (what `kdx guide` prints), and, when the files exist,
  `kdx://project/agents` (AGENTS.md) and `kdx://project/brief` (docs/BRIEF.md), plus what
  modules offer through an optional `mcp_resources()` hook (the wiki's `kdx://wiki/public`). A resource
  may name a role (`McpResource(role="operator")`, default `viewer`); below it the document is
  neither listed nor read. `kdx://wiki/internal` asks for operator.

The agent acts with `--role` (default `modules.mcp.role`, `operator`). Over HTTP the role is
the token's: a viewer token sees read-only tools only.

## CLI

```bash
kdx mcp serve [--role ROLE] [--in-process]   # what the agent launches
kdx mcp tools [--role ROLE] [--json]    # what the agent would see
kdx mcp config [--client NAME] [--write]  # client configuration (.mcp.json, ...)
```

## Configuration keys (`modules.mcp.*`)

| Key | Default | Meaning |
| --- | --- | --- |
| `enabled` | `true` | gate registration at discovery |
| `http` | `true` | serve `/api/v1/mcp` |
| `role` | `operator` | highest role `kdx mcp serve` acts with |
| `timeout` | `120` | seconds a delegated tool call may take |
