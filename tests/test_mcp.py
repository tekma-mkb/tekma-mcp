"""Isolated tests. No bench, database, Redis or remote calls are required."""
import base64
import hashlib
import json
import sys
import types
import unittest
from contextlib import contextmanager
from unittest.mock import patch

# Frappe and Werkzeug are external bench dependencies. Stub only for isolated
# tests; live integration uses the actual libraries.
class Attr(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__

frappe = types.ModuleType("frappe")
frappe.conf = Attr()
frappe.local = Attr()
frappe.session = Attr(user="reader@example.invalid", sid="sid")
frappe.flags = Attr()
frappe.form_dict = Attr()
for error in ("AuthenticationError", "PermissionError", "DoesNotExistError"):
    setattr(frappe, error, type(error, (Exception,), {}))
frappe.whitelist = lambda **kwargs: lambda fn: fn
frappe.set_user = lambda user: frappe.session.update(user=user)
frappe.__version__ = "15.test"
sys.modules["frappe"] = frappe
try:
    from werkzeug.wrappers import Response
except ImportError:
    werkzeug = types.ModuleType("werkzeug")
    wrappers = types.ModuleType("werkzeug.wrappers")
    exceptions = types.ModuleType("werkzeug.exceptions")
    class Response:
        def __init__(self, body="", status=200, headers=None, content_type=None):
            self.body, self.status_code, self.headers = body, status, dict(headers or {})
            self.content_type = content_type
        def get_data(self, as_text=False):
            return self.body if as_text else self.body.encode()
    class HTTPException(Exception):
        def __init__(self, response=None):
            self.response = response
    wrappers.Response, exceptions.HTTPException = Response, HTTPException
    sys.modules.update({"werkzeug": werkzeug, "werkzeug.wrappers": wrappers,
                        "werkzeug.exceptions": exceptions})

from tekma_mcp import api, config as cfg, oauth, readonly, store, tools

def unpack(reply):
    return json.loads(reply.get_data(as_text=True))

class FakeDB:
    def __init__(self):
        self.calls = []
        self.user_enabled = 1
    def get_value(self, dt, user, fields, as_dict=False):
        return Attr(enabled=self.user_enabled, user_type="System User")
    def rollback(self):
        self.calls.append(("rollback",))
    def begin(self, *, read_only):
        self.calls.append(("begin", read_only))
    def sql(self, sql, args=None):
        self.calls.append((sql, args))
        return [(0,)]

class Tests(unittest.TestCase):
    def setUp(self):
        frappe.conf.clear()
        frappe.conf[cfg.KEY] = {"enabled": True, "configuration_source": "site", "privacy_verified": True, "base_url": "https://erp.example.invalid",
                                "allowed_redirect_uris": ["https://client.example.invalid/cb"],
                                "clients": {"test": ["https://client.example.invalid/cb"]}}
        frappe.get_roles = lambda user=None: ["Reader"]
        frappe.db = FakeDB()
        frappe.flags.clear()
        frappe.local.clear()
        frappe.session.update(user="reader@example.invalid", sid="sid")
        frappe.form_dict.clear()

    def test_configuration_fails_closed(self):
        self.assertTrue(cfg.access_allowed(frappe.session.user))
        frappe.conf[cfg.KEY]["enabled"] = "true"
        self.assertFalse(cfg.access_allowed(frappe.session.user))

    def test_all_system_roles(self):
        for roles in ([], ["Reader"], ["System Manager"]):
            frappe.get_roles = lambda user=None: roles
            self.assertTrue(cfg.access_allowed(frappe.session.user))
        self.assertTrue(cfg.access_allowed("Administrator"))
        self.assertFalse(cfg.access_allowed("Guest"))
        with patch.object(frappe.db, "get_value", return_value=Attr(enabled=1,user_type="Website User")):
            self.assertFalse(cfg.access_allowed(frappe.session.user))
        frappe.db.user_enabled = 0
        self.assertFalse(cfg.access_allowed(frappe.session.user))

    def test_fixed_registry_contains_only_read_operations(self):
        expected = {"site_info", "list_reports", "run_report", "list_doctypes", "describe_doctype",
                    "search_documents", "get_document", "count_documents", "aggregate"}
        self.assertEqual(set(tools.TOOLS), expected)
        self.assertTrue(all(x["annotations"]["readOnlyHint"] is True for x in tools.definitions()))
        for name in ("create_document", "update_document", "submit_document", "cancel_document", "delete_document", "run_action", "email_report", "attach_file"):
            with self.assertRaises(cfg.Refused):
                tools.dispatch(name, {})

    def test_unexpected_tool_argument(self):
        with self.assertRaises(cfg.Refused):
            tools.dispatch("site_info", {"method": "frappe.client.insert"})

    def test_field_and_sql_validation(self):
        fields = {"name": "Data", "grand_total": "Currency"}
        self.assertEqual(tools._filters(fields, {"grand_total": [">", 100]}), [["grand_total", ">", 100]])
        for args in ([["name", "=", {"sql": "bad"}]], [["secret", "=", "bad"]],
                     [["name", "raw sql", "bad"]], [["Other DocType", "name", "=", "bad"]]):
            with self.assertRaises(cfg.Refused):
                tools._filters(fields, args)
        with self.assertRaises(cfg.Refused):
            tools._order(fields, "name asc, grand_total desc")

    def test_blocked_doc_types(self):
        frappe.conf[cfg.KEY]["doctypes"] = {"User": ["name"]}
        with self.assertRaises(cfg.Refused):
            tools.describe_doctype("User")

    def test_desk_ignore_removal_persists(self):
        frappe.conf.clear()
        model = types.ModuleType("frappe.model.document")
        model.Document = Attr
        with patch.dict(sys.modules, {"frappe.model.document": model}), patch.object(frappe, "get_roles", return_value=["System Manager"]):
            from tekma_mcp.tekma_mcp.doctype.tekma_mcp_settings.tekma_mcp_settings import TekmaMCPSettings
            doc = TekmaMCPSettings(enabled=0)
            with patch.object(frappe, "get_single", return_value=doc, create=True):
                for value, expected in [("User\nEmployee", ["User", "Employee"]), (" User\nuser ", ["User"]), ("", [])]:
                    doc.ignore_doctypes = value
                    doc.validate()
                    doc.validate()
                    frappe.local.clear()
                    self.assertEqual(cfg.settings()["ignore_doctypes"], expected)
                    for dt in ("Employee", "User"):
                        self.assertEqual(cfg.public_doctype(dt), dt not in expected)

    def test_removed_default_still_requires_read(self):
        frappe.conf[cfg.KEY]["ignore_doctypes"] = ["User"]
        self.assertFalse(cfg.public_doctype("User"))
        meta = Attr(name="Employee")
        with patch.object(frappe, "get_meta", return_value=meta, create=True), patch.object(frappe, "has_permission", return_value=False, create=True) as perm:
            with self.assertRaises(cfg.Refused):
                tools._doc_meta("Employee")
            perm.assert_called_once_with("Employee", "read")
            perm.return_value = True
            self.assertIs(tools._doc_meta("Employee"), meta)

    def test_record_permission_before_output(self):
        frappe.has_permission = lambda dt, ptype, doc=None: doc != "private"
        meta = Attr(name="Sales Invoice")
        rows = [{"name": "public", "grand_total": 1}, {"name": "private", "grand_total": 900}]
        self.assertEqual(tools._authorized(meta, rows, ["name", "grand_total"]), [rows[0]])
        with self.assertRaises(cfg.Refused):
            tools._authorized(meta, [{"name": "public"}], ["name", "grand_total"])

    def test_scan_refuses_partial_total(self):
        frappe.conf[cfg.KEY]["max_scan_rows"] = 1
        with patch.object(tools, "_read_rows", return_value=[{"name": "a"}, {"name": "b"}]):
            with self.assertRaises(cfg.Refused):
                tools._scan(Attr(name="Sales Invoice"), ["name"], [])

    def test_aggregate_exact_decimal_and_count(self):
        fake = [{"name": "a", "total": "0.1"}, {"name": "b", "total": "0.2"}]
        with patch.object(tools, "_doc_meta", return_value=Attr(name="Sales Invoice")), \
             patch.object(tools, "_fields", return_value={"name": "Data", "total": "Currency"}), \
             patch.object(tools, "_scan", return_value=fake), \
             patch.object(tools, "_basis", return_value={}):
            res = tools.aggregate("Sales Invoice", [{"function": "sum", "field": "total"}, {"function": "count"}])
        self.assertEqual(res["rows"], [{"sum_total": "0.3", "count_name": 2}])
        self.assertEqual(res["matched_records"], 2)

    def test_transaction_rollback_on_success(self):
        with readonly.transaction():
            self.assertTrue(frappe.flags.read_only)
        self.assertIn(("SET SESSION TRANSACTION READ ONLY", None), frappe.db.calls)
        self.assertIn(("begin", True), frappe.db.calls)
        self.assertEqual(frappe.db.calls.count(("rollback",)), 2)
        self.assertIn(("SET SESSION TRANSACTION READ WRITE", None), frappe.db.calls)
        self.assertFalse(frappe.flags.read_only)

    def test_transaction_rollback_on_error(self):
        with self.assertRaises(ValueError):
            with readonly.transaction():
                raise ValueError("test")
        self.assertFalse(frappe.flags.read_only)
        self.assertEqual(frappe.db.calls.count(("rollback",)), 2)

    def test_unsupported_database_fails_closed(self):
        frappe.conf["db_type"] = "postgres"
        with self.assertRaises(cfg.Refused):
            with readonly.transaction():
                self.fail("must not execute")

    def test_pkce(self):
        verifier = "A" * 43
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertTrue(oauth._pkce(verifier, challenge))
        self.assertFalse(oauth._pkce("B" * 43, challenge))
        self.assertFalse(oauth._pkce("short", challenge))

    def test_redirect_allowlist_and_resource(self):
        self.assertTrue(oauth._redirect_allowed("https://client.example.invalid/cb"))
        self.assertFalse(oauth._redirect_allowed("https://client.example.invalid/other"))
        self.assertFalse(oauth._redirect_allowed("http://client.example.invalid/cb"))
        self.assertFalse(oauth._resource_ok("https://other.example.invalid"))
        self.assertTrue(oauth._resource_ok(cfg.resource()))

    def test_scoped_token_cannot_authenticate_rest_or_cmd(self):
        req = Attr(headers={"Authorization": "Bearer tmcp_at_sample"}, path="/api/resource/User",
                   method="POST", args={}, is_json=True)
        frappe.local.request = req
        with self.assertRaises(frappe.AuthenticationError):
            oauth.authenticate()
        req.path = cfg.MCP_PATH
        frappe.form_dict["cmd"] = "frappe.client.insert"
        with self.assertRaises(frappe.AuthenticationError):
            oauth.authenticate()

    def test_scoped_token_correct_resource_only(self):
        frappe.local.request = Attr(headers={"Authorization": "Bearer tmcp_at_sample"}, path=cfg.MCP_PATH,
                                  method="POST", args={}, is_json=True)
        entry = {"redirect_uri": "https://client.example.invalid/cb", "resource": cfg.resource(), "scope": cfg.SCOPE, "user": "reader@example.invalid", "client_id": "test"}
        with patch.object(store, "get", return_value={**entry, "resource": "https://other.example.invalid"}):
            with self.assertRaises(frappe.AuthenticationError):
                oauth.authenticate()
        with patch.object(store, "get", return_value=entry):
            oauth.authenticate()
        self.assertEqual(frappe.local.tekma_mcp_authenticated_user, "reader@example.invalid")

    def test_code_exchange_and_replay_refusal(self):
        verifier = "A" * 43
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        data = {"client_id": "test", "grant_type": "authorization_code", "code": "test-code",
                "code_verifier": verifier, "redirect_uri": "https://client.example.invalid/cb",
                "resource": cfg.resource()}
        entry = {"client_id": "test", "user": frappe.session.user, "resource": cfg.resource(),
                 "redirect_uri": data["redirect_uri"], "challenge": challenge}
        states = {("code", "test-code"): entry}
        frappe.request = Attr(headers={})
        def put(kind, identifier, payload, ttl):
            states[(kind, identifier)] = payload
        def get(kind, identifier):
            return states.get((kind, identifier))
        def consume(kind, identifier):
            return states.pop((kind, identifier), None)
        with patch.object(oauth, "_request_form", return_value=data), \
             patch.object(store, "rate_limit", return_value=True), \
             patch.object(store, "put", side_effect=put), \
             patch.object(store, "get", side_effect=get), \
             patch.object(store, "consume", side_effect=consume):
            original = data["code_verifier"]
            data["code_verifier"] = "B" * 43
            self.assertEqual(unpack(oauth.token())["error"], "invalid_grant")
            self.assertIn(("code", "test-code"), states)
            data["code_verifier"] = original
            token = unpack(oauth.token())
            self.assertTrue(token["access_token"].startswith(oauth.ACCESS_PREFIX))
            self.assertEqual(unpack(oauth.token())["error"], "invalid_grant")
            refresh = token["refresh_token"]
            data.clear()
            data.update(client_id="test", grant_type="refresh_token", refresh_token=refresh)
            new = unpack(oauth.token())
            self.assertNotEqual(refresh, new["refresh_token"])
            self.assertEqual(unpack(oauth.token())["error"], "invalid_grant")

    def test_privacy_gate(self):
        for v in (None, False, "true", 1):
            frappe.conf[cfg.KEY]["privacy_verified"] = v
            self.assertFalse(cfg.access_allowed(frappe.session.user))

    def test_desk_settings(self):
        frappe.conf.clear()
        doc = Attr(enabled="1", privacy_verified="0",
                   callbacks="https://client.example.invalid/cb", base_url="https://erp.example.invalid",
                   allow_dynamic_registration="0")
        with patch.object(frappe, "get_single", return_value=doc, create=True):
            self.assertFalse(cfg.enabled())
            frappe.local.clear()
            doc.privacy_verified = 1
            self.assertTrue(cfg.access_allowed(frappe.session.user))
            self.assertFalse(cfg.settings()["allow_dynamic_registration"])
            self.assertEqual(cfg.settings()["ignore_doctypes"], list(cfg.DEFAULT_IGNORE))

    def test_callback_validation(self):
        for url in ["http://foo.test", "https://*.example.com/cb", "https://user@host/cb",
                    "https://host/cb#section", "https://host/cb?code=x", "https://host:bad"]:
            self.assertFalse(cfg.valid_callback(url))
        self.assertTrue(cfg.valid_callback("https://chatgpt.com/connector/oauth/abc"))

    def test_active_token_revocation_and_user_binding(self):
        frappe.local.request = Attr(headers={"Authorization":"Bearer tmcp_at_test"}, path=cfg.MCP_PATH,
                                   method="POST", args={}, is_json=True)
        entry = dict(resource=cfg.resource(),scope=cfg.SCOPE,user="other@example.invalid",
                     client_id="test",redirect_uri="https://client.example.invalid/cb")
        with patch.object(store, "get", return_value=entry):
            oauth.authenticate()
            self.assertEqual(frappe.session.user, entry["user"])
            frappe.db.user_enabled = 0
            with self.assertRaises(frappe.AuthenticationError):
                oauth.authenticate()
            frappe.db.user_enabled = 1
            frappe.conf[cfg.KEY]["allowed_redirect_uris"] = []
            with self.assertRaises(frappe.AuthenticationError):
                oauth.authenticate()

    def test_report_user_and_projection(self):
        user = frappe.session.user
        r = Attr(name="Ledger", ref_doctype="GL Entry", disabled=0, prepared_report=0,
                 report_type="Script Report", is_permitted=lambda: True)
        from unittest.mock import Mock
        qr = Mock()
        qr.get_report_doc.return_value = r
        qr.get_column_as_dict.side_effect = lambda c: c
        qr.generate_report_result.return_value = {"columns":[{"fieldname":"debit"},{"fieldname":"private","hidden":1},{"fieldname":"api_secret"},{"fieldname":"employee","fieldtype":"Link","options":"Employee"}],
                                                 "result":[{"debit":55,"private":"secret"}]}
        desk = types.ModuleType("frappe.desk")
        desk.query_report = qr
        with patch.dict(sys.modules, {"frappe.desk":desk}), patch.object(frappe,"get_doc",return_value=r,create=True), patch.object(tools,"_basis",return_value={}), patch.object(frappe,"has_permission",return_value=True,create=True) as perm:
            res = tools.run_report("Ledger", {"company":"A"})
            qr.generate_report_result.assert_called_once_with(r, filters={"company":"A"}, user=user)
            self.assertEqual(res["rows"], [{"debit":55}])
            with self.assertRaises(cfg.Refused):
                tools.run_report("Ledger", {"user":"Administrator"})
            perm.return_value = False
            with self.assertRaises(cfg.Refused):
                tools.run_report("Ledger")
            self.assertEqual(qr.generate_report_result.call_count,1)

    def test_no_persistent_memory_instructions(self):
        self.assertIn("persistent memory", api.INSTRUCTIONS)
        self.assertIn("training", api.INSTRUCTIONS)
        result = api._call(1, {"name":"site_info"}, frappe.session.user)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(unpack(result)["result"]["_meta"]["id.tekma/privacy"],
                         {"memory":False,"training":False})

    def test_initialize_and_tools_list(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        self.assertEqual(unpack(api._dispatch(msg, frappe.session.user))["result"]["protocolVersion"], "2025-06-18")
        msg.update(method="tools/list", params={})
        list_result = unpack(api._dispatch(msg, frappe.session.user))["result"]["tools"]
        self.assertEqual(len(list_result), 9)
        self.assertTrue(all(x["annotations"]["readOnlyHint"] for x in list_result))

    def test_rpc_cannot_execute_unauthorized_method(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "run_action", "arguments": {}}}
        error = unpack(api._dispatch(msg, frappe.session.user))["error"]
        self.assertEqual(error["code"], -32602)
        self.assertIn("forbidden", error["message"])

    def test_ignore_and_permissions(self):
        frappe.conf[cfg.KEY]["ignore_doctypes"] = ["  sales invoice "]
        r = Attr(name="Revenue", ref_doctype="Sales Invoice", report_type="Query Report", is_permitted=lambda: True)
        with patch.object(frappe,"get_doc",return_value=r,create=True), patch.object(frappe,"get_all",return_value=["Revenue"],create=True), patch.object(frappe,"has_permission",return_value=True,create=True):
            self.assertEqual(tools.list_reports()["reports"], [])
            with self.assertRaises(cfg.Refused):
                tools.run_report("Revenue")
            with self.assertRaises(cfg.Refused):
                tools.describe_doctype("Sales Invoice")
            frappe.conf[cfg.KEY]["ignore_doctypes"] = []
            self.assertEqual(len(tools.list_reports()["reports"]),1)
            r.is_permitted = lambda: False
            self.assertEqual(tools.list_reports()["reports"], [])
            with self.assertRaises(cfg.Refused):
                tools.run_report("Revenue")
            self.assertTrue(cfg.public_doctype("User"))

    def test_catalog_and_fields(self):
        meta = Attr(name="Item", module="Stock", get_permlevel_access=lambda mode:[0])
        meta.fields = [Attr(fieldname="title", fieldtype="Data"), Attr(fieldname="cost",fieldtype="Currency",permlevel=1),
                       Attr(fieldname="api_key",fieldtype="Data"), Attr(fieldname="hr",fieldtype="Link",options="Employee"),
                       Attr(fieldname="note",fieldtype="Data",hidden=1)]
        meta.get_field = lambda name: next(f for f in meta.fields if f.fieldname == name)
        with patch.object(frappe,"get_all",return_value=[Attr(name="User"),meta],create=True), patch.object(frappe,"get_meta",return_value=meta,create=True), patch.object(frappe,"has_permission",return_value=True,create=True) as perm:
            self.assertEqual(tools.list_doctypes()["doctypes"], [{"doctype":"Item","module":"Stock"}])
            self.assertEqual([f["fieldname"] for f in tools.describe_doctype("Item")["fields"]],["name","docstatus","creation","modified","title"])
            perm.return_value = False
            self.assertFalse(tools.list_doctypes()["doctypes"])
            with self.assertRaises(cfg.Refused):
                tools.get_document("Item","A")

    def test_rpc_notification_never_executes_tool(self):
        msg = {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "site_info"}}
        with patch.object(api, "_call") as call:
            self.assertEqual(api._dispatch(msg, frappe.session.user).status_code, 202)
            call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
