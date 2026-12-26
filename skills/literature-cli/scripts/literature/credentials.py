"""Lazy access to provider API keys injected through the environment.

This module never reads a secret store. It reads the environment variable named by
``CONFIG[provider]["uri"]`` and returns its value as the key, unless that value is still an
unresolved secret URI (``pass://…``), in which case the provider is reported as
``credential_not_injected`` with a hint that names no secret. Whatever wrapper launches the CLI is
responsible for resolving the value first.
"""

import os
import threading


CONFIG = {
    "openalex": {"label": "OpenAlex", "uri": "OPENALEX_API_KEY_PASS_URI"},
    "semantic_scholar": {
        "label": "Semantic Scholar",
        "uri": "SEMANTIC_SCHOLAR_API_KEY_PASS_URI",
    },
    "trove": {"label": "Trove", "uri": "TROVE_API_KEY_PASS_URI"},
}
CACHE = {}
_LOCK = threading.Lock()
_RUNTIME = None
_LOADED = False

# Non-secret explanations of every credential status, shared by search warnings and acquisition
# attempt details. Only these codes are ever surfaced; anything else collapses to "unavailable".
STATUS_HINTS = {
    "configured": "is configured",
    "credential_not_configured": "is not configured",
    "credential_not_injected": (
        "is not injected: the environment variable still holds an unresolved secret URI "
        "rather than the key value; resolve it before running the CLI"
    ),
    "credential_invalid": (
        "is invalid: the injected value is longer than 8192 characters or contains control characters"
    ),
    "credential_unavailable": "is unavailable",
    "credential_rejected": "was rejected by the provider",
}


class CredentialUnavailable(RuntimeError):
    """A credential was not injected; the message is one of the STATUS_HINTS codes and no secret data."""


class _InjectedEnvironment:
    """Compatibility interface for values resolved by the wrapper that launched the CLI."""

    @staticmethod
    def read_env_value(name):
        return os.environ.get(name)

    @staticmethod
    def read_pass_secret(value, reason, timeout=None):
        del reason, timeout
        if not isinstance(value, str) or not value or value.startswith("pass://"):
            raise CredentialUnavailable("credential_not_injected")
        if len(value) > 8192 or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
            raise CredentialUnavailable("credential_invalid")
        return value


def runtime():
    """Return the environment adapter, preserving the existing test seam."""
    global _RUNTIME, _LOADED
    if not _LOADED:
        _RUNTIME = _InjectedEnvironment()
        _LOADED = True
    return _RUNTIME


def status_hint(status):
    """A non-secret explanation of one credential status code."""
    return STATUS_HINTS.get(status, STATUS_HINTS["credential_unavailable"])


def key_for_uri(uri_variable, reason):
    """Return one lazily consumed key and the specific status explaining its absence.

    ``(key, "configured")`` when injected; otherwise ``(None, status)`` where ``status`` is one of
    ``credential_not_configured`` (variable unset or empty), ``credential_not_injected`` (the value is
    still an unresolved secret URI), ``credential_invalid`` or ``credential_unavailable``. The value
    itself never reaches the status or any exception message.
    """
    with _LOCK:
        if uri_variable in CACHE:
            return CACHE[uri_variable]
        module = runtime()
        try:
            value = module.read_env_value(uri_variable)
            if not value:
                result = (None, "credential_not_configured")
            else:
                value = module.read_pass_secret(value, reason=reason)
                result = (
                    (value.strip(), "configured")
                    if isinstance(value, str) and value.strip()
                    else (None, "credential_unavailable")
                )
        except CredentialUnavailable as exc:
            code = str(exc)
            result = (None, code if code in STATUS_HINTS else "credential_unavailable")
        except Exception:
            result = (None, "credential_unavailable")
        CACHE[uri_variable] = result
        return result


def provider_key(provider):
    conf = CONFIG[provider]
    return key_for_uri(
        conf["uri"],
        f"Read the {conf['label']} API key for user-requested literature search or acquisition",
    )


def reject(provider):
    CACHE[CONFIG[provider]["uri"]] = (None, "credential_rejected")
