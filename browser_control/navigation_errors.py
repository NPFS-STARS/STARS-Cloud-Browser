"""Map known browser network errors to fixed, non-secret-bearing descriptions."""
import re

# Only specific observed Chromium error categories. No raw error messages,
# URLs, credentials, request headers or automatic retry decisions.
CATEGORIES = {
    "ERR_NAME_NOT_RESOLVED": ("dns_failure", "Website name could not be resolved"),
    "ERR_CONNECTION_REFUSED": ("connection_refused", "Website connection was refused"),
    "ERR_CONNECTION_RESET": ("connection_reset", "Website connection was reset"),
    "ERR_CONNECTION_TIMED_OUT": ("connection_timeout", "Website connection timed out"),
    "ERR_TIMED_OUT": ("connection_timeout", "Website connection timed out"),
    "ERR_CERT_AUTHORITY_INVALID": ("tls_certificate", "Website certificate is not trusted"),
    "ERR_CERT_COMMON_NAME_INVALID": ("tls_certificate", "Website certificate name does not match"),
    "ERR_CERT_DATE_INVALID": ("tls_certificate", "Website certificate is expired or not yet valid"),
    "ERR_SSL_PROTOCOL_ERROR": ("tls_protocol", "Website TLS negotiation failed"),
    "ERR_BLOCKED_BY_CLIENT": ("request_blocked", "Request blocked by browser policy"),
}

def classify(exc):
    # Inspect only the first line, and only recognized net::ERR codes.
    message=str(exc).split("\n",1)[0][:500]
    match=re.search(r"\bnet::(ERR_[A-Z_]+)\b",message)
    return CATEGORIES.get(match[1] if match else "",
        ("browser_operation_failed", "Browser operation failed; check the address or page"))
