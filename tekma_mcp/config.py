"""Fail-closed, administrator-owned configuration from Tekma MCP Settings."""
import json
from urllib.parse import urlsplit, parse_qsl

import frappe

MCP_PATH = "/api/method/tekma_mcp.api.mcp"
OAUTH_PREFIX = "/api/method/tekma_mcp.oauth."
ISSUER_PATH = "/tekma-mcp"
RESOURCE_METADATA = "/.well-known/oauth-protected-resource" + MCP_PATH
AUTH_METADATA = "/.well-known/oauth-authorization-server" + ISSUER_PATH
SCOPE = "tekma:read"

# Initial values only. An explicitly empty list disables all DocType exclusions.
DEFAULT_IGNORE = (
    "Tekma MCP Settings", "User", "Has Role", "Role", "User Permission", "Role Profile", "DocType",
    "DocField", "DocPerm", "Custom DocPerm", "Custom Field", "Property Setter",
    "OAuth Client", "OAuth Bearer Token", "OAuth Authorization Code",
    "OAuth Provider Settings", "OAuth Settings", "Connected App", "Token Cache",
    "Social Login Key", "LDAP Settings", "System Settings", "Server Script",
    "Client Script", "Report", "Print Format", "File", "Communication",
    "Email Account", "Email Queue", "Email Queue Recipient", "Webhook",
    "Webhook Header", "Webhook Request Log", "Integration Request", "Error Log",
    "Access Log", "Activity Log", "Version", "Deleted Document", "Prepared Report",
    "Salary Slip", "Salary Structure", "Salary Structure Assignment", "Bank Account",
    "Employee", "Payroll Entry", "Additional Salary", "Employee Bank Account",
    "OAuth Client Role", "User Social Login", "Notification Log", "Comment",
    "DocShare", "Workflow Action", "Data Export", "Data Import", "Scheduled Job Log",
    "Email Domain", "SMS Settings", "Notification", "Custom HTML Block",
)

class Refused(Exception):
    """Safe, client-facing error."""

def validate_origin(value):
    return valid_callback(value) and urlsplit(value).path == "" and "?" not in value

def valid_callback(uri):
    if (not isinstance(uri, str) or not uri.startswith("https://") or len(uri) > 1024
            or any(c.isspace() or ord(c) < 32 or c in "*#\\<>" for c in uri)):
        return False
    try:
        p = urlsplit(uri)
        _ = p.port
        return bool(p.hostname) and "@" not in p.netloc and not any(
            k in {"code", "error", "iss", "state"} for k, _ in parse_qsl(p.query, keep_blank_values=True))
    except ValueError:
        return False

def settings():
    # This is configuration only. Business data always uses the OAuth user.
    cached = getattr(frappe.local, "tekma_mcp_config", None)
    if cached is not None:
        return cached
    doc = frappe.get_single("Tekma MCP Settings")
    def lines(text):
        return [v.strip() for v in (text or "").splitlines() if v.strip()]
    data = dict(enabled=doc.enabled in (1, "1"), base_url=doc.base_url,
                allowed_redirect_uris=lines(doc.callbacks),
                allow_dynamic_registration=doc.allow_dynamic_registration in (1, "1"),
                cimd_urls=lines(doc.get("cimd_urls")),
                root_discovery=doc.get("root_discovery") in (1, "1"),
                allow_client_secret=doc.get("allow_client_secret") in (1, "1"),
                privacy_verified=doc.privacy_verified in (1, "1"),
                clients=json.loads(doc.clients_json or "{}"),
                ignore_doctypes=lines(doc.ignore_doctypes) if doc.ignore_doctypes is not None else list(DEFAULT_IGNORE))
    frappe.local.tekma_mcp_config = data
    return data

def enabled():
    # Not enabled by default. Do not interpret "0" or "false" as truthy.
    return settings().get("enabled") is True and settings().get("privacy_verified") is True

def bounded(name, default, low, high):
    value = settings().get(name, default)
    if type(value) is not int:
        return default
    return max(low, min(high, value))

def base_url():
    """Never derive security identifiers from an attacker-controlled Host header."""
    value = settings().get("base_url")
    if not isinstance(value, str):
        raise Refused("Configure the canonical HTTPS base_url.")
    if not validate_origin(value.rstrip("/")):
        raise Refused("Invalid HTTPS origin.")
    p = urlsplit(value)
    if (p.scheme != "https" or not p.hostname or p.username or p.password
            or p.path not in ("", "/") or p.query or p.fragment):
        raise Refused("base_url must be a canonical HTTPS origin.")
    return value.rstrip("/")

def resource():
    return base_url() + MCP_PATH

def issuer():
    return base_url() + ISSUER_PATH

def access_allowed(user):
    if not enabled() or not isinstance(user, str) or user in ("Guest", ""):
        return False
    row = frappe.db.get_value("User", user, ["enabled", "user_type"], as_dict=True)
    return bool(row and row.enabled in (1, "1") and row.user_type == "System User")

def mapping(name):
    value = settings().get(name)
    return value if isinstance(value, dict) else {}

def public_doctype(doctype):
    ignored = settings().get("ignore_doctypes", list(DEFAULT_IGNORE))
    if not isinstance(ignored, list) or not all(isinstance(x, str) and x.strip() for x in ignored):
        raise Refused("Invalid Ignore DocTypes configuration.")
    return bool(isinstance(doctype, str) and doctype.strip()
                and all(doctype.strip().casefold() != x.strip().casefold() for x in ignored))

def origins():
    value = settings().get("allowed_origins", [])
    return set(value) if isinstance(value, list) and all(isinstance(x, str) for x in value) else set()
