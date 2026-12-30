"""Site-isolated Redis state; no OAuth tokens or auth codes in the SQL database."""
import hashlib
import json
import secrets

import frappe

from .config import Refused

PREFIX = "tekma_mcp:v2:"

def random_id(prefix):
    return prefix + secrets.token_urlsafe(32)

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def key(kind, identifier):
    return frappe.cache.make_key(PREFIX + kind + ":" + digest(identifier))

def put(kind, identifier, payload, ttl):
    # Raw Redis bytes (JSON), instead of the Frappe local cache or pickle.
    if not frappe.cache.set(key(kind, identifier), json.dumps(payload, separators=(",", ":")), ex=ttl, nx=True):
        raise Refused("Could not store authorization state.")

def get(kind, identifier):
    raw = frappe.cache.get(key(kind, identifier))
    return json.loads(raw) if raw else None

def consume(kind, identifier):
    """Atomic single use, compatible with Redis versions without GETDEL."""
    raw = frappe.cache.eval(
        "local v=redis.call('GET',KEYS[1]); if v then redis.call('DEL',KEYS[1]) end; return v",
        1, key(kind, identifier),
    )
    return json.loads(raw) if raw else None

def remove(kind, identifier):
    frappe.cache.delete(key(kind, identifier))

def rate_limit(kind, identifier, maximum, seconds=60):
    """Atomic fixed window. Redis unavailable => no authorization / no tool call."""
    count = frappe.cache.eval(
        "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n",
        1, key("rate:" + kind, identifier), seconds,
    )
    return int(count) <= maximum


def replace(kind, identifier, payload, ttl):
    if not frappe.cache.set(key(kind, identifier), json.dumps(payload, separators=(",", ":")), ex=ttl):
        raise Refused("Could not store authorization state.")
