"""One place that creates HTTP clients.

Uses the operating system's certificate store (via truststore). This matters on computers
where antivirus software or a company proxy re-signs HTTPS traffic with its own certificate:
Python's built-in list does not know that certificate, but Windows does.
Certificate checking stays ON.
"""

import ssl

import httpx

try:
    import truststore

    _SSL_CONTEXT: ssl.SSLContext | bool = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
except ImportError:  # falls back to Python's default certificates
    _SSL_CONTEXT = True


def new_client(**kwargs) -> httpx.Client:
    kwargs.setdefault("verify", _SSL_CONTEXT)
    return httpx.Client(**kwargs)
