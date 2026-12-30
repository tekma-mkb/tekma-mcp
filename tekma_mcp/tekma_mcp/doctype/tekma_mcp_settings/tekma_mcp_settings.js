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
    const result = $("<pre>").css({"white-space": "pre-wrap", "margin-top": "12px"}).appendTo(root);
    $("<button>").attr("type", "button").addClass("btn btn-default")
        .text("Periksa discovery OAuth").insertBefore(result).on("click", async function () {
            const button = $(this).prop("disabled", true);
            result.text("Memeriksa endpoint publik tanpa cookie login…");
            const messages = [];
            try {
                if (frm.is_dirty()) {
                    result.text("Simpan Settings terlebih dahulu, lalu ulangi pemeriksaan.");
                    return;
                }
                if (new URL(base).origin !== window.location.origin) {
                    result.text("Buka Settings melalui ERPNext Base URL agar pemeriksaan memakai domain publik yang benar.");
                    return;
                }
                const read = async (path, validate) => {
                    try {
                        const response = await fetch(path, {credentials: "omit", cache: "no-store",
                            headers: {Accept: "application/json"}, signal: AbortSignal.timeout(10000)});
                        const body = await response.json();
                        if (!response.ok || !validate(body)) throw new Error(`HTTP ${response.status}: respons metadata tidak sesuai`);
                        return body;
                    } catch (error) {
                        messages.push(`${path}: GAGAL (${error.message}). Periksa proxy/WAF dan routing Frappe.`);
                        return null;
                    }
                };
                const status = await read("/api/method/tekma_mcp.oauth.status", body => body.read_only === true);
                const metadata = await read(urls["Authorization Metadata"], body => body.issuer === base + "/tekma-mcp");
                const resource = await read(urls["Protected Resource"], body => body.resource === base + urls["MCP Server"]
                    && Array.isArray(body.authorization_servers) && body.authorization_servers.includes(base + "/tekma-mcp"));
                if (!metadata) await read("/api/method/tekma_mcp.oauth.authorization_server", body => body.issuer === base + "/tekma-mcp");
                if (!resource) await read("/api/method/tekma_mcp.oauth.protected_resource", body => body.resource === base + urls["MCP Server"]);
                if (status) {
                    for (const check of status.checks || []) {
                        messages.push(`${check.name}: ${check.ok ? "OK" : check.message}`);
                    }
                    messages.push(`Root discovery aliases: ${status.discovery?.root_aliases ? "aktif" : "nonaktif (opsional)"}`);
                }
                if (metadata) {
                    messages.push(`Registration URL: ${metadata.registration_endpoint || "tidak diumumkan; aktifkan DCR dan simpan"}`);
                    messages.push(`CIMD: ${metadata.client_id_metadata_document_supported ? "aktif" : "nonaktif; belum ada URL metadata yang disetujui"}`);
                }
                if (metadata && resource) messages.push("Discovery canonical: OK dari browser ini. Akses jaringan client AI belum diuji.");
                messages.push("Jika client tetap tidak mendeteksi DCR, salin Registration URL ke OAuth endpoints lalu muat ulang konektor. Callback harus sama persis dengan yang ditampilkan client.");
                result.text(messages.join("\n"));
            } finally {
                button.prop("disabled", false);
            }
        });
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
