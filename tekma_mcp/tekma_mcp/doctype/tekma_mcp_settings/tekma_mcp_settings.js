function show_tekma_urls(frm) {
    const base = (frm.doc.base_url || "").replace(/\/+$/, "");
    const root = frm.fields_dict.endpoints.$wrapper.empty();
    if (!base) return;
    const urls = {
        "MCP Server": "/api/method/tekma_mcp.api.mcp",
        "Issuer": "/tekma-mcp",
        "Authorize": "/api/method/tekma_mcp.oauth.authorize",
        "Token": "/api/method/tekma_mcp.oauth.token",
        "Connection Status": "/api/method/tekma_mcp.oauth.status",
        "Revoke": "/api/method/tekma_mcp.oauth.revoke",
        "Protected Resource": "/.well-known/oauth-protected-resource/api/method/tekma_mcp.api.mcp",
        "Authorization Metadata": "/.well-known/oauth-authorization-server/tekma-mcp"
    };
    if (frm.doc.allow_dynamic_registration) urls.Register = "/api/method/tekma_mcp.oauth.register";
    for (const [label, path] of Object.entries(urls)) {
        $("<div>").text(label).appendTo(root);
        $("<input>").attr({readonly:true, "aria-label":label}).addClass("form-control")
            .val(base + path).on("click", function() { this.select(); }).appendTo(root);
    }
    $("<p>").text("Scope tekma:read · Authorization Code + PKCE S256").appendTo(root);
}
frappe.ui.form.on("Tekma MCP Settings", {
    refresh: show_tekma_urls, base_url: show_tekma_urls,
    allow_dynamic_registration: show_tekma_urls,
    cimd_urls(frm) { frm.set_value("privacy_verified", 0); },
    allow_client_secret(frm) { frm.set_value("privacy_verified", 0); },
    root_discovery(frm) { frm.set_value("privacy_verified", 0); },
    callbacks(frm) { frm.set_value("privacy_verified", 0); },
    clients_json(frm) { frm.set_value("privacy_verified", 0); }
});
