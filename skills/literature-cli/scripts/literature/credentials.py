"""Lazy access to credentials injected by ``pass-cli run``."""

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


class CredentialUnavailable(RuntimeError):
    """A credential was not injected; the message contains no secret data."""


class _InjectedEnvironment:
    """Compatibility interface for values resolved by the native CLI wrapper."""

    @staticmethod
    def load_codex_env_value(name):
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


def key_for_uri(uri_variable, reason):
    """Return one lazily consumed key that ``pass-cli run`` already resolved."""
    with _LOCK:
        if uri_variable in CACHE:
            return CACHE[uri_variable]
        module = runtime()
        try:
            value = module.load_codex_env_value(uri_variable)
            if not value:
                result = (None, "credential_not_configured")
            else:
                value = module.read_pass_secret(value, reason=reason)
                result = (
                    (value.strip(), "configured")
                    if isinstance(value, str) and value.strip()
                    else (None, "credential_unavailable")
                )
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
