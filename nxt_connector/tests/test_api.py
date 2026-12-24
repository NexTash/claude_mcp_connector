# Copyright (c) 2026, NexTash and contributors
# See license.txt
"""The connector's tools return compact, permission-checked answers."""

import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import random_string, today

from nxt_connector import api
from nxt_connector.setup import AGENT_INSTRUCTIONS, configure

HAS_NEXTASH = "nextash_services" in frappe.get_installed_apps()


class TestSetup(IntegrationTestCase):
	def test_configure_fills_blanks_only(self):
		frappe.db.set_single_value("System Settings", {"server_name": "", "agent_instructions": ""})
		configure()
		self.assertTrue(frappe.db.get_single_value("System Settings", "server_name"))
		self.assertEqual(frappe.db.get_single_value("System Settings", "agent_instructions"), AGENT_INSTRUCTIONS)

		frappe.db.set_single_value("System Settings", {"server_name": "Mine", "agent_instructions": "Mine too"})
		configure()
		self.assertEqual(frappe.db.get_single_value("System Settings", "server_name"), "Mine")
		self.assertEqual(frappe.db.get_single_value("System Settings", "agent_instructions"), "Mine too")


class TestOverviewAndSearch(IntegrationTestCase):
	def test_site_overview(self):
		overview = api.site_overview()
		self.assertEqual(overview["user"], "Administrator")
		self.assertEqual(overview["today"], today())
		self.assertIn("nxt_connector", overview["apps"])
		self.assertNotIn("Core", overview["doctypes_by_module"])
		self.assertIn("Core", api.site_overview(include_core=True)["doctypes_by_module"])

	def test_search_one_doctype(self):
		note = frappe.get_doc({"doctype": "Note", "title": f"Connector {random_string(8)}"}).insert()
		found = api.search(note.title, doctype="Note")
		self.assertEqual([(r["doctype"], r["name"]) for r in found], [("Note", note.name)])

	def test_search_needs_text(self):
		self.assertRaises(frappe.ValidationError, api.search, "  ")


class TestReports(IntegrationTestCase):
	def test_report_builder_is_refused(self):
		name = f"Connector RB {random_string(6)}"
		frappe.get_doc(
			{"doctype": "Report", "report_name": name, "ref_doctype": "ToDo", "report_type": "Report Builder", "is_standard": "No"}
		).insert()
		self.assertRaises(frappe.ValidationError, api.run_report, name)

	def test_unknown_report(self):
		self.assertRaises(frappe.ValidationError, api.report_filters, "No Such Report 123")

	def test_js_filter_parsing(self):
		source = """{ fieldname: "as_on", label: __("As On"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
			{ fieldname: "kind", label: "Kind", fieldtype: "Select", options: ["", "A", "B"], default: "A" },
			{ fieldname: "weeks", label: __("Weeks"), fieldtype: "Int", default: 4 },
		]"""
		specs = []
		for obj in api._top_level(source, 0, "{", "}"):
			pairs = dict(p.partition(":")[::2] for p in api._split_top(obj, ","))
			specs.append(api._filter_spec({k.strip(): v.strip() for k, v in pairs.items()}))
		self.assertEqual(
			specs[0],
			{"fieldname": "as_on", "label": "As On", "fieldtype": "Date", "required": True, "default_js": "frappe.datetime.get_today()"},
		)
		self.assertEqual(api._js_default(specs[0]), today())
		self.assertEqual(specs[1]["options"], "\nA\nB")
		self.assertEqual(specs[1]["default"], "A")
		self.assertEqual(specs[2]["default"], 4)
		self.assertEqual(api._filter_spec({"fieldname": '"p"', "options": '"\\nCustomer\\nEmployee"'})["options"], "\nCustomer\nEmployee")

	@unittest.skipUnless(HAS_NEXTASH, "needs nextash_services reports")
	def test_list_filters_and_run(self):
		names = [r["name"] for r in api.list_reports(search="trial")]
		self.assertIn("Trial Balance", names)

		filters = {f["fieldname"]: f for f in api.report_filters("Accounts Receivable")["filters"]}
		self.assertTrue(filters["as_on"]["required"])
		self.assertEqual(filters["customer"]["options"], "Customer")

		result = api.run_report("Trial Balance", {"from_date": "2026-01-01", "to_date": "2026-12-31"}, max_rows=3)
		self.assertLessEqual(len(result["rows"]), 3)
		self.assertTrue(all(isinstance(r, dict) for r in result["rows"]))
		self.assertTrue(result["columns"])

	@unittest.skipUnless(HAS_NEXTASH, "needs nextash_services reports")
	def test_run_report_fills_required_dates(self):
		result = api.run_report("Accounts Receivable")
		self.assertEqual(result["filters"]["as_on"], today())


@unittest.skipUnless(HAS_NEXTASH, "needs a submittable nextash_services doctype")
class TestSubmitCancel(IntegrationTestCase):
	def test_submit_then_cancel(self):
		from nextash_services.tests.fixtures import make_employee, make_journal_entry

		employee = make_employee()
		entry = make_journal_entry(
			[("Opening Balance Equity", 1000, 0, None, None), ("Employee Payable", 0, 1000, "Employee", employee.name)],
			submit=False,
		)
		self.assertEqual(api.submit_document("Journal Entry", entry.name)["docstatus"], 1)
		self.assertRaises(frappe.ValidationError, api.submit_document, "Journal Entry", entry.name)
		self.assertEqual(api.cancel_document("Journal Entry", entry.name)["docstatus"], 2)
		self.assertRaises(frappe.ValidationError, api.cancel_document, "Journal Entry", entry.name)

	def test_non_submittable_is_refused(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "x"}).insert()
		self.assertRaises(frappe.ValidationError, api.submit_document, "ToDo", todo.name)


class TestPendingApprovals(IntegrationTestCase):
	def test_assigned_todo_is_listed(self):
		todo = frappe.get_doc(
			{"doctype": "ToDo", "description": "Check connector", "allocated_to": "Administrator"}
		).insert()
		names = [t.get("about") for t in api.pending_approvals()["assigned_to_me"]]
		self.assertIn("Check connector", names)
		todo.delete()


class TestConnectorSettings(IntegrationTestCase):
	def test_save_writes_system_settings(self):
		doc = frappe.get_single("Connector Settings")
		doc.onload()
		original = doc.server_name
		doc.server_name = "Connector Test"
		doc.save()
		self.assertEqual(frappe.db.get_single_value("System Settings", "server_name"), "Connector Test")
		doc.server_name = original
		doc.save()

	def test_only_administrator_sees_it(self):
		from frappe.desk.doctype.desktop_icon.desktop_icon import get_roles_by_icon

		from nxt_connector.connector.doctype.connector_settings.connector_settings import get_connections

		self.assertEqual(get_roles_by_icon([frappe._dict(name="Connector")]).get("Connector"), ["Administrator"])

		email = f"connector-{random_string(6)}@example.com"
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "SM", "roles": [{"role": "System Manager"}]}
		).insert()
		frappe.set_user(user.name)
		try:
			self.assertFalse(frappe.has_permission("Connector Settings", "read"))
			self.assertRaises(frappe.PermissionError, get_connections)
		finally:
			frappe.set_user("Administrator")
