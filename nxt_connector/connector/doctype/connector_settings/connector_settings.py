# Copyright (c) 2026, NexTash and contributors
# See license.txt
"""One Administrator-only page for the Claude connector.

The values live in System Settings (where Frappe's MCP server reads them). This
page shows them on load and writes them back on save, so the two never drift.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import get_url

from nxt_connector.setup import MCP_ENDPOINT

SCALAR_FIELDS = ("enable_mcp", "server_name", "agent_instructions")


class ConnectorSettings(Document):
	def onload(self):
		system = frappe.get_single("System Settings")
		for field in SCALAR_FIELDS:
			self.set(field, system.get(field))
		roles = [row.role for row in system.additional_mcp_roles]
		if roles != [row.role for row in self.additional_mcp_roles]:
			self.set("additional_mcp_roles", [{"role": role} for role in roles])
		self.set_onload("endpoint", get_url(MCP_ENDPOINT))

	def on_update(self):
		system = frappe.get_single("System Settings")
		for field in SCALAR_FIELDS:
			system.set(field, self.get(field))
		system.set("additional_mcp_roles", [{"role": row.role} for row in self.additional_mcp_roles])
		system.flags.ignore_mandatory = True
		system.save(ignore_permissions=True)


def ensure_saved():
	"""Save the page once, so it never opens as "Not Saved"."""
	if not frappe.db.get_singles_dict("Connector Settings").get("modified"):
		doc = frappe.get_single("Connector Settings")
		doc.onload()
		doc.save(ignore_permissions=True)


@frappe.whitelist()
def get_connections() -> list[dict]:
	"""Apps that signed in to the connector, with who uses them and when they last did."""
	frappe.only_for("Administrator")
	clients = frappe.get_all(
		"OAuth Client",
		filters={"scopes": ("like", "%mcp%")},
		fields=["name", "app_name", "creation", "client_uri"],
		order_by="creation desc",
	)
	tokens = frappe.get_all(
		"OAuth Bearer Token",
		filters={"client": ("in", [c.name for c in clients] or [""]), "status": "Active"},
		fields=["client", "user", "modified"],
	)
	for client in clients:
		mine = [t for t in tokens if t.client == client.name]
		client.users = sorted({t.user for t in mine})
		client.last_used = max((t.modified for t in mine), default=None)
		client.connected = bool(mine)
	return clients


@frappe.whitelist(methods=["POST"])
def disconnect(client: str) -> None:
	"""Sign an app out for good: delete its tokens, codes and registration. It must connect again."""
	frappe.only_for("Administrator")
	if not frappe.db.exists("OAuth Client", client):
		return
	for doctype in ("OAuth Bearer Token", "OAuth Authorization Code"):
		frappe.db.delete(doctype, {"client": client})
	frappe.delete_doc("OAuth Client", client, ignore_permissions=True)
