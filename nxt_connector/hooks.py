app_name = "nxt_connector"
app_title = "NXT Connector"
app_publisher = "NexTash"
app_description = "Lean MCP connector: report, search, submit and approval tools on Frappe's built-in MCP server"
app_email = "support@nextash.com"
app_license = "mit"

required_apps = ["frappe"]

after_install = "nxt_connector.setup.configure"
after_migrate = "nxt_connector.setup.configure"
