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


# Fallback routing for v15. Root aliases are explicitly opted in via Settings.
website_redirects = [
    {"source": "/.well-known/oauth-protected-resource/api/method/tekma_mcp.api.mcp",
     "target": "/api/method/tekma_mcp.oauth.protected_resource"},
    {"source": "/.well-known/oauth-authorization-server/tekma-mcp",
     "target": "/api/method/tekma_mcp.oauth.authorization_server"},
]
