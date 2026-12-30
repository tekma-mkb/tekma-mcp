"""Scoped OAuth 2.1 public-client flow for this MCP endpoint only.

Frappe handles interactive user login. The app issues its own opaque access
and rotating refresh tokens. Never issue or consume Frappe OAuth API tokens.
"""
import base64
import hashlib
import hmac
import html
import re
import time
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl, quote

import frappe
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response

from . import config as cfg, store, cimd

ACCESS_PREFIX = "tmcp_at_"
REFRESH_PREFIX = "tmcp_rt_"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CLIENT_TTL = 90 * 86400
CONSENT_TTL = 600
CODE_TTL = 120
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}\Z")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9._~-]{1,200}\Z")
BODY_LIMIT = 32768

def response(body, status=200, headers=None):
    import json
    return Response(json.dumps(body, ensure_ascii=False, allow_nan=False), status=status,
                    content_type="application/json",
                    headers={"Cache-Control": "no-store", "Pragma": "no-cache",
                             "X-Content-Type-Options": "nosniff", **(headers or {})})

def error(code, status=400):
    return response({"error": code}, status)

def challenge_header():
    return 'Bearer resource_metadata="' + cfg.base_url() + cfg.RESOURCE_METADATA + '", scope="' + cfg.SCOPE + '"'

def unauthorized():
    return response({"error": "invalid_token"}, 401, {"WWW-Authenticate": challenge_header()})

def _client(client_id):
    if cimd.valid_url(client_id):
        return store.get("cimd", client_id)
    if not isinstance(client_id, str) or not IDENTIFIER.fullmatch(client_id):
        return None
    fixed = cfg.mapping("clients").get(client_id)
    if isinstance(fixed, list):
        return {"redirect_uris": fixed}
    if cfg.settings().get("allow_dynamic_registration", True) is True:
        client = store.get("client", client_id)
        if client and client.get("auth_method") == "client_secret_post" and cfg.settings().get("allow_client_secret") is not True:
            return None
        return client
    return None

def _client_auth(client, form):
    if not client or frappe.request.headers.get("Authorization"):
        return False
    method = client.get("auth_method", "none")
    secret = form.get("client_secret")
    if method == "none":
        return secret in (None, "")
    if method != "client_secret_post" or cfg.settings().get("allow_client_secret") is not True:
        return False
    return (isinstance(secret, str) and 0 < len(secret) <= 256
            and isinstance(client.get("secret_digest"), str)
            and hmac.compare_digest(store.digest(secret), client["secret_digest"]))


def _redirect_allowed(uri):
    allowed = cfg.settings().get("allowed_redirect_uris")
    return isinstance(allowed, list) and uri in allowed and cfg.valid_callback(uri)

def _valid_redirect(client, uri):
    return bool(client and _redirect_allowed(uri) and uri in client.get("redirect_uris", []))

def _resource_ok(value):
    # Older clients can omit resource. The only resource this server can issue is our exact MCP URL.
    return value in (None, "", cfg.resource())

def _ip():
    return str(getattr(frappe.local, "request_ip", None) or "unknown")

def _request_form():
    req = frappe.request
    if req.args and req.method == "POST":
        raise cfg.Refused("Unexpected query string.")
    if req.method == "POST" and req.mimetype != "application/x-www-form-urlencoded":
        raise cfg.Refused("Expected a form-encoded request.")
    data = req.args if req.method == "GET" else req.form
    if any(len(data.getlist(k)) != 1 for k in data):
        raise cfg.Refused("Duplicate form parameter.")
    return data.to_dict()

def _redirect(url):
    return Response(status=302, headers={"Location": url, "Cache-Control": "no-store",
                                        "Referrer-Policy": "no-referrer"})

def _callback(uri, **params):
    p = urlsplit(uri)
    # Avoid duplicate response parameters configured in a redirect.
    pairs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k not in params]
    return _redirect(urlunsplit(p._replace(query=urlencode([*pairs, *params.items()]))))

def protected_metadata():
    return {"resource": cfg.resource(), "authorization_servers": [cfg.issuer()],
            "scopes_supported": [cfg.SCOPE], "bearer_methods_supported": ["header"],
            "resource_name": "Tekma MCP"}

def authorization_metadata():
    prefix = cfg.base_url() + cfg.OAUTH_PREFIX
    data = {"issuer": cfg.issuer(), "authorization_endpoint": prefix + "authorize",
            "token_endpoint": prefix + "token", "revocation_endpoint": prefix + "revoke",
            "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [cfg.SCOPE], "authorization_response_iss_parameter_supported": True}
    if cfg.settings().get("allow_dynamic_registration", True) is True:
        data["registration_endpoint"] = prefix + "register"
    data["client_id_metadata_document_supported"] = True
    if cfg.settings().get("allow_client_secret") is True:
        data["token_endpoint_auth_methods_supported"].append("client_secret_post")
    return data


def _metadata_reply(kind):
    # Public capability discovery must work before activation or OAuth login.
    # Authorization, registration and MCP access retain their own activation gates.
    try:
        return response(protected_metadata() if kind == "resource" else authorization_metadata())
    except cfg.Refused:
        return error("temporarily_unavailable", 503)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def protected_resource():
    return _metadata_reply("resource")


@frappe.whitelist(allow_guest=True, methods=["GET"])
def authorization_server():
    return _metadata_reply("authorization")


@frappe.whitelist(allow_guest=True, methods=["GET"])
def status():
    active = cfg.enabled()
    try:
        return _status_response(active)
    except cfg.Refused:
        return error("temporarily_unavailable", 503)

def _status_response(active):
    settings = cfg.settings()
    checks = []
    def check(name, ok, message):
        checks.append({"name": name, "ok": ok, "message": message})
    check("enabled", settings.get("enabled") is True, "Aktifkan Enable Tekma MCP.")
    check("privacy_verified", settings.get("privacy_verified") is True,
          "Verifikasi privasi lalu simpan Settings.")
    callbacks = settings.get("allowed_redirect_uris", [])
    check("callbacks", bool(callbacks) and all(cfg.valid_callback(u) for u in callbacks),
          "Daftarkan callback HTTPS persis yang ditampilkan client, termasuk path lengkap.")
    metadata = authorization_metadata()
    dcr = "registration_endpoint" in metadata
    cimd_supported = metadata["client_id_metadata_document_supported"]
    check("client_registration", dcr or cimd_supported or bool(cfg.mapping("clients")),
          "Gunakan DCR, CIMD otomatis, atau static client.")
    return response({"enabled": active, "resource": cfg.resource(),
        "issuer": cfg.issuer(), "scope": cfg.SCOPE,
        "registration_endpoint": metadata.get("registration_endpoint"),
        "dcr": {"advertised": dcr, "available": active and dcr},
        "cimd": cimd_supported,
        "cimd_reason": "automatic_public_https_metadata",
        "discovery": {"authorization_metadata": cfg.base_url() + cfg.AUTH_METADATA,
                      "protected_resource": cfg.base_url() + cfg.RESOURCE_METADATA,
                      "authorization_fallback": cfg.base_url() + cfg.OAUTH_PREFIX + "authorization_server",
                      "resource_fallback": cfg.base_url() + cfg.OAUTH_PREFIX + "protected_resource",
                      "root_aliases": settings.get("root_discovery") is True,
                      "external_reachability": "not_checked"},
        "checks": checks, "ready": active and all(c["ok"] for c in checks),
        "read_only": True})


class _Discovery(HTTPException):
    def __init__(self, reply):
        super().__init__(response=reply)

def discovery():
    req = getattr(frappe.local, "request", None)
    if not req or req.method not in ("GET", "HEAD"):
        return
    path = req.path.rstrip("/")
    if path in (cfg.RESOURCE_METADATA, cfg.AUTH_METADATA):
        raise _Discovery(_metadata_reply("resource" if path == cfg.RESOURCE_METADATA else "authorization"))
    aliases = {"/.well-known/oauth-protected-resource": cfg.RESOURCE_METADATA,
               "/.well-known/oauth-authorization-server": cfg.AUTH_METADATA}
    if path in aliases and cfg.settings().get("root_discovery") is True:
        raise _Discovery(_metadata_reply("resource" if aliases[path] == cfg.RESOURCE_METADATA else "authorization"))

def after_request(response, request):
    if response is not None and request is not None and request.path == cfg.MCP_PATH:
        response.headers["Cache-Control"] = "no-store"
        if response.status_code == 401:
            try:
                response.headers["WWW-Authenticate"] = challenge_header()
            except cfg.Refused:
                pass

def authenticate():
    """Frappe auth hook. An app token cannot authenticate any other route.

    Frappe v15 may dispatch top-level 'cmd' before normal API routing. Reject
    it (and query parameters) before resolving scoped credentials.
    """
    req = getattr(frappe.local, "request", None)
    if req is None:
        return
    parts = req.headers.get("Authorization", "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].startswith(ACCESS_PREFIX):
        return
    value = parts[1]
    if (len(value) > 150 or req.path != cfg.MCP_PATH or req.method != "POST"
            or req.args or not req.is_json or "cmd" in frappe.form_dict):
        raise frappe.AuthenticationError
    if req.headers.get("Origin") and req.headers["Origin"] not in cfg.origins():
        raise frappe.AuthenticationError
    try:
        entry = store.get("access", value)
        if (not entry or entry.get("resource") != cfg.resource() or entry.get("scope") != cfg.SCOPE
                or not _valid_redirect(_client(entry.get("client_id")), entry.get("redirect_uri")) or not cfg.access_allowed(entry.get("user"))):
            raise frappe.AuthenticationError
        user = entry["user"]
    except Exception:
        raise frappe.AuthenticationError from None
    # set_user clears form_dict / session-context caches. Do not pass untrusted RPC
    # keys to Frappe's method dispatcher; the MCP handler parses its own JSON.
    frappe.set_user(user)
    frappe.local.tekma_mcp_authenticated_user = user

def _authorize_args(data):
    client_id = data.get("client_id")
    uri = data.get("redirect_uri")
    if cimd.valid_url(client_id):
        if not _redirect_allowed(uri):
            raise cfg.Refused("Invalid client or redirect.")
        # No outbound requests before Frappe login. Validate the document again
        # on each signed-in authorization and retain only approved redirects.
        if frappe.session.user == "Guest":
            client = {"redirect_uris": [uri]}
        elif cfg.access_allowed(frappe.session.user):
            client = cimd.resolve(client_id, _redirect_allowed, CLIENT_TTL)
        else:
            raise cfg.Refused("Access denied.")
    else:
        client = _client(client_id)
    if not _valid_redirect(client, uri):
        raise cfg.Refused("Invalid client or redirect.")
    if data.get("response_type") != "code" or data.get("code_challenge_method") != "S256":
        raise cfg.Refused("Authorization Code with PKCE S256 required.")
    challenge = data.get("code_challenge")
    if not isinstance(challenge, str) or not CHALLENGE.fullmatch(challenge):
        raise cfg.Refused("Invalid PKCE challenge.")
    state = data.get("state")
    if not isinstance(state, str) or not 1 <= len(state) <= 1024:
        raise cfg.Refused("OAuth state required.")
    if data.get("scope", cfg.SCOPE) != cfg.SCOPE or not _resource_ok(data.get("resource")):
        raise cfg.Refused("Invalid scope or resource.")
    return {"client_id": client_id, "redirect_uri": uri, "state": state,
            "challenge": challenge, "resource": cfg.resource()}

@frappe.whitelist(allow_guest=True, methods=["POST"])
def register():
    if not cfg.enabled() or cfg.settings().get("allow_dynamic_registration", True) is not True:
        return error("access_denied", 403)
    if not store.rate_limit("register-ip", _ip(), 10, 3600) or not store.rate_limit("register-site", "site", 50, 3600):
        return error("temporarily_unavailable", 429)
    req = frappe.request
    if not req.is_json or req.args or len(req.get_data()) > BODY_LIMIT:
        return error("invalid_client_metadata")
    data = req.get_json(silent=True)
    if not isinstance(data, dict):
        return error("invalid_client_metadata")
    redirects = data.get("redirect_uris")
    if not isinstance(redirects, list) or not 1 <= len(redirects) <= 5 or not all(_redirect_allowed(r) for r in redirects):
        return error("invalid_redirect_uri")
    method = data.get("token_endpoint_auth_method", "none")
    if method != "none" and (method != "client_secret_post" or cfg.settings().get("allow_client_secret") is not True):
        return error("invalid_client_metadata")
    for key, supported in (("response_types", {"code"}), ("grant_types", {"authorization_code", "refresh_token"})):
        if key in data and (not isinstance(data[key], list) or not data[key] or
                            not all(isinstance(v, str) and v in supported for v in data[key])):
            return error("invalid_client_metadata")
    client_id = store.random_id("tmcp_client_")
    client = {"redirect_uris": redirects, "auth_method": method}
    extra = {}
    if method == "client_secret_post":
        secret = store.random_id("tmcp_secret_")
        client["secret_digest"] = store.digest(secret)
        extra = {"client_secret": secret, "client_secret_expires_at": int(time.time()) + CLIENT_TTL}
    store.put("client", client_id, client, CLIENT_TTL)
    return response({**extra,"client_id": client_id, "redirect_uris": redirects, "response_types": ["code"],
                     "grant_types": ["authorization_code", "refresh_token"],
                     "token_endpoint_auth_method": method, "scope": cfg.SCOPE}, 201)

@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def authorize():
    if not cfg.enabled():
        return error("access_denied", 403)
    if frappe.request.headers.get("Authorization"):
        return error("access_denied", 403)
    try:
        form = _request_form()
        if not store.rate_limit("authorize", _ip(), 60, 60):
            return error("temporarily_unavailable", 429)
        if frappe.request.method == "GET":
            info = _authorize_args(form)
            if frappe.session.user == "Guest":
                # Frappe authenticates the user, including MFA. Only redirect to a local path.
                url = cfg.OAUTH_PREFIX + "authorize?" + urlencode(form)
                return _redirect("/login?redirect-to=" + quote(url, safe=""))
            if not cfg.access_allowed(frappe.session.user):
                return _callback(info["redirect_uri"], error="access_denied", state=info["state"], iss=cfg.issuer())
            from frappe.sessions import get_csrf_token
            csrf = get_csrf_token()
            nonce = store.random_id("consent_")
            store.put("consent", nonce, {**info, "user": frappe.session.user,
                      "sid": frappe.session.sid}, CONSENT_TTL)
            esc = html.escape
            # Browsers can apply form-action to the POST's redirect destination.
            # Only the already validated callback origin may receive that redirect.
            callback = urlsplit(info["redirect_uri"])
            callback_origin = "https://" + quote(callback.netloc, safe="[]:.-")
            body = f"""<!doctype html><html lang="id"><meta charset="utf-8"><title>Tekma MCP</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{{font:16px system-ui,sans-serif;background:#f4f6f8;color:#172b46;margin:0;padding:32px}}
main{{max-width:540px;margin:40px auto;background:white;padding:28px;border-radius:12px;border:1px solid #dce2e9}}
button{{padding:12px 20px;border:0;border-radius:6px;margin:8px;background:#17365c;color:white;cursor:pointer}}
code{{overflow-wrap:anywhere}}</style><main><h1>Tekma MCP</h1>
<p>Akun: <strong>{esc(frappe.session.user)}</strong></p>
<p>Izinkan client untuk membaca laporan dan data ERPNext sesuai izin akun Anda dan batasan Ignore DocTypes?</p>
<p>Tidak ada izin membuat, mengubah, menghapus atau submit transaksi.</p>
<p>Gunakan data hanya untuk analisis saat ini. Dilarang menyimpan data atau rangkuman ke memori lintas percakapan, serta menggunakannya untuk training atau fine-tuning. Pastikan pengaturan penyedia AI sesuai sebelum menyetujui.</p>
<p>Callback: <code>{esc(info['redirect_uri'])}</code></p>
<form method="post" action="{cfg.OAUTH_PREFIX}authorize" autocomplete="off">
<input type="hidden" name="csrf_token" value="{esc(csrf, quote=True)}">
<input type="hidden" name="consent" value="{esc(nonce, quote=True)}">
<button name="decision" value="allow" type="submit">Izinkan akses baca</button>
<button name="decision" value="deny" type="submit">Tolak</button>
</form></main></html>"""
            return Response(body, content_type="text/html; charset=utf-8", headers={
                "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; form-action 'self' {callback_origin}; frame-ancestors 'none'; base-uri 'none'",
            })
        user = frappe.session.user
        csrf = frappe.session.data.get("csrf_token")
        sent = form.get("csrf_token") or frappe.request.headers.get("X-Frappe-CSRF-Token")
        if not cfg.access_allowed(user) or not csrf or not sent or not hmac.compare_digest(csrf, sent):
            return error("access_denied", 403)
        nonce = form.get("consent")
        if not isinstance(nonce, str) or len(nonce) > 100:
            return error("invalid_request")
        info = store.get("consent", nonce)
        if not info or info.get("user") != user or info.get("sid") != frappe.session.sid:
            return error("invalid_request")
        info = store.consume("consent", nonce)
        if not info or not _valid_redirect(_client(info["client_id"]), info["redirect_uri"]):
            return error("invalid_request")
        if form.get("decision") != "allow":
            return _callback(info["redirect_uri"], error="access_denied", state=info["state"], iss=cfg.issuer())
        code = store.random_id("tmcp_code_")
        info.pop("sid", None)
        store.put("code", code, info, CODE_TTL)
        return _callback(info["redirect_uri"], code=code, state=info["state"], iss=cfg.issuer())
    except cfg.Refused:
        return error("invalid_request")

def _pkce(verifier, challenge):
    if not isinstance(verifier, str) or not VERIFIER.fullmatch(verifier):
        return False
    actual = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(actual, challenge)

def _issue(user, client_id, redirect_uri):
    access, refresh = store.random_id(ACCESS_PREFIX), store.random_id(REFRESH_PREFIX)
    entry = {"user": user, "client_id": client_id, "redirect_uri": redirect_uri, "resource": cfg.resource(), "scope": cfg.SCOPE}
    store.put("access", access, entry, ACCESS_TTL)
    try:
        store.put("refresh", refresh, entry, REFRESH_TTL)
    except Exception:
        store.remove("access", access)
        raise
    return response({"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_TTL,
                     "refresh_token": refresh, "scope": cfg.SCOPE})

@frappe.whitelist(allow_guest=True, methods=["POST"])
def token():
    if not cfg.enabled():
        return error("access_denied", 403)
    if not store.rate_limit("token", _ip(), 60, 60):
        return error("temporarily_unavailable", 429)
    try:
        form = _request_form()
        client_id = form.get("client_id")
        client = _client(client_id)
        if not _client_auth(client, form):
            return error("invalid_client", 401)
        if not _resource_ok(form.get("resource")) or form.get("scope", cfg.SCOPE) != cfg.SCOPE:
            return error("invalid_target")
        grant = form.get("grant_type")
        if grant == "authorization_code":
            kind, identifier = "code", form.get("code")
        elif grant == "refresh_token":
            kind, identifier = "refresh", form.get("refresh_token")
        else:
            return error("unsupported_grant_type")
        if not isinstance(identifier, str) or len(identifier) > 150:
            return error("invalid_grant")
        entry = store.get(kind, identifier)
        if (not entry or entry.get("client_id") != client_id or entry.get("resource") != cfg.resource()
                or not _valid_redirect(client, entry.get("redirect_uri"))
                or not cfg.access_allowed(entry.get("user"))):
            return error("invalid_grant")
        if kind == "code" and (form.get("redirect_uri") != entry.get("redirect_uri")
                or not _valid_redirect(client, entry["redirect_uri"])
                or not _pkce(form.get("code_verifier"), entry["challenge"])):
            return error("invalid_grant")
        # Never consume a grant until the verifier/client has been checked.
        # Atomic consumption prevents authorization or refresh token reuse.
        if not store.consume(kind, identifier):
            return error("invalid_grant")
        return _issue(entry["user"], client_id, entry["redirect_uri"])
    except cfg.Refused:
        return error("invalid_request")

@frappe.whitelist(allow_guest=True, methods=["POST"])
def revoke():
    if not store.rate_limit("revoke", _ip(), 60, 60):
        return error("temporarily_unavailable", 429)
    try:
        form = _request_form()
        value, client_id = form.get("token"), form.get("client_id")
        if isinstance(value, str) and len(value) <= 150 and _client_auth(_client(client_id), form):
            for kind in ("access", "refresh"):
                entry = store.get(kind, value)
                if entry and entry.get("client_id") == client_id:
                    store.remove(kind, value)
        return Response(status=200, headers={"Cache-Control": "no-store"})
    except cfg.Refused:
        return error("invalid_request")
