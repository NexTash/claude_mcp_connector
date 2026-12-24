# NXT Connector

A small Frappe app that turns a Frappe 16 site into a Claude connector.

Frappe 16 already ships an MCP server at `/api/v2/mcp`, with OAuth sign-in
built in. This app adds the tools that server lacks (reports, search,
submit/cancel and approvals), plus written guides ("skills") that tell the
agent how to work on the site.

It adds no doctypes and needs no API key, external server or extra Python
package. Everything runs inside your site, and every call is checked against
the signed-in user's permissions.

## What the agent gets

**Built into Frappe**

- `list_documents`, `get_document`, `count_documents`
- `create_document`, `update_document`, `delete_document`
- `search_doctypes`, `get_doctype_schema`
- `search_methods`, `call_method`, `call_document_method`

**Added by this app.** These are called through `call_method`, with the path
`nxt_connector.api.<name>`.

| Method | What it does |
|---|---|
| `site_overview` | Roles, apps, today's date and the doctypes the user can open |
| `search` | Find records by name or text, across doctypes or in one |
| `list_reports` | Reports the user may run |
| `report_filters` | A report's filters: fieldnames, types, which are required, defaults |
| `run_report` | Run a report and get compact rows, summary cards and its message |
| `submit_document` / `cancel_document` | Submit a draft / cancel a submitted document |
| `workflow_actions` / `apply_workflow_action` | See and take workflow actions |
| `pending_approvals` | Open workflow actions and ToDos waiting on the user |

**Skills**, published as `skill://` resources:

- `frappe-site-assistant`, from this app: how to work safely in a Frappe site.
- Any other app can ship its own guide in `<app>/skills/<name>/SKILL.md`.
  NexTash Services ships `nextash-services`.

## Install

```bash
bench get-app nxt_connector <repo-url>
bench --site <site> install-app nxt_connector
```

Installing does three things:

- Turns on MCP and the OAuth settings Claude needs: server metadata and
  dynamic client registration.
- Sets the server name, if it is empty.
- Sets default agent instructions, if they are empty.

Migrate never overwrites values you change. The settings are under
System Settings → AI Agents and OAuth Settings.

## Connector page

The desk shows a **Connector** icon to the Administrator only. It opens
Connector Settings, which has:

- the connector URL and connection steps;
- the switches: on/off, server name, extra roles allowed to connect;
- the instructions sent to Claude;
- the apps that have connected, with a Disconnect button.

No other user sees the icon or can open the page, System Managers included.
The values are stored in System Settings, where Frappe's MCP server reads them.

## Connect

The person who connects needs a Desk user. Employee portal users cannot
connect unless their role is added under System Settings → Additional Allowed
MCP Roles. The agent's custom tools (`call_method`) need the System User role.

**claude.ai**

1. Go to Settings → Connectors → Add custom connector.
2. Enter `https://<your-site>/api/v2/mcp`.
3. Sign in to the site when asked, and allow access.

The site must be reachable over public HTTPS.

**Claude Code**

```bash
claude mcp add --transport http nextash http://<your-site>/api/v2/mcp
```

Then run `/mcp` in Claude Code to sign in. A local `http://site.localhost:port`
address works here.

## Tests

```bash
bench --site <site> run-tests --app nxt_connector
```

## License

MIT
