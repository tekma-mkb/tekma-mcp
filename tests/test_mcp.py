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
        self.settings = {"enabled": True, "privacy_verified": True, "base_url": "https://erp.example.invalid",
                                "allowed_redirect_uris": ["https://client.example.invalid/cb"],
                                "clients": {"test": ["https://client.example.invalid/cb"]}}
        frappe.get_roles = lambda user=None: ["Reader"]
        frappe.db = FakeDB()
        frappe.flags.clear()
        frappe.local.clear()
        frappe.local.tekma_mcp_config = self.settings
        frappe.session.update(user="reader@example.invalid", sid="sid")
        frappe.form_dict.clear()

    def test_configuration_fails_closed(self):
        self.assertTrue(cfg.access_allowed(frappe.session.user))
        self.settings["enabled"] = "true"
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
        expected = {"sales_dashboard", "site_info", "list_reports", "run_report", "list_doctypes", "describe_doctype",
                    "search_documents", "get_document", "count_documents", "aggregate"}
        from tekma_mcp import read_tools
        expected.update({"compare_periods","global_search","match_masters","customer_360","overdue_purchase_orders",
                         "support_queue","crm_pipeline","hr_overview","find_users", *read_tools.REPORTS})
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
        self.settings["doctypes"] = {"User": ["name"]}
        with self.assertRaises(cfg.Refused):
            tools.describe_doctype("User")

    def test_desk_ignore_removal_persists(self):
        frappe.local.clear()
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
        self.settings["ignore_doctypes"] = ["User"]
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
        self.settings["max_scan_rows"] = 1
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

    def test_discovery_defaults_public_and_opt_in_alias(self):
        conf = self.settings
        self.assertIn("registration_endpoint", oauth.authorization_metadata())
        self.assertTrue(oauth.authorization_metadata()["client_id_metadata_document_supported"])
        self.assertEqual(unpack(oauth.protected_resource())["resource"], cfg.resource())
        conf["allow_dynamic_registration"] = False
        self.assertNotIn("registration_endpoint", unpack(oauth.authorization_server()))
        conf["root_discovery"] = True
        frappe.local.request = Attr(method="GET", path="/.well-known/oauth-authorization-server")
        with self.assertRaises(oauth._Discovery) as exc:
            oauth.discovery()
        self.assertEqual(unpack(exc.exception.response)["issuer"], cfg.issuer())
        conf["root_discovery"] = False
        oauth.discovery()
        conf["privacy_verified"] = False
        self.assertEqual(oauth.authorization_server().status_code,200)

    def test_discovery_public_while_access_remains_disabled(self):
        self.settings.update(enabled=False, privacy_verified=False, allow_dynamic_registration=True)
        self.assertEqual(unpack(oauth.authorization_server())["registration_endpoint"],
                         cfg.base_url() + cfg.OAUTH_PREFIX + "register")
        self.assertEqual(oauth.register().status_code, 403)
        self.assertFalse(cfg.access_allowed(frappe.session.user))
        for path in (cfg.AUTH_METADATA, cfg.RESOURCE_METADATA):
            frappe.local.request = Attr(method="GET", path=path)
            with self.assertRaises(oauth._Discovery) as exc:
                oauth.discovery()
            self.assertEqual(exc.exception.response.status_code, 200)
        diagnostic = unpack(oauth.status())
        self.assertFalse(diagnostic["ready"])
        self.assertTrue(diagnostic["dcr"]["advertised"])
        self.assertFalse(diagnostic["dcr"]["available"])
        self.assertNotIn("client.example.invalid", json.dumps(diagnostic))

    def test_root_discovery_aliases_preserve_issuer_and_are_opt_in(self):
        self.settings.update(enabled=False, privacy_verified=False)
        for root, key, expected in (
            ("/.well-known/oauth-authorization-server", "issuer", cfg.issuer()),
            ("/.well-known/oauth-protected-resource", "resource", cfg.resource()),
        ):
            frappe.local.request = Attr(method="GET", path=root)
            self.settings["root_discovery"] = False
            self.assertIsNone(oauth.discovery())
            self.settings["root_discovery"] = True
            with self.assertRaises(oauth._Discovery) as exc:
                oauth.discovery()
            self.assertEqual(unpack(exc.exception.response)[key], expected)
            self.assertEqual(exc.exception.response.headers["Cache-Control"], "no-store")
            frappe.local.request.method = "POST"
            self.assertIsNone(oauth.discovery())

    def test_status_reasons_and_invalid_origin(self):
        self.assertTrue(unpack(oauth.status())["ready"])
        self.settings.update(allow_dynamic_registration=False, clients={}, allowed_redirect_uris=[])
        diagnostic = unpack(oauth.status())
        failed = {c["name"] for c in diagnostic["checks"] if not c["ok"]}
        self.assertEqual(failed, {"callbacks"})
        self.assertNotIn("registration_endpoint", unpack(oauth.authorization_server()))
        self.settings["base_url"] = "http://invalid.test"
        self.assertEqual(oauth.authorization_server().status_code, 503)
        self.assertEqual(oauth.status().status_code, 503)

    def test_cimd_automatic_signed_in_and_validated(self):
        from tekma_mcp import cimd
        cid = "https://client.example.invalid/metadata.json"
        uri = "https://client.example.invalid/cb"
        self.assertNotIn("cimd_urls", self.settings)
        self.assertTrue(oauth.authorization_metadata()["client_id_metadata_document_supported"])
        form = {"client_id":cid,"redirect_uri":uri,"response_type":"code","state":"state",
                "code_challenge_method":"S256","code_challenge":"A"*43}
        metadata = {"client_id":cid,"redirect_uris":[uri,"https://unapproved.example/cb"]}
        with patch.object(cimd,"fetch",return_value=metadata) as fetch, patch.object(store,"replace") as replace:
            frappe.session.user = "Guest"
            self.assertEqual(oauth._authorize_args(form)["client_id"],cid)
            fetch.assert_not_called()
            frappe.session.user = "reader@example.invalid"
            oauth._authorize_args(form)
            replace.assert_called_once_with("cimd",cid,{"redirect_uris":[uri],"auth_method":"none"},oauth.CLIENT_TTL)
            with patch.object(store,"get",return_value={"redirect_uris":[uri],"auth_method":"none"}):
                self.assertTrue(oauth._client(cid))
                self.assertIsNone(oauth._client("http://client.example.invalid/metadata.json"))
            metadata["token_endpoint_auth_method"] = "private_key_jwt"
            with self.assertRaises(cfg.Refused):
                oauth._authorize_args(form)
            metadata["token_endpoint_auth_methods_supported"] = ["none", "private_key_jwt"]
            self.assertEqual(oauth._authorize_args(form)["client_id"], cid)
            metadata["token_endpoint_auth_methods_supported"] = ["private_key_jwt"]
            with self.assertRaises(cfg.Refused):
                oauth._authorize_args(form)
        with patch.object(cimd.socket,"getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",443))]), patch.object(cimd.socket,"socket") as sock:
            with self.assertRaises(cfg.Refused):
                cimd.fetch(cid)
            sock.assert_not_called()

    def test_secret_post_registration_and_auth(self):
        conf = self.settings
        conf["allow_client_secret"] = True
        uri = "https://client.example.invalid/cb"
        payload = {"token_endpoint_auth_method":"client_secret_post","redirect_uris":[uri]}
        frappe.request = Attr(is_json=True,args={},headers={},get_data=lambda:b"{}",get_json=lambda **kw:payload)
        with patch.object(store,"rate_limit",return_value=True), patch.object(store,"put") as put:
            result=unpack(oauth.register())
            self.assertIn("client_secret",result)
            client=put.call_args.args[2]
            self.assertNotIn(result["client_secret"],str(client))
            self.assertTrue(oauth._client_auth(client,{"client_secret":result["client_secret"]}))
            self.assertFalse(oauth._client_auth(client,{}))
            self.assertFalse(oauth._client_auth(client,{"client_secret":"wrong"}))
            conf["allow_client_secret"] = False
            self.assertFalse(oauth._client_auth(client,{"client_secret":result["client_secret"]}))
            self.assertEqual(unpack(oauth.register())["error"],"invalid_client_metadata")

    def test_read_shortcuts_reuse_guards(self):
        from tekma_mcp import read_tools
        for name,(report,_) in read_tools.REPORTS.items():
            with patch.object(tools,"run_report",return_value={"rows":[]}) as run:
                tools.dispatch(name,{"filters":{"company":"A"},"limit":10})
                run.assert_called_once_with(report,{"company":"A"},10,None)
        self.settings["ignore_doctypes"]=["User","Employee"]
        with self.assertRaises(cfg.Refused):
            tools.dispatch("find_users",{"text":"test"})
        with self.assertRaises(cfg.Refused):
            tools.dispatch("global_search",{"doctype":"Employee","text":"test"})
        with self.assertRaises(cfg.Refused):
            tools.dispatch("global_search",{"doctype":"Customer","text":"%"})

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
            self.settings["privacy_verified"] = v
            self.assertFalse(cfg.access_allowed(frappe.session.user))

    def test_desk_settings(self):
        frappe.local.clear()
        frappe.conf.clear()
        frappe.conf["tekma_mcp"] = {"configuration_source": "site", "enabled": True,
                                     "privacy_verified": True, "max_scan_rows": 1}
        doc = Attr(enabled="1", privacy_verified="0",
                   callbacks="https://client.example.invalid/cb", base_url="https://erp.example.invalid",
                   allow_dynamic_registration="0")
        with patch.object(frappe, "get_single", return_value=doc, create=True):
            self.assertFalse(cfg.enabled())
            self.assertNotIn("max_scan_rows", cfg.settings())
            self.assertNotIn("configuration_source", cfg.settings())
            frappe.local.clear()
            doc.privacy_verified = 1
            self.assertTrue(cfg.access_allowed(frappe.session.user))
            self.assertFalse(cfg.settings()["allow_dynamic_registration"])
            self.assertEqual(cfg.settings()["ignore_doctypes"], list(cfg.DEFAULT_IGNORE))

    def test_consent_csp_allows_only_validated_callback_origin(self):
        sessions = types.ModuleType("frappe.sessions")
        sessions.get_csrf_token = lambda: "test-csrf"
        frappe.request = Attr(method="GET", headers={})
        uri = "https://client.example.invalid/cb"
        form = {"client_id": "test", "redirect_uri": uri, "response_type": "code",
                "code_challenge_method": "S256", "code_challenge": "A" * 43, "state": "test"}
        with patch.dict(sys.modules, {"frappe.sessions": sessions}), \
             patch.object(oauth, "_request_form", return_value=form), \
             patch.object(store, "rate_limit", return_value=True), \
             patch.object(store, "put") as put:
            reply = oauth.authorize()
            self.assertEqual(reply.status_code, 200)
            policy = reply.headers["Content-Security-Policy"]
            self.assertIn("form-action 'self' https://client.example.invalid;", policy)
            self.assertIn("frame-ancestors 'none'", policy)
            self.assertNotIn("*", policy)
            self.assertIn('name="csrf_token"', reply.get_data(as_text=True))
            put.assert_called_once()
            put.reset_mock()
            form["redirect_uri"] = "https://unapproved.example/callback"
            self.assertEqual(oauth.authorize().status_code, 400)
            put.assert_not_called()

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
            self.settings["allowed_redirect_uris"] = []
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

    def test_dashboard_resource_and_registry(self):
        from tekma_mcp import dashboard as dash
        def rpc(method, params):
            return unpack(api._dispatch({"jsonrpc":"2.0", "id":7, "method":method, "params":params}, frappe.session.user))
        self.assertIn("resources",rpc("initialize",{})["result"]["capabilities"])
        resources = rpc("resources/list",{})["result"]["resources"]
        self.assertEqual(resources, [dash.RESOURCE])
        body = rpc("resources/read", {"uri":dash.URI})["result"]["contents"][0]
        self.assertEqual(body["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("ui/initialize", body["text"])
        from pathlib import Path
        import re
        logo = Path("tekma_mcp/public/images/tekma-mcp.png").read_bytes()
        self.assertEqual(base64.b64decode(re.search(r'data:image/png;base64,([^"]+)', body["text"])[1]), logo)
        info = rpc("initialize", {"protocolVersion":"2025-11-25"})["result"]["serverInfo"]
        self.assertEqual(info["icons"][0]["src"], cfg.base_url()+"/assets/tekma_mcp/images/tekma-mcp.png")
        self.assertEqual(info["icons"][0]["sizes"], ["512x512"])
        self.assertNotIn("icons", rpc("initialize",{"protocolVersion":"2025-06-18"})["result"]["serverInfo"])
        page = Path("tekma_mcp/www/tekma-mcp.html").read_text()
        self.assertEqual(page.count('class="app-icon"'),2)
        self.assertIn("Tekma MCP for ChatGPT",page)
        self.assertIn("Tekma MCP for Claude",page)
        self.assertIn('aria-disabled="true">Segera hadir',page)
        self.assertIn("error",rpc("resources/read", {"uri":"file:///etc/hosts"}))
        specs = rpc("tools/list",{})["result"]["tools"]
        spec = next(t for t in specs if t["name"] == dash.TOOL)
        self.assertEqual(spec["_meta"]["ui"]["resourceUri"], dash.URI)
        self.assertTrue(spec["annotations"]["readOnlyHint"])
        self.assertEqual(spec["_meta"]["securitySchemes"][0]["scopes"], [cfg.SCOPE])
        with self.assertRaises(cfg.Refused):
            tools.dispatch(dash.TOOL, {"user":"Administrator"})

    def test_dashboard_dates(self):
        from tekma_mcp.dashboard import period
        for pair in [("2026-02-30","2026-03-01"), ("2026-01-02","2026-01-01"), (None,"2026-01-01"), ([],{})]:
            with self.assertRaises(cfg.Refused):
                period(*pair)
        self.assertTrue(period("2026-01-01","2026-05-01")[2])

    def test_dashboard_sales_and_oauth(self):
        from tekma_mcp import dashboard as dash
        args = dict(company="T",from_date="2026-01-01",to_date="2026-01-31")
        def meta(dt):
            table = Attr(fieldtype="Table",options="Sales Team")
            link = Attr(fieldtype="Link",options="Sales Person")
            return Attr(name=dt,istable=dt=="Sales Team",get_permlevel_access=lambda *a,**kw:[0],
                        get_field=lambda field:table if field=="sales_team" else link)
        fields = dict.fromkeys(["name","customer","posting_date","base_net_total","company","docstatus","default_currency"])
        invoices = [dict(name=str(i),posting_date="2026-01-02",customer=c,base_net_total=v)
                    for i,(c,v) in enumerate([("Alpha","10.2"),("Beta","9.01"),("Alpha","-1.1"),
                                              ("Private","777"),("Alpha","0.01"),("Beta","0.50")])]
        def get_list(dt,fields,filters,**kw):
            if dt=="Company":
                return [dict(name="T",default_currency="IDR"),dict(name="U",default_currency="USD")]
            if dt=="Sales Person":
                return [dict(name="Rina"),dict(name="Sari")]
            if dt=="Sales Invoice":
                self.assertIn(["docstatus","=",1],filters)
                self.assertIn(["posting_date","between",["2026-01-01","2026-01-31"]],filters)
                self.assertIn(["company","=","T"],filters)
                return [r for r in invoices if len(filters)==3 or r["customer"]==filters[-1][-1]]
            if dt=="Customer":
                return [dict(name=c) for c in filters[0][-1] if c in ("Alpha","Beta","Private")]
            self.fail(dt)
        def get_doc(dt,name):
            self.assertEqual(dt,"Customer")
            self.assertNotEqual(name,"Private")
            return Attr(check_permission=lambda perm:self.assertEqual(perm,"read"),
                        sales_team=[Attr(sales_person="Rina"),Attr(sales_person="Sari")] if name=="Beta" else [])
        def perm(dt,ptype,doc=None):
            self.assertEqual(frappe.session.user,"reader@example.invalid")
            return doc not in ("Private","4")
        with patch.object(frappe,"get_meta",side_effect=meta,create=True), patch.object(tools,"_fields",return_value=fields), \
             patch.object(frappe,"get_list",side_effect=get_list,create=True), patch.object(frappe,"has_permission",side_effect=perm,create=True), \
             patch.object(frappe,"get_doc",side_effect=get_doc,create=True):
            run=dash.sales_dashboard
            self.assertIn("prompt",run(from_date=args["from_date"],to_date=args["to_date"]))
            full=run(**args)
            self.assertEqual((full["net"], full["invoice_count"],full["customer_count"]),("18.61",4,2))
            self.assertEqual(run(**args,customer="Beta")["net"],"9.51")
            self.assertEqual(run(**args,exclude_sales_person=["Sari"])["net"],"9.1")
            self.assertEqual(run(**args,customer="Beta",exclude_sales_person=["Rina","Sari"])["invoice_count"],0)
            for changes in (dict(company="X"),dict(customer="Private"),dict(exclude_sales_person=["Unknown"]),dict(exclude_sales_person="Rina")):
                with self.assertRaises(cfg.Refused):
                    run(**{**args,**changes})
            with patch.object(readonly,"transaction",wraps=readonly.transaction) as tx:
                response=unpack(api._call(5,{"name":"sales_dashboard","arguments":args},frappe.session.user))["result"]
                tx.assert_called_once()
                self.assertNotIn("Alpha",str(response["structuredContent"]))
                self.assertIn("Alpha",str(response["_meta"]["dashboard"]))
                self.assertNotIn("Private",str(response))
            self.settings["max_scan_rows"]=2
            with self.assertRaises(cfg.Refused):
                run(**args)
            del self.settings["max_scan_rows"]
            for dt in ("Customer","Company","Sales Invoice"):
                self.settings["ignore_doctypes"]=[dt]
                with self.assertRaises(cfg.Refused):
                    run(**args)
            for dt in ("Sales Person","Sales Team"):
                self.settings["ignore_doctypes"]=[dt]
                self.assertFalse(run(**args)["widget"]["people"])
                with self.assertRaises(cfg.Refused):
                    run(**args,exclude_sales_person=["Rina"])
            self.settings["ignore_doctypes"]=[]
            fields.pop("base_net_total")
            with self.assertRaises(cfg.Refused):
                run(**args)

    def test_initialize_and_tools_list(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        self.assertEqual(unpack(api._dispatch(msg, frappe.session.user))["result"]["protocolVersion"], "2025-06-18")
        msg.update(method="tools/list", params={})
        list_result = unpack(api._dispatch(msg, frappe.session.user))["result"]["tools"]
        self.assertEqual(len(list_result), len(tools.TOOLS))
        self.assertTrue(all(x["annotations"]["readOnlyHint"] for x in list_result))

    def test_rpc_cannot_execute_unauthorized_method(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "run_action", "arguments": {}}}
        error = unpack(api._dispatch(msg, frappe.session.user))["error"]
        self.assertEqual(error["code"], -32602)
        self.assertIn("forbidden", error["message"])

    def test_ignore_and_permissions(self):
        self.settings["ignore_doctypes"] = ["  sales invoice "]
        r = Attr(name="Revenue", ref_doctype="Sales Invoice", report_type="Query Report", is_permitted=lambda: True)
        with patch.object(frappe,"get_doc",return_value=r,create=True), patch.object(frappe,"get_all",return_value=["Revenue"],create=True), patch.object(frappe,"has_permission",return_value=True,create=True):
            self.assertEqual(tools.list_reports()["reports"], [])
            with self.assertRaises(cfg.Refused):
                tools.run_report("Revenue")
            with self.assertRaises(cfg.Refused):
                tools.describe_doctype("Sales Invoice")
            self.settings["ignore_doctypes"] = []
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
