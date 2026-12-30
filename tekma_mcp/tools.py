"""Fixed read-only tool registry; no hooks, dynamic Python dispatch or raw client SQL."""
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from math import isfinite

import frappe

from . import __version__, dashboard, read_tools
from .config import Refused, bounded, public_doctype

FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
STANDARD = {"name", "docstatus", "creation", "modified"}
SAFE_TYPES = {
    "Data", "Link", "Dynamic Link", "Select", "Date", "Datetime", "Time",
    "Int", "Float", "Currency", "Percent", "Duration", "Check", "Small Text",
    "Text", "Long Text", "Read Only", "Rating", "Barcode",
}
NUMERIC = {"Int", "Float", "Currency", "Percent", "Duration", "Rating"}
SECRET = re.compile(r"password|secret|token|api[_]?key|private[_]?key", re.I)
OPS = {"=", "!=", ">", ">=", "<", "<=", "like", "not like", "in", "not in", "between", "is"}

def _name(value):
    return isinstance(value, str) and 0 < len(value) <= 140 and value == value.strip()

def _page(limit, start):
    max_rows = bounded("max_rows", 200, 1, 1000)
    limit = min(100, max_rows) if limit is None else limit
    start = 0 if start is None else start
    if type(limit) is not int or not 1 <= limit <= max_rows:
        raise Refused(f"limit must be between 1 and {max_rows}.")
    if type(start) is not int or not 0 <= start <= 100000:
        raise Refused("start must be an integer between 0 and 100000.")
    return limit, start

def _doc_meta(doctype):
    if not _name(doctype) or not public_doctype(doctype):
        raise Refused("DocType is not readable for this connector.")
    meta = frappe.get_meta(doctype)
    if meta.name != doctype or meta.issingle or meta.istable or meta.get("is_virtual"):
        raise Refused("Only non-virtual parent DocTypes are supported.")
    if not frappe.has_permission(doctype, "read"):
        raise Refused("No permission to read this DocType.")
    return meta

def _fields(meta):
    permitted = set(meta.get_permlevel_access("read"))
    out = {}
    for f in ["name", "docstatus", "creation", "modified", *(df.fieldname for df in meta.fields if df.fieldname)]:
        if not FIELD.fullmatch(f) or SECRET.search(f):
            continue
        if f in STANDARD:
            out[f] = {"name": "Data", "docstatus": "Int", "creation": "Datetime", "modified": "Datetime"}[f]
            continue
        df = meta.get_field(f)
        if df and df.fieldtype in SAFE_TYPES and not df.get("hidden") and not df.get("is_virtual") and (df.permlevel or 0) in permitted:
            if df.fieldtype == "Link" and not public_doctype(df.options):
                continue
            # Dynamic links can point to blocked DocTypes; omit them entirely.
            if df.fieldtype == "Dynamic Link":
                continue
            out[f] = df.fieldtype
    return out

def _require_field(fields, field):
    if not isinstance(field, str) or field not in fields:
        raise Refused("Field is not readable.")

def _scalar(value):
    return value is None or type(value) in (bool, int) or (
        isinstance(value, float) and isfinite(value)
    ) or (isinstance(value, str) and len(value) <= 4000)

def _valid_value(value):
    return _scalar(value) or (isinstance(value, list) and len(value) <= 200 and all(_scalar(v) for v in value))

def _filters(allowed, filters):
    if filters is None:
        return []
    if isinstance(filters, dict):
        filters = [[f, v[0], v[1]] if isinstance(v, list) and len(v) == 2 else [f, "=", v]
                   for f, v in filters.items()]
    if not isinstance(filters, list) or len(filters) > 32:
        raise Refused("At most 32 filters are supported.")
    checked = []
    for row in filters:
        if not isinstance(row, list) or len(row) != 3:
            raise Refused("Filters must be [field, operator, value].")
        f, op, value = row
        _require_field(allowed, f)
        if not isinstance(op, str) or op not in OPS or not _valid_value(value):
            raise Refused("Invalid filter operator or value.")
        if op in ("in", "not in", "between"):
            if not isinstance(value, list) or not value or (op == "between" and len(value) != 2):
                raise Refused("Invalid list filter.")
        elif isinstance(value, list):
            raise Refused("List values require in, not in or between.")
        if op == "is" and value not in ("set", "not set"):
            raise Refused("Invalid is operator.")
        checked.append([f, op, value])
    return checked

def _order(allowed, order_by):
    if order_by is None:
        return "name asc"
    if not isinstance(order_by, str):
        raise Refused("Invalid order_by.")
    bits = order_by.split()
    if len(bits) not in (1, 2):
        raise Refused("order_by must be one readable field and asc/desc.")
    _require_field(allowed, bits[0])
    direction = bits[1].lower() if len(bits) == 2 else "asc"
    if direction not in ("asc", "desc"):
        raise Refused("Invalid order direction.")
    return f"{bits[0]} {direction}" + (", name asc" if bits[0] != "name" else "")

def _field_list(allowed, fields):
    if fields is None:
        return ["name"]
    if not isinstance(fields, list) or not fields or len(fields) > 25:
        raise Refused("fields must contain 1–25 readable fields.")
    for field in fields:
        _require_field(allowed, field)
    return list(dict.fromkeys(["name", *fields]))

def _read_rows(meta, fields, filters, order, length, start=0):
    """Frappe list permissions first; document permission checks before exposing values."""
    candidates = frappe.get_list(meta.name, fields=fields, filters=filters, order_by=order,
                                 limit_start=start, limit_page_length=length)
    return candidates

def _authorized(meta, candidates, fields):
    out = []
    for row in candidates:
        if not frappe.has_permission(meta.name, "read", doc=row["name"]):
            continue
        # Fail closed if Frappe field-level checks removed any column.
        if any(field not in row for field in fields):
            raise Refused("One or more fields are not readable.")
        out.append({f: row[f] for f in fields})
    return out

def _basis(doctype, filters):
    from frappe.utils import now_datetime
    return {"doctype": doctype, "filters": filters, "read_at": str(now_datetime()),
            "note": "Only readable fields and records visible to the signed-in user."}

def site_info():
    return {"app": "Tekma MCP", "version": __version__, "frappe": str(frappe.__version__),
            "mode": "read-only", "report_access": "OAuth account permissions and Ignore DocTypes"}

def list_doctypes(limit=None, start=None):
    limit, start = _page(limit, start)
    # Internal catalog only. Check the current account before returning any name.
    candidates = frappe.get_all("DocType", filters={"issingle": 0, "istable": 0, "is_virtual": 0},
                                fields=["name", "module"], order_by="name asc",
                                limit_start=start, limit_page_length=limit + 1)
    rows = []
    for item in candidates[:limit]:
        name = item.name
        if public_doctype(name) and frappe.has_permission(name, "read"):
            rows.append({"doctype": name, "module": item.module})
    return {"doctypes": rows, "next_start": start + limit if len(candidates) > limit else None}

def describe_doctype(doctype):
    meta = _doc_meta(doctype)
    return {"doctype": meta.name, "fields": [{"fieldname": f, "type": t} for f, t in _fields(meta).items()]}

def search_documents(doctype, filters=None, fields=None, order_by=None, limit=None, start=None):
    meta = _doc_meta(doctype)
    allowed = _fields(meta)
    chosen = _field_list(allowed, fields)
    checked = _filters(allowed, filters)
    order = _order(allowed, order_by)
    limit, start = _page(limit, start)
    candidates = _read_rows(meta, chosen, checked, order, limit + 1, start)
    has_more = len(candidates) > limit
    rows = _authorized(meta, candidates[:limit], chosen)
    return {"rows": rows, "returned": len(rows), "next_start": start + limit if has_more else None,
            "basis": _basis(doctype, checked)}

def get_document(doctype, name, fields=None):
    meta = _doc_meta(doctype)
    if not _name(name):
        raise Refused("Invalid document name.")
    chosen = _field_list(_fields(meta), fields)
    candidates = _read_rows(meta, chosen, [["name", "=", name]], "name asc", 1)
    if not candidates or candidates[0]["name"] != name:
        raise Refused("Document unavailable.")
    rows = _authorized(meta, candidates, chosen)
    if not rows:
        raise Refused("Document unavailable.")
    return {"doctype": doctype, "document": rows[0]}

def _scan(meta, chosen, filters):
    # Explicit bounded scan rather than an unbounded SQL aggregate that could
    # omit custom document-level permission hooks. Never return incomplete totals.
    cap = bounded("max_scan_rows", 2000, 1, 10000)
    candidates = _read_rows(meta, chosen, filters, "name asc", cap + 1)
    if len(candidates) > cap:
        raise Refused(f"Analysis exceeds {cap} candidate records; narrow filters or use a readable report.")
    return _authorized(meta, candidates, chosen)

def count_documents(doctype, filters=None):
    meta = _doc_meta(doctype)
    checked = _filters(_fields(meta), filters)
    return {"count": len(_scan(meta, ["name"], checked)), "basis": _basis(doctype, checked)}

def _number(value):
    if value is None:
        return None
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise Refused("Non-numeric source value.")
    if not n.is_finite():
        raise Refused("Non-finite source value.")
    return n

def aggregate(doctype, metrics, filters=None, group_by=None, limit=None, start=None):
    meta = _doc_meta(doctype)
    allowed = _fields(meta)
    checked = _filters(allowed, filters)
    if not isinstance(metrics, list) or not 1 <= len(metrics) <= 10:
        raise Refused("metrics must contain 1–10 objects.")
    chosen = ["name"]
    if group_by is not None:
        _require_field(allowed, group_by)
        chosen.append(group_by)
    specs = []
    aliases = {"group"}
    for metric in metrics:
        if not isinstance(metric, dict) or set(metric) - {"function", "field", "alias"}:
            raise Refused("Invalid metric.")
        fn, field = metric.get("function"), metric.get("field", "name")
        if fn not in ("count", "sum", "avg", "min", "max"):
            raise Refused("Unsupported metric function.")
        _require_field(allowed, field)
        if fn != "count" and allowed[field] not in NUMERIC:
            raise Refused("Numeric metric requires a readable numeric field.")
        alias = metric.get("alias", f"{fn}_{field}")
        if not isinstance(alias, str) or not FIELD.fullmatch(alias) or len(alias) > 50 or alias in aliases:
            raise Refused("Invalid or duplicate metric alias.")
        aliases.add(alias)
        chosen.append(field)
        specs.append((fn, field, alias))
    rows = _scan(meta, list(dict.fromkeys(chosen)), checked)
    groups = defaultdict(list)
    if group_by is None:
        groups[None] = rows
    else:
        for row in rows:
            groups[row[group_by]].append(row)
    out = []
    for group, records in sorted(groups.items(), key=lambda kv: str(kv[0])):
        item = {"group": group} if group_by is not None else {}
        for fn, field, alias in specs:
            values = [r[field] for r in records if r[field] is not None]
            if fn == "count":
                item[alias] = len(values)
                continue
            values = [_number(v) for v in values]
            if fn == "sum":
                result = sum(values, Decimal(0))
            elif not values:
                result = None
            elif fn == "avg":
                result = sum(values, Decimal(0)) / len(values)
            else:
                result = (min if fn == "min" else max)(values)
            item[alias] = str(result) if result is not None else None
        out.append(item)
    limit, start = _page(limit, start)
    return {"rows": out[start:start+limit], "total_groups": len(out), "matched_records": len(rows),
            "next_start": start + limit if start + limit < len(out) else None,
            "basis": _basis(doctype, checked), "numeric_encoding": "decimal strings"}

def _report(report_name):
    if not _name(report_name):
        raise Refused("Invalid report name.")
    report = frappe.get_doc("Report", report_name)
    if (report.name != report_name or report.disabled or report.prepared_report
            or report.report_type not in ("Query Report", "Script Report")
            or not public_doctype(report.ref_doctype)):
        raise Refused("Report unavailable.")
    if (not report.is_permitted() or not frappe.has_permission(report.ref_doctype, "read")
            or not frappe.has_permission(report.ref_doctype, "report")):
        raise Refused("No permission to run this report.")
    return report

def list_reports(limit=None, start=None):
    limit, start = _page(limit, start)
    names = frappe.get_all("Report", filters={"disabled": 0, "prepared_report": 0,
        "report_type": ["in", ["Query Report", "Script Report"]]}, pluck="name",
        order_by="name asc", limit_start=start, limit_page_length=limit + 1)
    out = []
    for name in names[:limit]:
        try:
            r = _report(name)
            out.append({"report_name": name, "ref_doctype": r.ref_doctype, "report_type": r.report_type,
                        "filters": [f.fieldname for f in r.filters or [] if f.fieldname and not f.hidden]})
        except (Refused, frappe.DoesNotExistError, frappe.PermissionError):
            continue
    return {"reports": out, "next_start": start + limit if len(names) > limit else None}

def run_report(report_name, filters=None, limit=None, start=None):
    report = _report(report_name)
    from frappe.desk import query_report
    filters = {} if filters is None else filters
    reserved = {"user", "user_id", "session_user", "as_user", "ignore_permissions",
                "ignore_user_permissions", "prepared_report_name", "ignore_prepared_report"}
    if not isinstance(filters, dict) or len(filters) > 32:
        raise Refused("filters must be an object with at most 32 fields.")
    if any(not isinstance(k, str) or not FIELD.fullmatch(k) or k.casefold() in reserved
           or SECRET.search(k) or not _valid_value(v) for k, v in filters.items()):
        raise Refused("Invalid report filter.")
    limit, start = _page(limit, start)
    # Execute within our existing connection/transaction, not the read-replica
    # switching decorator. Frappe v15 handles report link/user permissions.
    query_report.validate_filters_permissions(report_name, filters, frappe.session.user)
    checked_report = query_report.get_report_doc(report_name)
    result = query_report.generate_report_result(checked_report, filters=filters, user=frappe.session.user)
    cols = [query_report.get_column_as_dict(c) for c in result.get("columns") or []]
    names = [c.get("fieldname") for c in cols]
    visible = [c for c in cols if isinstance(c.get("fieldname"), str) and c["fieldname"]
               and not SECRET.search(c["fieldname"]) and not c.get("hidden")
               and c.get("fieldtype") not in ("Password", "Dynamic Link", "Attach", "Attach Image")
               and (c.get("fieldtype") != "Link" or public_doctype(c.get("options")))]
    keys = [c["fieldname"] for c in visible]
    if not keys:
        raise Refused("No readable report columns.")
    raw = result.get("result") or []
    rows = []
    for row in raw[start:start+limit]:
        if isinstance(row, (list, tuple)):
            row = dict(zip(names, row))
        if not isinstance(row, dict):
            raise Refused("Unsupported report row.")
        rows.append({k: row.get(k) for k in keys})
    return {"report_name": report_name, "columns": [
        {"fieldname": c["fieldname"], "label": c.get("label"), "type": c.get("fieldtype")} for c in visible
    ], "rows": rows, "total_rows": len(raw), "returned": len(rows),
        "next_start": start + limit if start + limit < len(raw) else None,
        "basis": _basis(report.ref_doctype, filters),
        "note": "Native report output; filters and totals follow the report definition. Rows may include report total rows."}

# MCP input schemas are descriptive; handlers also validate all nested parameters.
S = {"type": "string"}
I = {"type": "integer", "minimum": 0}
FILTERS = {"type": ["object", "array"], "description": "Dict or list of [field, operator, value]."}
PAGE = {"limit": I, "start": I}
FIELDS = {"type": "array", "items": S}
def _spec(func, description, props=None, required=None):
    return {"func": func, "description": description,
            "inputSchema": {"type": "object", "properties": props or {}, "required": required or [],
                            "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "destructiveHint": False,
                            "idempotentHint": True, "openWorldHint": False}}

TOOLS = {
    dashboard.TOOL: _spec(dashboard.sales_dashboard,
        "Open the interactive sales dashboard. Submitted Sales Invoices, base net before tax including returns. "
        "Use exact ERPNext IDs. Dates inclusive, default current month to date. Exclude entire customers "
        "assigned to ANY selected Sales Person in the current Customer sales team, not invoice allocations.",
        {"company": S, "customer": S, "from_date": {"type":"string","format":"date"},
         "to_date": {"type":"string","format":"date"},
         "exclude_sales_person": {"type":"array","items":S,"maxItems":50}}),
    "site_info": _spec(site_info, "Read the connector's version and read-only mode."),
    "list_reports": _spec(list_reports, "List accessible reports and declared filters. Follow next_start even on empty pages.", PAGE),
    "run_report": _spec(run_report, "Run a readable report, returning a page of native ERPNext results.",
                        {"report_name": S, "filters": {"type": "object"}, **PAGE}, ["report_name"]),
    "list_doctypes": _spec(list_doctypes, "List readable DocTypes. Follow next_start even on empty pages. Use describe_doctype for fields.", PAGE),
    "describe_doctype": _spec(describe_doctype, "Describe readable fields.", {"doctype": S}, ["doctype"]),
    "search_documents": _spec(search_documents, "Search parent documents as the signed-in user. Specify fields or only name is returned.",
        {"doctype": S, "filters": FILTERS, "fields": FIELDS, "order_by": S, **PAGE}, ["doctype"]),
    "get_document": _spec(get_document, "Read permitted fields from one document. Defaults to name only.",
        {"doctype": S, "name": S, "fields": FIELDS}, ["doctype", "name"]),
    "count_documents": _spec(count_documents, "Count authorized records; refuses over the configured scan cap.",
        {"doctype": S, "filters": FILTERS}, ["doctype"]),
    "aggregate": _spec(aggregate, "Calculate complete count/sum/avg/min/max metrics on authorized records (bounded scan).",
        {"doctype": S, "metrics": {"type": "array", "items": {"type": "object", "properties": {
            "function": {"type": "string", "enum": ["count", "sum", "avg", "min", "max"]},
            "field": S, "alias": S}, "required": ["function"], "additionalProperties": False}},
         "group_by": S, "filters": FILTERS, **PAGE}, ["doctype", "metrics"]),
}
# Explicit read-only registry. Every handler reuses the same guards.
TOOLS.update({
    "compare_periods": _spec(read_tools.compare_periods, "Compare two inclusive date periods using authorized aggregates. Match groups and currency units.",
        {"doctype": S, "date_field": S, "from_date": S, "to_date": S, "compare_from": S, "compare_to": S,
         "metrics": TOOLS["aggregate"]["inputSchema"]["properties"]["metrics"], "filters": FILTERS, "group_by": S, **PAGE},
        ["doctype","date_field","from_date","to_date","compare_from","compare_to","metrics"]),
    "global_search": _spec(read_tools.global_search, "Search literal text within permitted document IDs in one DocType.",
        {"text": S, "doctype": S, **PAGE}, ["text","doctype"]),
    "match_masters": _spec(read_tools.match_masters, "Search existing permitted master IDs; never create a master.",
        {"text": S, "doctype": S, **PAGE}, ["text","doctype"]),
    "customer_360": _spec(read_tools.customer_360, "Read customer and submitted invoice overview for one company and period.",
        {"customer": S,"company": S,"from_date": S,"to_date": S,**PAGE}, ["customer","company"]),
    "overdue_purchase_orders": _spec(read_tools.overdue_purchase_orders, "List authorized partially received orders past their scheduled date.",
        {"company": S,"as_of": S,**PAGE}, ["company","as_of"]),
    "support_queue": _spec(read_tools.support_queue, "List authorized issues, open by default.", {"status": S,**PAGE}),
    "crm_pipeline": _spec(read_tools.crm_pipeline, "List authorized open ERPNext opportunities, with amount and currency.",
        {"company": S,**PAGE}, ["company"]),
    "hr_overview": _spec(read_tools.hr_overview, "Count authorized active employees by department if Employee is permitted.",
        {"company": S,**PAGE}, ["company"]),
    "find_users": _spec(read_tools.find_users, "Find permitted user IDs only if User is permitted and not ignored.", {"text": S,**PAGE}, ["text"]),
})
for name, (report_name, description) in read_tools.REPORTS.items():
    TOOLS[name] = _spec(read_tools.report_tool(report_name),
        description + " Provide native report filters and paginate results. Subject to ERPNext permissions and Ignore DocTypes.",
        {"filters": {"type": "object"}, **PAGE})

def dispatch(name, arguments):
    if not isinstance(name, str) or name not in TOOLS:
        raise Refused("Unknown or forbidden tool.")
    if not isinstance(arguments, dict):
        raise Refused("Tool arguments must be an object.")
    spec = TOOLS[name]
    schema = spec["inputSchema"]
    if set(arguments) - set(schema["properties"]) or any(k not in arguments for k in schema["required"]):
        raise Refused("Missing or unexpected tool arguments.")
    return spec["func"](**arguments)

def definitions():
    return [{"name": name, **{k: spec[k] for k in ("description", "inputSchema", "annotations")}}
            for name, spec in sorted(TOOLS.items())]
