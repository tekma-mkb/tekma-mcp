"""Read-only Sales Invoice analysis. No independent session, SQL or data cache."""
import base64
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import frappe

from .config import Refused, public_doctype

URI = "ui://tekma/sales-v1.html"
RESOURCE = {"uri": URI, "name": "Tekma Sales", "mimeType": "text/html;profile=mcp-app"}
TOOL = "sales_dashboard"
UI = {"ui": {"resourceUri": URI, "visibility": ["model", "app"]},
      "openai/outputTemplate": URI, "openai/widgetAccessible": True}


def resource():
    logo = Path(__file__).parent / "public" / "images" / "tekma-mcp.png"
    data_uri = "data:image/png;base64," + base64.b64encode(logo.read_bytes()).decode("ascii")
    html = Path(__file__).with_name("sales.html").read_text(encoding="utf-8").replace("__TEKMA_MCP_LOGO__", data_uri)
    return {**RESOURCE, "text": html,
            "_meta": {"ui": {"prefersBorder": True, "csp": {"connectDomains": [], "resourceDomains": []}},
                      "openai/widgetPrefersBorder": True}}


def period(start, end):
    if start is None and end is None:
        from frappe.utils import nowdate
        end = nowdate()
        start = end[:8] + "01"
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise Refused("Isi tanggal awal dan akhir dalam format YYYY-MM-DD.") from None
    if a.isoformat() != start or b.isoformat() != end or a > b:
        raise Refused("Periksa rentang tanggal.")
    return start, end, (b - a).days >= 62


def team_options(customer_meta):
    from .tools import _doc_meta, _scan
    if not public_doctype("Sales Team") or not public_doctype("Sales Person"):
        return []
    field = customer_meta.get_field("sales_team")
    if (not field or field.fieldtype != "Table" or field.options != "Sales Team"
            or field.hidden or field.get("is_virtual")
            or (field.permlevel or 0) not in customer_meta.get_permlevel_access("read")):
        return []
    team = frappe.get_meta("Sales Team")
    link = team.get_field("sales_person")
    if (not team.istable or not link or link.fieldtype != "Link" or link.options != "Sales Person"
            or link.hidden or link.get("is_virtual")
            or (link.permlevel or 0) not in team.get_permlevel_access("read", parenttype="Customer")):
        return []
    if not frappe.has_permission("Sales Person", "read"):
        return []
    return sorted(row["name"] for row in _scan(_doc_meta("Sales Person"), ["name"], []))


def excluded_customers(customers, excluded):
    # Only load child rows of customers already checked via get_list and has_permission.
    blocked = set()
    for name in customers:
        doc = frappe.get_doc("Customer", name)
        doc.check_permission("read")
        if any(row.sales_person in excluded for row in doc.get("sales_team") or []):
            blocked.add(name)
    return blocked


def sales_dashboard(company=None, from_date=None, to_date=None, customer=None,
                    exclude_sales_person=None):
    from .tools import _doc_meta, _fields, _name, _number, _require_field, _scan
    start, end, monthly = period(from_date, to_date)
    exclude = [] if exclude_sales_person is None else exclude_sales_person
    if (any(v is not None and not _name(v) for v in (customer, company))
            or not isinstance(exclude, list) or len(exclude) > 50 or not all(_name(v) for v in exclude)):
        raise Refused("Periksa perusahaan, Customer dan Sales Person (maksimal 50).")
    inv = _doc_meta("Sales Invoice")
    cust = _doc_meta("Customer")
    firms = _doc_meta("Company")
    columns = ["name", "customer", "posting_date", "base_net_total"]
    fields = _fields(inv)
    for key in columns + ["company", "docstatus"]:
        _require_field(fields, key)
    _require_field(_fields(firms), "default_currency")
    companies = {r["name"]: r["default_currency"] for r in _scan(firms, ["name", "default_currency"], [])}
    if not companies:
        raise Refused("Tidak ada perusahaan yang dapat dibaca.")
    if company is None and len(companies) == 1:
        company = next(iter(companies))
    if company is not None and company not in companies:
        raise Refused("Perusahaan tidak tersedia.")
    try:
        people = team_options(cust)
    except (frappe.DoesNotExistError, frappe.PermissionError, Refused):
        people = []
    if not set(exclude).issubset(people):
        raise Refused("Filter Sales Person tidak tersedia untuk akun ini.")
    options = {"companies": sorted(companies), "people": people, "customers": []}
    result = {"company": company, "from_date": start, "to_date": end, "customer": customer,
              "exclude_sales_person": sorted(set(exclude)), "interval": "month" if monthly else "day",
              "basis": "Submitted Sales Invoice · base_net_total · termasuk retur",
              "widget": options}
    if company is None:
        return {**result, "prompt": "Pilih satu perusahaan untuk melihat penjualan."}
    if not companies[company]:
        raise Refused("Mata uang perusahaan tidak tersedia.")
    filters = [["docstatus", "=", 1], ["company", "=", company], ["posting_date", "between", [start, end]]]
    if customer:
        filters.append(["customer", "=", customer])
    rows = _scan(inv, columns, filters)
    ids = sorted({r["customer"] for r in rows if r["customer"]})
    if customer:
        ids = [customer]
    visible = set()
    for i in range(0, len(ids), 200):
        visible.update(r["name"] for r in _scan(cust, ["name"], [["name", "in", ids[i:i+200]]]))
    if customer and customer not in visible:
        raise Refused("Customer tidak tersedia.")
    blocked = excluded_customers(visible, set(exclude)) if exclude else set()
    options["customers"] = sorted(visible - blocked)
    totals = defaultdict(Decimal)
    counts = defaultdict(int)
    trend = defaultdict(Decimal)
    for row in rows:
        key = row["customer"]
        if key not in visible or key in blocked:
            continue
        amount = _number(row["base_net_total"])
        if amount is None:
            raise Refused("Nilai faktur tidak lengkap.")
        bucket = str(row["posting_date"])[:7 if monthly else 10]
        trend[bucket] += amount
        totals[key] += amount
        counts[key] += 1
    options["ranking"] = [{"customer": key, "net": str(totals[key]), "count": counts[key]}
                          for key in sorted(totals, key=lambda k: (-totals[k], k))]
    return {**result, "currency": companies[company], "net": str(sum(totals.values(), Decimal(0))),
            "invoice_count": sum(counts.values()), "customer_count": len(totals),
            "trend": [{"period": key, "net": str(trend[key])} for key in sorted(trend)]}
