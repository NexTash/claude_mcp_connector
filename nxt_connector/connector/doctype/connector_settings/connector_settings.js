// Copyright (c) 2026, NexTash and contributors
// See license.txt

const METHOD = "nxt_connector.connector.doctype.connector_settings.connector_settings";

frappe.ui.form.on("Connector Settings", {
	refresh(frm) {
		render_connection(frm);
		render_connections(frm);
		frm.add_custom_button(__("Refresh Connected Apps"), () => render_connections(frm));
	},
	enable_mcp(frm) {
		render_connection(frm);
	},
});

function render_connection(frm) {
	const url = frm.doc.__onload?.endpoint || `${window.location.origin}/api/v2/mcp`;
	const is_public = url.startsWith("https://") && !/localhost|127\.0\.0\.1/.test(url);
	const on = frm.doc.enable_mcp;
	const esc = frappe.utils.escape_html;
	const command = `claude mcp add --transport http ${esc(slug(frm.doc.server_name))} ${esc(url)}`;

	frm.get_field("connection_html").$wrapper.html(`
		<div class="nxt-connect">
			<div class="nxt-row">
				<span class="indicator-pill ${on ? "green" : "red"}">
					${on ? __("Connector is on") : __("Connector is off")}
				</span>
			</div>
			<label class="nxt-label">${__("Connector URL")}</label>
			<div class="nxt-copy">
				<code>${esc(url)}</code>
				<button class="btn btn-xs btn-default" data-copy="${esc(url)}">${__("Copy")}</button>
			</div>

			<div class="nxt-steps">
				<div>
					<h6>${__("Claude Code")}</h6>
					<ol>
						<li>${__("Run in a terminal:")}
							<div class="nxt-copy"><code>${command}</code>
							<button class="btn btn-xs btn-default" data-copy="${command}">${__("Copy")}</button></div>
						</li>
						<li>${__("In Claude Code, type")} <code>/mcp</code>, ${__("pick the server, then Authenticate.")}</li>
						<li>${__("Sign in to this site in the browser and click Allow.")}</li>
					</ol>
				</div>
				<div>
					<h6>${__("claude.ai")}</h6>
					${
						is_public
							? `<ol>
								<li>${__("Settings → Connectors → Add custom connector.")}</li>
								<li>${__("Paste the connector URL above.")}</li>
								<li>${__("Connect, sign in to this site and click Allow.")}</li>
							</ol>`
							: `<p class="text-muted">${__(
									"claude.ai can only reach a site on public HTTPS. This address is local, so use Claude Code here, or put the site on a public domain first."
							  )}</p>`
					}
				</div>
			</div>
			<p class="text-muted small">${__(
				"Claude acts as the person who signs in and sees only what their roles allow. Desk users can connect; portal-only employees cannot unless you add their role below."
			)}</p>
		</div>
		<style>
			.nxt-connect .nxt-row { margin-bottom: var(--margin-md); }
			.nxt-connect .nxt-label { font-size: var(--text-sm); color: var(--text-muted); margin-bottom: 4px; }
			.nxt-connect .nxt-copy { display: flex; gap: 8px; align-items: center; margin: 4px 0 var(--margin-md); flex-wrap: wrap; }
			.nxt-connect .nxt-copy code { padding: 6px 10px; border-radius: var(--border-radius); background: var(--control-bg); overflow-wrap: anywhere; }
			.nxt-connect .nxt-steps { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: var(--margin-lg); }
			.nxt-connect .nxt-steps ol { padding-left: 18px; margin-bottom: 0; }
			.nxt-connect .nxt-steps li { margin-bottom: 6px; }
			.nxt-apps td, .nxt-apps th { vertical-align: middle; }
		</style>
	`);
	bind_copy(frm.get_field("connection_html").$wrapper);
}

function render_connections(frm) {
	const $wrapper = frm.get_field("connections_html").$wrapper;
	$wrapper.html(`<p class="text-muted">${__("Loading…")}</p>`);
	frappe.call(`${METHOD}.get_connections`).then(({ message: apps }) => {
		if (!apps?.length) {
			$wrapper.html(`<p class="text-muted">${__("No app has connected yet.")}</p>`);
			return;
		}
		const esc = frappe.utils.escape_html;
		const rows = apps
			.map(
				(app) => `
				<tr>
					<td><b>${esc(app.app_name || app.name)}</b>
						<div class="text-muted small">${__("Added")} ${frappe.datetime.prettyDate(app.creation)}</div></td>
					<td>${
						app.connected
							? `<span class="indicator-pill green">${__("Signed in")}</span>`
							: `<span class="indicator-pill gray">${__("Not signed in")}</span>`
					}</td>
					<td>${app.users.map(esc).join(", ") || "—"}</td>
					<td>${app.last_used ? frappe.datetime.prettyDate(app.last_used) : "—"}</td>
					<td class="text-right">
						<button class="btn btn-xs btn-danger" data-client="${esc(app.name)}">${__("Disconnect")}</button>
					</td>
				</tr>`
			)
			.join("");
		$wrapper.html(`
			<table class="table table-bordered nxt-apps">
				<thead><tr>
					<th>${__("App")}</th><th>${__("Status")}</th><th>${__("Used by")}</th>
					<th>${__("Last active")}</th><th></th>
				</tr></thead>
				<tbody>${rows}</tbody>
			</table>`);
		$wrapper.find("[data-client]").on("click", (e) => {
			const client = e.currentTarget.dataset.client;
			frappe.confirm(
				__("Disconnect this app? It is signed out at once and must connect again to be used."),
				() =>
					frappe
						.call({ method: `${METHOD}.disconnect`, args: { client } })
						.then(() => {
							frappe.show_alert({ message: __("Disconnected"), indicator: "green" });
							render_connections(frm);
						})
			);
		});
	});
}

function bind_copy($wrapper) {
	$wrapper.find("[data-copy]").on("click", (e) => {
		frappe.utils.copy_to_clipboard(e.currentTarget.dataset.copy);
	});
}

function slug(name) {
	return (name || "frappe").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "frappe";
}
