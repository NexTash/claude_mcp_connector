"""Tools this connector adds to Frappe's built-in MCP server.

Every function here is whitelisted, so MCP clients find it with search_methods
and run it with call_method. Each runs as the signed-in user: Frappe's own
permission checks apply, nothing here bypasses them. The first docstring line
is what an agent sees in search results, so keep it a plain sentence.
"""

import json
import re
from pathlib import Path
from typing import Any

import frappe
from frappe import _
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.utils import cint, cstr, get_first_day, get_last_day, getdate, strip_html, today
from frappe.utils.global_search import search as global_search

MAX_ROWS = 500
AUTOMATIC_ROLES = {"All", "Guest", "Desk User", "System User"}


# --------------------------------------------------------------------------- overview


@frappe.whitelist()
def site_overview(include_core: bool = False) -> dict[str, Any]:
	"""Describe this site for the signed-in user: their roles, installed apps and the doctypes and reports they can open.

	Call this first in a session. Frappe's own core modules (Core, Desk, Email,
	Website...) are left out unless include_core is true.
	"""
	user = frappe.session.user
	core_modules = set(frappe.get_module_list("frappe")) if not include_core else set()
	modules: dict[str, list[str]] = {}
	for row in frappe.get_all(
		"DocType",
		filters={"istable": 0},
		fields=["name", "module", "issingle", "is_submittable"],
		order_by="module, name",
	):
		if row.module in core_modules or not frappe.has_permission(row.name, "read", user=user):
			continue
		label = row.name
		if row.issingle:
			label += " (settings)"
		elif row.is_submittable:
			label += " (submittable)"
		modules.setdefault(row.module, []).append(label)

	return {
		"site": frappe.local.site,
		"user": user,
		"full_name": frappe.utils.get_fullname(user),
		"roles": sorted(set(frappe.get_roles(user)) - AUTOMATIC_ROLES),
		"apps": {app: frappe.get_attr(f"{app}.__version__") for app in frappe.get_installed_apps()},
		"default_currency": frappe.db.get_default("currency"),
		"today": today(),
		"doctypes_by_module": modules,
		"report_count": len(_permitted_reports()),
	}


# --------------------------------------------------------------------------- search


@frappe.whitelist()
def search(text: str, doctype: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
	"""Find records by name, title or other searchable text across the doctypes the user can read.

	Give doctype to search one doctype only. Matches come back as
	{doctype, name, title}. Use get_document on a match for its full record.
	"""
	text = cstr(text).strip()
	if not text:
		frappe.throw(_("Give some text to search for."))
	limit = max(1, min(cint(limit) or 20, 100))

	if doctype:
		frappe.has_permission(doctype, "read", throw=True)
		return _search_doctype(doctype, text, limit)

	found: list[dict[str, Any]] = []
	seen: set[tuple[str, str]] = set()

	def add(rows):
		for row in rows:
			key = (row["doctype"], row["name"])
			if key not in seen and len(found) < limit:
				seen.add(key)
				found.append(row)

	add(
		{"doctype": r.doctype, "name": r.name, "title": strip_html(r.content or "")[:140]}
		for r in global_search(text, limit=limit)
		if frappe.has_permission(r.doctype, "read", doc=r.name)
	)
	for dt in _searchable_doctypes():
		if len(found) >= limit:
			break
		add(_search_doctype(dt, text, 5))
	return found


def _searchable_doctypes() -> list[str]:
	core_modules = set(frappe.get_module_list("frappe"))
	return [
		d.name
		for d in frappe.get_all(
			"DocType", filters={"istable": 0, "issingle": 0, "is_virtual": 0}, fields=["name", "module"]
		)
		if d.module not in core_modules and frappe.has_permission(d.name, "read")
	]


def _search_doctype(doctype: str, text: str, limit: int) -> list[dict[str, Any]]:
	meta = frappe.get_meta(doctype)
	title_field = meta.title_field if meta.title_field and meta.has_field(meta.title_field) else None
	fields = {"name"}
	if title_field:
		fields.add(title_field)
	for fieldname in (meta.search_fields or "").split(","):
		fieldname = fieldname.strip()
		df = meta.get_field(fieldname)
		if df and df.fieldtype in ("Data", "Link", "Select", "Small Text", "Dynamic Link", "Read Only"):
			fields.add(fieldname)

	rows = frappe.get_list(
		doctype,
		fields=list({"name", title_field} - {None}),
		or_filters={f: ("like", f"%{text}%") for f in fields},
		limit=limit,
		order_by="modified desc",
	)
	return [
		{"doctype": doctype, "name": r.name, "title": cstr(r.get(title_field) or r.name) if title_field else r.name}
		for r in rows
	]


# --------------------------------------------------------------------------- reports


@frappe.whitelist()
def list_reports(search: str | None = None, module: str | None = None) -> list[dict[str, Any]]:
	"""List the reports the user may run, with their type and the doctype each one is about.

	Narrow with search (part of the name) or module. Script and Query reports
	run with run_report; Report Builder reports are saved list views of one
	doctype.
	"""
	needle = cstr(search).lower().strip()
	return [
		r
		for r in _permitted_reports()
		if (not needle or needle in r["name"].lower()) and (not module or r["module"] == module)
	]


def _permitted_reports() -> list[dict[str, Any]]:
	allowed = set(frappe.get_user().get_all_reports())
	return [
		{"name": r.name, "type": r.report_type, "module": r.module, "about": r.ref_doctype}
		for r in frappe.get_all(
			"Report",
			filters={"disabled": 0},
			fields=["name", "report_type", "module", "ref_doctype"],
			order_by="module, name",
		)
		if r.name in allowed
	]


@frappe.whitelist()
def report_filters(report: str) -> dict[str, Any]:
	"""Show the filters a report takes: fieldname, label, type, options, whether required, and its default.

	Defaults written in JavaScript are returned as text (default_js); run_report
	fills the common date ones (today, month start or end, year start or end)
	itself when you leave a required date filter out.
	"""
	doc = _report_doc(report)
	filters = _js_filters(doc)
	known = {f["fieldname"] for f in filters}
	for row in doc.get("filters") or []:
		if row.fieldname in known:
			continue
		filters.append(
			_without_empty(
				{
					"fieldname": row.fieldname,
					"label": row.label,
					"fieldtype": row.fieldtype,
					"options": row.options,
					"required": bool(row.mandatory),
					"default": row.default,
				}
			)
		)
	return {"report": doc.name, "type": doc.report_type, "about": doc.ref_doctype, "filters": filters}


@frappe.whitelist()
def run_report(report: str, filters: dict | str | None = None, max_rows: int = 200) -> dict[str, Any]:
	"""Run a Script or Query report and return its columns and rows as plain records.

	filters is an object of fieldname to value, as report_filters lists them.
	Rows come back as {fieldname: value} with empty values left out; at most
	max_rows rows (up to 500), with total_rows saying how many there were.
	Any summary cards and message the report produces are included.
	"""
	from frappe.desk.query_report import run

	doc = _report_doc(report)
	if doc.report_type == "Report Builder":
		frappe.throw(
			_("{0} is a Report Builder view of {1}: use list_documents on {1} instead.").format(
				doc.name, doc.ref_doctype
			)
		)

	filters = json.loads(filters) if isinstance(filters, str) and filters.strip() else dict(filters or {})
	for spec in _js_filters(doc):
		if spec["fieldname"] not in filters and spec.get("required"):
			value = _js_default(spec)
			if value is not None:
				filters[spec["fieldname"]] = value

	result = run(doc.name, filters=filters, ignore_prepared_report=True)
	columns = [_column(c) for c in result.get("columns") or []]
	raw_rows = result.get("result") or []
	limit = max(1, min(cint(max_rows) or 200, MAX_ROWS))

	rows = []
	for raw in raw_rows:
		if len(rows) >= limit:
			break
		row = _row(raw, columns)
		if row:
			rows.append(row)

	out = {
		"report": doc.name,
		"filters": filters,
		"columns": [_without_empty(c) for c in columns],
		"rows": rows,
		"total_rows": len(raw_rows),
	}
	if len(raw_rows) > len(rows):
		out["truncated"] = True
	if summary := result.get("report_summary"):
		out["summary"] = [
			_without_empty({"label": s.get("label"), "value": s.get("value")}) for s in summary if s
		]
	if message := result.get("message"):
		out["message"] = strip_html(cstr(message))
	return out


def _report_doc(report: str):
	if not frappe.db.exists("Report", report):
		frappe.throw(_("No report called {0}. Use list_reports to see the names.").format(report))
	doc = frappe.get_doc("Report", report)
	if not doc.is_permitted():
		frappe.throw(_("You are not allowed to run {0}.").format(report), frappe.PermissionError)
	return doc


def _column(column) -> dict[str, Any]:
	if isinstance(column, str):
		# "Label:Fieldtype/Options:width"
		parts = column.split(":")
		label = parts[0]
		fieldtype = parts[1].split("/")[0] if len(parts) > 1 else "Data"
		return {"fieldname": frappe.scrub(label), "label": label, "fieldtype": fieldtype or "Data"}
	label = column.get("label") or column.get("fieldname")
	return {
		"fieldname": column.get("fieldname") or frappe.scrub(cstr(label)),
		"label": cstr(label),
		"fieldtype": column.get("fieldtype") or "Data",
		"options": column.get("options") if column.get("fieldtype") in ("Link", "Currency") else None,
	}


def _row(raw, columns) -> dict[str, Any]:
	if isinstance(raw, dict):
		values = {c["fieldname"]: raw.get(c["fieldname"]) for c in columns}
	elif isinstance(raw, list | tuple):
		values = {c["fieldname"]: v for c, v in zip(columns, raw, strict=False)}
	else:
		return {}
	clean = {}
	for key, value in values.items():
		if value in (None, ""):
			continue
		if isinstance(value, str) and "<" in value:
			value = strip_html(value).strip()
		clean[key] = value
	return clean


# ---- reading filters from a report's .js file

_LABEL = re.compile(r"""^__\(\s*(['"`])(.*?)\1""", re.S)
_STRING = re.compile(r"""^(['"`])(.*)\1$""", re.S)


def _js_filters(doc) -> list[dict[str, Any]]:
	"""Read `filters: [...]` from a standard report's .js file. Returns [] when there is none."""
	if doc.is_standard != "Yes" or not doc.module:
		return []
	app = frappe.local.module_app.get(frappe.scrub(doc.module))
	if not app:
		return []
	folder = frappe.scrub(doc.name)
	path = Path(frappe.get_module_path(doc.module)) / "report" / folder / f"{folder}.js"
	if not path.is_file():
		return []
	source = path.read_text()
	start = re.search(r"\bfilters\s*:\s*\[", source)
	if not start:
		return []
	filters = []
	for obj in _top_level(source, start.end(), "{", "}"):
		spec = {}
		for pair in _split_top(obj, ","):
			key, sep, value = pair.partition(":")
			if not sep:
				continue
			spec[key.strip().strip("'\"")] = value.strip()
		if "fieldname" not in spec:
			continue
		filters.append(_filter_spec(spec))
	return filters


def _filter_spec(spec: dict[str, str]) -> dict[str, Any]:
	def text(value):
		if value is None:
			return None
		if m := _LABEL.match(value):
			return _unescape(m.group(2))
		if m := _STRING.match(value):
			return _unescape(m.group(2))
		return None

	out = {
		"fieldname": text(spec["fieldname"]),
		"label": text(spec.get("label")),
		"fieldtype": text(spec.get("fieldtype")) or "Data",
		"options": text(spec.get("options")),
		"required": spec.get("reqd", "0").strip() in ("1", "true"),
	}
	if (default := spec.get("default")) is not None:
		literal = text(default)
		if literal is not None:
			out["default"] = literal
		elif re.fullmatch(r"-?\d+(\.\d+)?", default):
			out["default"] = json.loads(default)
		elif default in ("true", "false"):
			out["default"] = default == "true"
		else:
			out["default_js"] = default
	if out["fieldtype"] == "Select" and out.get("options") is None and spec.get("options", "").startswith("["):
		out["options"] = "\n".join(
			t for t in (text(o.strip()) for o in _split_top(spec["options"][1:-1], ",")) if t is not None
		)
	return _without_empty(out, keep=("required",))


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "'": "'", '"': '"', "`": "`", "\\": "\\"}


def _unescape(text: str) -> str:
	return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), text)


def _js_default(spec: dict[str, Any]):
	if "default" in spec:
		return spec["default"]
	expr = spec.get("default_js") or ""
	if not spec.get("fieldtype", "").startswith("Date"):
		return None
	known = {
		"frappe.datetime.get_today()": today,
		"frappe.datetime.now_date()": today,
		"frappe.datetime.month_start()": lambda: str(get_first_day(today())),
		"frappe.datetime.month_end()": lambda: str(get_last_day(today())),
		"frappe.datetime.year_start()": lambda: f"{getdate().year}-01-01",
		"frappe.datetime.year_end()": lambda: f"{getdate().year}-12-31",
	}
	fn = known.get(expr.replace(" ", ""))
	return fn() if fn else None


def _top_level(source: str, pos: int, open_: str, close: str) -> list[str]:
	"""Text of each `{...}` directly inside the array that starts at pos, until its closing `]`."""
	items, depth, quote, begin = [], 0, None, None
	i = pos
	while i < len(source):
		ch = source[i]
		if quote:
			if ch == "\\":
				i += 1
			elif ch == quote:
				quote = None
		elif ch in "'\"`":
			quote = ch
		elif ch in "{[(":
			if depth == 0 and ch == open_:
				begin = i + 1
			depth += 1
		elif ch in "}])":
			if depth == 0:
				break
			depth -= 1
			if depth == 0 and ch == close and begin is not None:
				items.append(source[begin:i])
				begin = None
		i += 1
	return items


def _split_top(text: str, sep: str) -> list[str]:
	parts, depth, quote, current = [], 0, None, []
	i = 0
	while i < len(text):
		ch = text[i]
		if quote:
			if ch == "\\" and i + 1 < len(text):
				current.append(ch)
				i += 1
				ch = text[i]
			elif ch == quote:
				quote = None
		elif ch in "'\"`":
			quote = ch
		elif ch in "{[(":
			depth += 1
		elif ch in "}])":
			depth -= 1
		elif ch == sep and depth == 0:
			parts.append("".join(current))
			current = []
			i += 1
			continue
		current.append(ch)
		i += 1
	if "".join(current).strip():
		parts.append("".join(current))
	return parts


# --------------------------------------------------------------------------- submit / cancel


@frappe.whitelist(methods=["POST"])
def submit_document(doctype: str, name: str) -> dict[str, Any]:
	"""Submit a draft of a submittable doctype, which posts it (for example to the ledger). Ask the user first.

	Fails with Frappe's own message if the draft is invalid or the user may not submit it.
	"""
	doc = frappe.get_doc(doctype, name)
	if not doc.meta.is_submittable:
		frappe.throw(_("{0} documents are not submitted; just save them.").format(doctype))
	if doc.docstatus != 0:
		frappe.throw(_("{0} {1} is not a draft.").format(doctype, name))
	doc.submit()
	return _status(doc)


@frappe.whitelist(methods=["POST"])
def cancel_document(doctype: str, name: str) -> dict[str, Any]:
	"""Cancel a submitted document, which reverses what it posted. Ask the user first.

	To correct a document, cancel it and then amend: create a copy with
	amended_from set to the cancelled name.
	"""
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus != 1:
		frappe.throw(_("{0} {1} is not submitted.").format(doctype, name))
	doc.cancel()
	return _status(doc)


def _status(doc) -> dict[str, Any]:
	return {
		"doctype": doc.doctype,
		"name": doc.name,
		"docstatus": doc.docstatus,
		"status": doc.get("status"),
		"workflow_state": doc.get("workflow_state"),
	}


# --------------------------------------------------------------------------- workflows


@frappe.whitelist()
def workflow_actions(doctype: str, name: str) -> dict[str, Any]:
	"""List the workflow actions the user can take on a document now, and the state each leads to."""
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	transitions = get_transitions(doc)
	return {
		**_status(doc),
		"actions": [{"action": t["action"], "next_state": t["next_state"]} for t in transitions],
	}


@frappe.whitelist(methods=["POST"])
def apply_workflow_action(doctype: str, name: str, action: str) -> dict[str, Any]:
	"""Apply a workflow action (such as Approve or Reject) to a document. Ask the user first."""
	doc = apply_workflow(frappe.get_doc(doctype, name), action)
	return _status(doc)


@frappe.whitelist()
def pending_approvals(limit: int = 50) -> dict[str, Any]:
	"""List work waiting on the user: open workflow actions they can take, and open items assigned to them."""
	limit = max(1, min(cint(limit) or 50, 200))
	actions = frappe.get_list(
		"Workflow Action",
		filters={"status": "Open"},
		fields=["reference_doctype", "reference_name", "workflow_state", "creation"],
		order_by="creation desc",
		limit=limit,
	)
	assigned = frappe.get_all(
		"ToDo",
		filters={"allocated_to": frappe.session.user, "status": "Open"},
		fields=["reference_type", "reference_name", "description", "date", "priority"],
		order_by="date asc, creation desc",
		limit=limit,
	)
	return {
		"workflow_actions": [
			{
				"doctype": a.reference_doctype,
				"name": a.reference_name,
				"state": a.workflow_state,
				"since": str(a.creation)[:10],
			}
			for a in actions
		],
		"assigned_to_me": [
			_without_empty(
				{
					"doctype": t.reference_type,
					"name": t.reference_name,
					"about": strip_html(t.description or "")[:200],
					"due": str(t.date) if t.date else None,
					"priority": t.priority,
				}
			)
			for t in assigned
		],
	}


# --------------------------------------------------------------------------- helpers


def _without_empty(data: dict[str, Any], keep: tuple[str, ...] = ()) -> dict[str, Any]:
	return {k: v for k, v in data.items() if k in keep or v not in (None, "", [], {})}
