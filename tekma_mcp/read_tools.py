"""Read-only equivalents of useful reference tools, with Tekma guardrails."""
from .config import Refused
from . import dashboard


def _company(company):
    from .tools import get_document, _name
    if not _name(company):
        raise Refused("Specify a company ID.")
    return get_document("Company", company, ["default_currency"])["document"]["default_currency"]


def _period(start, end):
    a, b, _ = dashboard.period(start, end)
    return [a, b]


def compare_periods(doctype, date_field, from_date, to_date, compare_from, compare_to,
                    metrics, filters=None, group_by=None, limit=None, start=None):
    from .tools import _doc_meta, _fields, _filters, _require_field, aggregate
    fields = _fields(_doc_meta(doctype))
    _require_field(fields, date_field)
    if fields[date_field] != "Date":
        raise Refused("Date field required.")
    base = _filters(fields, filters)
    if any(f[0] == date_field for f in base):
        raise Refused("Use the period arguments for date filters.")
    results = []
    for a, b in ((from_date, to_date), (compare_from, compare_to)):
        window = _period(a, b)
        results.append(aggregate(doctype, metrics, base + [[date_field, "between", window]],
                                 group_by, limit, start))
    return {"current": results[0], "comparison": results[1],
            "note": "Compare matching groups and units. Follow pagination independently."}


def global_search(text, doctype, limit=None, start=None):
    from .tools import search_documents
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 120 or any(c in text for c in ("%","_","\\","\x00")):
        raise Refused("Search requires literal text, without wildcard characters.")
    return search_documents(doctype, [["name", "like", "%" + text.strip() + "%"]], ["name"],
                            limit=limit, start=start)


def match_masters(doctype, text, limit=None, start=None):
    if doctype not in ("Customer", "Supplier", "Item", "Account", "Warehouse", "Company", "Cost Center", "Sales Person"):
        raise Refused("Unsupported master type.")
    return global_search(text, doctype, limit, start)


def customer_360(customer, company, from_date=None, to_date=None, limit=None, start=None):
    from .tools import get_document, search_documents
    currency = _company(company)
    window = _period(from_date, to_date)
    profile = get_document("Customer", customer)["document"]
    sales = dashboard.sales_dashboard(company, *window, customer=customer)
    sales.pop("widget", None)
    rows = search_documents("Sales Invoice", [["company","=",company],["customer","=",customer],
        ["docstatus","=",1],["posting_date","between",window]], ["posting_date","base_net_total"],
        "posting_date desc", limit, start)
    return {"customer": profile, "currency": currency, "sales": sales, "invoices": rows}


def overdue_purchase_orders(company, as_of, limit=None, start=None):
    from .tools import search_documents
    _company(company)
    if as_of is None:
        raise Refused("Specify as_of.")
    date = _period(as_of, as_of)[0]
    return search_documents("Purchase Order", [["company","=",company],["docstatus","=",1],
        ["schedule_date","<",date],["per_received","<",100],["status","not in",["Closed","Completed","Cancelled","On Hold"]]],
        ["supplier","schedule_date","per_received","status"], "schedule_date asc", limit, start)


def support_queue(status=None, limit=None, start=None):
    from .tools import search_documents
    filters = [["status","not in",["Closed","Resolved"]]] if status is None else [["status","=",status]]
    return search_documents("Issue", filters, ["subject","status","priority","opening_date"], "modified desc", limit, start)


def crm_pipeline(company, limit=None, start=None):
    from .tools import search_documents
    _company(company)
    return search_documents("Opportunity", [["company","=",company],["status","not in",["Lost","Closed","Converted"]]],
                            ["status","transaction_date","opportunity_amount","currency"], "modified desc", limit, start)


def hr_overview(company, limit=None, start=None):
    from .tools import aggregate
    _company(company)
    return aggregate("Employee", [{"function":"count"}], [["company","=",company],["status","=","Active"]],
                     "department", limit, start)


def find_users(text, limit=None, start=None):
    return global_search(text, "User", limit, start)


# The native report name is fixed for each shortcut; filters are the report's
# native filters. No generic SQL, dynamic Python dispatch or write functions.
REPORTS = {
    "receivables_summary": ("Accounts Receivable Summary", "Outstanding receivables by party using ERPNext native aging report."),
    "payables_summary": ("Accounts Payable Summary", "Outstanding payables by party using ERPNext native aging report."),
    "cash_flow": ("Cash Flow", "Native cash flow statement."),
    "balance_sheet": ("Balance Sheet", "Native balance sheet."),
    "profit_and_loss": ("Profit and Loss Statement", "Native profit and loss statement."),
    "general_ledger": ("General Ledger", "Native general ledger."),
    "trial_balance": ("Trial Balance", "Native trial balance."),
    "stock_balance": ("Stock Balance", "Native stock balance."),
    "stock_ledger": ("Stock Ledger", "Native stock ledger."),
    "stock_reorder": ("Item Shortage Report", "Native item shortage report. No reorder or purchase action."),
    "gross_profit": ("Gross Profit", "Native gross profit report."),
    "bank_reconciliation_report": ("Bank Reconciliation Statement", "Native bank reconciliation report; no bank actions."),
}

def report_tool(report_name):
    def run(filters=None, limit=None, start=None):
        from .tools import run_report
        return run_report(report_name, filters, limit, start)
    return run
