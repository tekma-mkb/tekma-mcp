"""Database defense in depth for the entire tool invocation."""
from contextlib import contextmanager

import frappe

from .config import Refused, bounded

@contextmanager
def transaction():
    """MariaDB v15 connection. Refuse rather than fall back to a write transaction.

    Set the session default too: an incidental DB commit must not turn the next
    transaction writable. Do not use frappe.read_only(), which can switch DBs.
    Never expose an arbitrary trusted report as an unreviewed execution endpoint.
    """
    if frappe.conf.get("db_type", "mariadb") != "mariadb":
        raise Refused("Only MariaDB is supported by the read-only transaction guard.")
    db = frappe.db
    previous = frappe.flags.get("read_only")
    frappe.flags.read_only = True
    prior_timeout = None
    try:
        # End any request-initialization transaction before changing the mode.
        db.rollback()
        db.sql("SET SESSION TRANSACTION READ ONLY")
        db.begin(read_only=True)
        prior_timeout = db.sql("SELECT @@SESSION.max_statement_time")[0][0]
        db.sql("SET SESSION max_statement_time = %s", (bounded("statement_timeout_seconds", 15, 1, 120),))
        yield
    finally:
        try:
            db.rollback()
            if prior_timeout is not None:
                db.sql("SET SESSION max_statement_time = %s", (prior_timeout,))
            db.sql("SET SESSION TRANSACTION " + ("READ ONLY" if previous else "READ WRITE"))
            # Return the connection to its previous transaction mode.
            frappe.flags.read_only = previous
            db.begin(read_only=bool(previous))
        finally:
            frappe.flags.read_only = previous
