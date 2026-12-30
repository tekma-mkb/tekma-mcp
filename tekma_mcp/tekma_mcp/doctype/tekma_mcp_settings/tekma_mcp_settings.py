import json
import frappe
from frappe.model.document import Document
from tekma_mcp.cimd import valid_url
from tekma_mcp.config import validate_origin, valid_callback

class TekmaMCPSettings(Document):
    def validate(self):
        if "System Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
            frappe.throw("System Manager required", frappe.PermissionError)
        if self.base_url:
            self.base_url = self.base_url.strip().rstrip("/")
            if not validate_origin(self.base_url):
                frappe.throw("Base URL harus berupa origin HTTPS tanpa path.")
        callbacks = [v.strip() for v in (self.callbacks or "").splitlines() if v.strip()]
        if any(not valid_callback(v) for v in callbacks):
            frappe.throw("Callback harus URL HTTPS persis, tanpa wildcard atau fragment.")
        self.callbacks = "\n".join(dict.fromkeys(callbacks))
        urls = [v.strip() for v in (self.get("cimd_urls") or "").splitlines() if v.strip()]
        if any(not valid_url(v) for v in urls):
            frappe.throw("CIMD membutuhkan URL metadata HTTPS persis tanpa query.")
        self.cimd_urls = "\n".join(dict.fromkeys(urls))
        names = {}
        for line in (self.ignore_doctypes or "").splitlines():
            if line.strip():
                names.setdefault(line.strip().casefold(), line.strip())
        self.ignore_doctypes = "\n".join(names.values())
        if self.enabled and not (self.base_url and callbacks and self.privacy_verified):
            frappe.throw("Lengkapi URL, callback dan verifikasi privasi sebelum mengaktifkan MCP.")
        try:
            clients = json.loads(self.clients_json or "{}")
        except ValueError:
            frappe.throw("JSON tidak valid pada Static public clients.")
        if not isinstance(clients, dict):
            frappe.throw("Konfigurasi harus objek JSON.")
        if any(not isinstance(v, list) or not v or any(uri not in callbacks for uri in v)
               for v in clients.values()):
            frappe.throw("Semua callback client statis harus terdaftar.")
        if self.enabled and not self.allow_dynamic_registration and not clients and not urls:
            frappe.throw("Daftarkan client statis atau aktifkan registrasi dinamis.")
