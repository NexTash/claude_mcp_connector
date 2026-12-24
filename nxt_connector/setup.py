"""Point Frappe's built-in MCP server and OAuth at this connector.

Only empty settings are filled, so values an admin types in System Settings
or OAuth Settings are never overwritten by a migrate.
"""

import frappe

MCP_ENDPOINT = "/api/v2/mcp"

AGENT_INSTRUCTIONS = """\
You are connected to this site's ERP through MCP. You act as the signed-in user
and see only what their roles allow.

Start with nxt_connector.api.site_overview to learn the user's roles and the
modules and doctypes they can use. Then:

- Records: use list_documents / get_document / count_documents. Call
  get_doctype_schema before creating or updating, so field names and required
  fields are right.
- Finding things by name or text: nxt_connector.api.search.
- Reports: nxt_connector.api.list_reports, then report_filters to see what a
  report needs, then run_report. Prefer reports over adding up records
  yourself; reports apply the site's own accounting rules.
- Submitting or cancelling a submittable document: nxt_connector.api.
  submit_document / cancel_document. Workflows: workflow_actions and
  apply_workflow_action. Work waiting on the user: pending_approvals.

Ask before you submit, cancel, delete or apply a workflow action, and tell the
user exactly which document you will change. Money and dates must come from
the site, never from guesses. Read the skills this server publishes when a task
touches an area they cover.
"""

FRAPPE_RESOURCE_NAME = "Frappe Framework Application"  # Frappe's own default

OAUTH_FLAGS = (
	"show_auth_server_metadata",
	"show_protected_resource_metadata",
	"enable_dynamic_client_registration",
)


def configure():
	"""after_install / after_migrate: fill in MCP and OAuth settings that are still empty."""
	settings = frappe.get_single("System Settings")
	changed = False
	if not settings.server_name:
		settings.server_name = default_server_name()
		changed = True
	if not (settings.agent_instructions or "").strip():
		settings.agent_instructions = AGENT_INSTRUCTIONS
		changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)

	if frappe.db.get_single_value("OAuth Settings", "resource_name") in (None, "", FRAPPE_RESOURCE_NAME):
		frappe.db.set_single_value("OAuth Settings", "resource_name", settings.server_name)

	if frappe.flags.in_install == "nxt_connector":
		enable_on_install()

	from nxt_connector.connector.doctype.connector_settings.connector_settings import ensure_saved

	ensure_saved()


def enable_on_install():
	"""On first install only: switch MCP and the OAuth pieces Claude's connector flow needs on."""
	frappe.db.set_single_value("System Settings", "enable_mcp", 1)
	oauth = frappe.get_single("OAuth Settings")
	if any(not oauth.get(flag) for flag in OAUTH_FLAGS):
		for flag in OAUTH_FLAGS:
			oauth.set(flag, 1)
		oauth.save(ignore_permissions=True)


def default_server_name() -> str:
	company = frappe.db.get_single_value("Company Settings", "company_name") if frappe.db.exists(
		"DocType", "Company Settings"
	) else None
	return company or frappe.local.site
