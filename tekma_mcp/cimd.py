"""Client ID Metadata Documents, with explicit approval and pinned public TLS."""
import http.client
import ipaddress
import json
import socket
import ssl
from urllib.parse import urlsplit

from . import config as cfg, store

MAX_BYTES = 16384
TIMEOUT = 5


def valid_url(url):
    if not cfg.valid_callback(url) or not url.isascii():
        return False
    p = urlsplit(url)
    return bool(p.path and p.path != "/" and p.port in (None, 443)
                and not p.query and p.hostname and p.hostname.isascii())


def approved(url):
    urls = cfg.settings().get("cimd_urls", [])
    return isinstance(urls, list) and url in urls and valid_url(url)


def fetch(url):
    if not approved(url):
        raise cfg.Refused("Client metadata URL not approved.")
    p = urlsplit(url)
    try:
        addresses = socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise cfg.Refused("Client metadata requires public addresses.")
        # Connect to the resolved address, keeping certificate verification and SNI
        # against the approved hostname. Never follow redirects or use a proxy.
        family, typ, proto, _, address = addresses[0]
        with socket.socket(family, typ, proto) as raw:
            raw.settimeout(TIMEOUT)
            raw.connect(address)
            context = ssl.create_default_context()
            with context.wrap_socket(raw, server_hostname=p.hostname) as tls:
                tls.sendall(("GET " + p.path + " HTTP/1.1\r\nHost: " + p.hostname
                             + "\r\nAccept: application/json\r\nConnection: close\r\n\r\n").encode("ascii"))
                response = http.client.HTTPResponse(tls)
                response.begin()
                if response.status != 200 or "application/json" not in response.getheader("Content-Type", "").lower():
                    raise cfg.Refused("Invalid metadata response.")
                body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise cfg.Refused("Client metadata too large.")
        document = json.loads(body)
    except (OSError, ValueError, UnicodeError, http.client.HTTPException):
        raise cfg.Refused("Cannot retrieve client metadata.") from None
    if not isinstance(document, dict) or document.get("client_id") != url:
        raise cfg.Refused("Client metadata identity mismatch.")
    return document


def resolve(url, redirect_allowed, ttl):
    if not approved(url):
        raise cfg.Refused("Client metadata URL not approved.")
    document = fetch(url)
    methods = document.get("token_endpoint_auth_methods_supported")
    # When a document advertises several methods, select the supported
    # intersection. The legacy singular field is only a preference then.
    if methods is None:
        methods = [document.get("token_endpoint_auth_method", "none")]
    if (not isinstance(methods, list) or not all(isinstance(m, str) for m in methods)
            or "none" not in methods):
        raise cfg.Refused("Unsupported client authentication method.")
    redirects = document.get("redirect_uris")
    if (not isinstance(redirects, list) or not 1 <= len(redirects) <= 20
            or not all(isinstance(r, str) for r in redirects)):
        raise cfg.Refused("Unsupported client metadata.")
    for key, required in (("response_types", "code"), ("grant_types", "authorization_code")):
        if key in document and (not isinstance(document[key], list) or required not in document[key]):
            raise cfg.Refused("Unsupported OAuth flow.")
    usable = list(dict.fromkeys(r for r in redirects if redirect_allowed(r)))
    if not usable:
        raise cfg.Refused("No approved redirect.")
    value = {"redirect_uris": usable, "auth_method": "none"}
    store.replace("cimd", url, value, ttl)
    return value
