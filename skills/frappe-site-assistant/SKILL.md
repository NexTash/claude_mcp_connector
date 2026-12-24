---
name: frappe-site-assistant
description: How to work safely and efficiently in a Frappe site over MCP. Covers finding records, reading reports, creating and editing documents, submitting, cancelling, amending and workflows. Use for any task on this site's data.
---

# Working in a Frappe site

You act as the signed-in user. Frappe checks every read and write against their
roles. If something is refused, say so and stop. Never look for a way around it.

## Orient first

1. Run `nxt_connector.api.site_overview` once per session. It tells you the
   user's roles, today's date and the doctypes they can open, grouped by module.
   Doctypes marked "(submittable)" follow the draft → submit → cancel cycle.
2. Call `get_doctype_schema` before reading a doctype you have not used. Field
   names are not the labels you see on screen.

## Finding things

- If you know the doctype, filter with `list_documents`. Example filters:
  `{"customer": "Palatia", "docstatus": 1}`.
- If you only have a name or a phrase, use `nxt_connector.api.search`
  with `text` (and optionally `doctype`).
- For "how many" questions, use `count_documents`. Do not list records and count
  them yourself.

## Numbers: use reports

Totals, balances, ageing, profit and loss: run the report the site already has.
The site's reports apply its own accounting rules: draft and cancelled
documents are left out, and openings and party accounts are handled. Adding up
records yourself gets these wrong.

1. `nxt_connector.api.list_reports` (use `search` to narrow the list).
2. `nxt_connector.api.report_filters` to see what the report needs.
3. `nxt_connector.api.run_report` with `filters` as `{fieldname: value}`.
   - Dates are `YYYY-MM-DD`.
   - Required dates that default to today or to the start or end of the month
     or year are filled in for you.
   - Check `truncated`: if it is true, narrow the filters rather than
     reporting partial totals.

## Changing data

- **Create:** `create_document` with only the fields you are sure of. Always
  set mandatory fields, and let defaults fill the rest. A submittable document
  is created as a draft (docstatus 0).
- **Edit:** `update_document` works on drafts. Submitted documents cannot be
  edited, apart from fields marked "allow on submit".
- **Submit:** `nxt_connector.api.submit_document` posts the document, for
  example to the ledger. Ask the user first.
- **Cancel:** `nxt_connector.api.cancel_document` reverses what the document
  posted. Ask the user first.
- **Correct a submitted document:** cancel it, then create a new document with
  `amended_from` set to the cancelled one's name.
- **Workflows:** `workflow_actions` shows the actions the user can take now.
  `apply_workflow_action` takes one of them. `pending_approvals` lists what is
  waiting on the user.

Before any submit, cancel, delete or workflow action, tell the user the doctype,
the name, and what will change, then wait for a yes.

## Reporting back

- Quote document names, so the user can open them at `/app/<doctype-slug>/<name>`.
- Show money with its currency. Never round away amounts in accounting answers.
- If a value is missing or a call failed, say so. Do not fill the gap with a guess.
