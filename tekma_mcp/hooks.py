app_name = "tekma_mcp"
app_title = "Tekma MCP"
app_publisher = "TEKMA"
app_description = "Read-only MCP connector for Frappe and ERPNext v15"
app_email = ""
app_license = "MIT"

# No document events, scheduled jobs, write tools or global permission overrides.
auth_hooks = ["tekma_mcp.oauth.authenticate"]
before_request = ["tekma_mcp.oauth.discovery"]
after_request = ["tekma_mcp.oauth.after_request"]
