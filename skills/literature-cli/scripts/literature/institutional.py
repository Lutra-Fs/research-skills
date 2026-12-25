"""Institutional URL-safety and provider-identity layer driven by a Python adapter plugin.

Pure-compute gates for authenticated retrieval. This module owns the vendor-generic
part: shared public-HTTPS and credential-hygiene checks, the publisher identity checks
that decide which provider pages and PDF controls carry exact article identity, and four
gate wrappers. Every institution-specific decision (library landing hosts, the OpenURL
resolver, the redirector, reader routes, entry URL construction) belongs to a small
adapter plugin implementing ``InstitutionalAdapter``. The loader resolves it in this order:

1. ``LITERATURE_INSTITUTION_PLUGIN`` when set and non-empty: MUST exist and export a valid
   adapter; any problem fails loud and never falls back.
2. Otherwise ``~/.config/literature-cli/adapter.py`` when that file exists: missing means
   "unconfigured" (every gate stays closed); a broken file fails loud.

Python files in the project directory or the current working directory are never loaded:
only those two explicit locations are trusted. Loading pushes the adapter's
``browser_hints`` into acquisition.set_browser_hints. The agent-driven retrieval protocol
lives in references/institutional-access.md; this module supplies its deterministic gates.

The vendor protocols an adapter composes are library-vendor protocols, not institution quirks,
so each lives here once as a public helper: the OpenAthens redirector with its nested-URL security
(``is_openathens_redirector_url``, ``openathens_entry_urls``), the Ex Libris Alma OpenURL resolver and
``resolveService`` handoff (``is_alma_resolver_url``, ``is_alma_provider_service_url``) and the ProQuest
Ebook Central ``/lib/<slug>/reader.action`` route (``ebook_central_doc_id``, ``is_ebook_central_reader_url``).
They sit on public URL-safety primitives (``is_public_https_url``, ``is_resolved_public_https_url``,
``contains_secret_query``) that an adapter for any other vendor composes the same way. An adapter
imports only public names from this module, never ``acquisition`` or a ``_``-prefixed helper.
"""

from __future__ import annotations

import importlib.util
import ipaddress
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

import publisher_discovery


NESTED_URL_DEPTH_LIMIT = 6
PLUGIN_ENV_VAR = "LITERATURE_INSTITUTION_PLUGIN"
DEFAULT_ADAPTER_PATH = "~/.config/literature-cli/adapter.py"
PLUGIN_SOURCE_ENVIRONMENT = "environment"
PLUGIN_SOURCE_DEFAULT_PATH = "default_path"
_PLUGIN_MODULE_PREFIX = "literature_institution_plugin."
_ADAPTER_METHODS = ("is_landing_url", "is_provider_service_url", "is_reader_url", "entry_urls")


class InstitutionAdapterError(ValueError):
    """A configured adapter plugin exists but cannot be used. Never swallowed."""

    def __init__(self, message: str, *, path: str, source: str) -> None:
        super().__init__(message)
        self.path = path
        self.source = source


class InstitutionalAdapter:
    """Plugin contract (references/institutional-access.md); every gate defaults to fail-closed.

    The core has already verified a URL is a public HTTPS URL on port 443 without userinfo
    or credential-bearing queries (including nested redirect targets) before any method
    runs; an adapter only decides whether the host, path, and query are the institution's
    own. ``source`` and ``path`` are bookkeeping the loader sets on the instance.
    """

    id: str = ""
    label: str | None = None
    login_skill: str | None = None
    browser_hints: tuple[str, ...] = ()
    source: str | None = None
    path: str | None = None

    def is_landing_url(self, url: str) -> bool:
        """Library landings, the resolver, the redirector, and stable reader routes."""
        return False

    def is_provider_service_url(self, url: str, *, source_url: str) -> bool:
        """One same-origin full-text service handoff discovered on an accepted ``source_url``."""
        return False

    def is_reader_url(self, url: str) -> bool:
        """The institution's stable ebook reader route."""
        return False

    def entry_urls(self, *, doi: str | None = None, isbn: str | None = None, title: str | None = None) -> dict[str, str] | None:
        """``{"runtime_url": navigate, "recorded_url": stable URL to record}`` or None."""
        return None


class NullInstitutionalAdapter(InstitutionalAdapter):
    """Fail-closed stand-in used when no adapter is configured."""

    id = "none"


# ---------------------------------------------------------------------------
# Adapter plugin loader
# ---------------------------------------------------------------------------

_UNSET: Any = object()
_ADAPTER_CACHE: Any = _UNSET


def default_adapter_path() -> Path:
    """The optional user-level plugin path, resolved against the current home directory."""
    return Path(DEFAULT_ADAPTER_PATH).expanduser()


def reset_institution_adapter() -> None:
    """Test seam: forget the cached adapter and the browser hints it contributed."""
    global _ADAPTER_CACHE
    _ADAPTER_CACHE = _UNSET
    _apply_browser_hints(None)


def load_institution_adapter() -> InstitutionalAdapter | None:
    """Resolve the configured adapter (cached), or None when unconfigured.

    Raises InstitutionAdapterError for any configured-but-unusable plugin and never
    falls back. Loading also merges the adapter's browser_hints into acquisition's
    browser-URL gate.
    """
    global _ADAPTER_CACHE
    if _ADAPTER_CACHE is _UNSET:
        try:
            _ADAPTER_CACHE = _resolve_adapter()
        except InstitutionAdapterError as exc:
            _ADAPTER_CACHE = exc
        _apply_browser_hints(_ADAPTER_CACHE if isinstance(_ADAPTER_CACHE, InstitutionalAdapter) else None)
    if isinstance(_ADAPTER_CACHE, InstitutionAdapterError):
        raise _ADAPTER_CACHE
    return _ADAPTER_CACHE


def current_adapter() -> InstitutionalAdapter:
    """The active adapter (NullInstitutionalAdapter when unconfigured); a broken plugin fails loud."""
    return load_institution_adapter() or NullInstitutionalAdapter()


def institution_adapter_status() -> dict[str, Any]:
    """Fail-soft report for `doctor`: never raises, includes the cached error verbatim."""
    status: dict[str, Any] = {"configured": False, "valid": None, "id": None, "label": None, "source": None, "path": None, "login_skill": None, "error": None}
    try:
        adapter = load_institution_adapter()
    except InstitutionAdapterError as exc:
        return {**status, "configured": True, "valid": False, "source": exc.source, "path": exc.path, "error": str(exc)}
    if adapter is not None:
        status.update(configured=True, valid=True, id=adapter.id, label=adapter.label, source=adapter.source, path=adapter.path, login_skill=adapter.login_skill)
    return status


def institutional_sources_summary(adapter: InstitutionalAdapter | None) -> str:
    """One human-readable line for `sources.institutional` (stays a string)."""
    if adapter is None:
        return f"Institutional entry points: no institutional adapter configured (set {PLUGIN_ENV_VAR} or create {DEFAULT_ADAPTER_PATH}); browser operated by agent"
    name = f"{adapter.id} ({adapter.label})" if adapter.label else adapter.id
    capability = f"login skill {adapter.login_skill}" if adapter.login_skill else "no login skill"
    return f"Institutional entry points from adapter {name}: {capability}; browser operated by agent"


def _resolve_adapter() -> InstitutionalAdapter | None:
    env_value = os.environ.get(PLUGIN_ENV_VAR, "").strip()
    if env_value:
        path, source = Path(env_value).expanduser(), PLUGIN_SOURCE_ENVIRONMENT
        if not path.is_file():
            reason = "must name a regular file" if os.path.lexists(path) else "points to a file that does not exist"
            raise InstitutionAdapterError(f"{path}: {PLUGIN_ENV_VAR} {reason}", path=str(path), source=source)
    else:
        path, source = default_adapter_path(), PLUGIN_SOURCE_DEFAULT_PATH
        if not os.path.lexists(path):
            return None
        if not path.is_file():
            raise InstitutionAdapterError(f"{path}: default adapter path is not a regular file", path=str(path), source=source)
    adapter = _import_adapter(path, source=source)
    adapter.source, adapter.path = source, str(path)
    return adapter


def _import_adapter(path: Path, *, source: str) -> InstitutionalAdapter:
    """Import one Python file as a plugin and validate what it exports (never falls back)."""
    spec = importlib.util.spec_from_file_location(_PLUGIN_MODULE_PREFIX + path.stem, path)
    if spec is None or spec.loader is None:
        raise InstitutionAdapterError(f"{path}: adapter plugin must be a Python (.py) file", path=str(path), source=source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # registered before exec so dataclasses and tracebacks resolve
    try:
        spec.loader.exec_module(module)
        adapter = getattr(module, "ADAPTER", None)
        if adapter is None:
            factory = getattr(module, "create_adapter", None)
            adapter = factory() if callable(factory) else None
    except Exception as exc:
        raise InstitutionAdapterError(f"{path}: adapter plugin failed to load ({type(exc).__name__}: {exc})", path=str(path), source=source) from exc
    if adapter is None:
        raise InstitutionAdapterError(f"{path}: adapter plugin must export ADAPTER or create_adapter()", path=str(path), source=source)
    return _validate_adapter(adapter, path=path, source=source)


def _validate_adapter(adapter: Any, *, path: Path, source: str) -> InstitutionalAdapter:
    """Light structural validation: anything the core cannot trust fails loud naming the field."""

    def reject(field: str, reason: str, value: Any = None) -> InstitutionAdapterError:
        shown = "" if value is None else f" (got {value!r})"
        return InstitutionAdapterError(f"{path}: {field}: {reason}{shown}", path=str(path), source=source)

    if not isinstance(adapter, InstitutionalAdapter):
        raise reject("ADAPTER", "must be an institutional.InstitutionalAdapter instance (subclass it)", type(adapter).__name__)
    if not isinstance(adapter.id, str) or not adapter.id.strip():
        raise reject("id", "must be a non-empty string", adapter.id)
    for field in ("label", "login_skill"):
        value = getattr(adapter, field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise reject(field, "must be None or a non-empty string", value)
    hints = adapter.browser_hints
    if isinstance(hints, str) or not isinstance(hints, Iterable):
        raise reject("browser_hints", "must be an iterable of strings", hints)
    adapter.browser_hints = tuple(hints)
    for hint in adapter.browser_hints:
        if not isinstance(hint, str) or len(hint.strip()) < 3:
            raise reject("browser_hints", "each hint must be a string of at least 3 characters", hint)
    for method in _ADAPTER_METHODS:
        if not callable(getattr(adapter, method, None)):
            raise reject(method, "must be callable")
    return adapter


def _apply_browser_hints(adapter: InstitutionalAdapter | None) -> None:
    try:
        from acquisition import set_browser_hints
    except ImportError:
        return
    set_browser_hints(adapter.browser_hints if adapter else ())


# ---------------------------------------------------------------------------
# Shared URL hygiene (vendor-generic; the gate wrappers and the public helpers below compose these)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LandingDownloadControl:
    """A discovered download control on an authenticated provider page; the parameter type of
    is_supported_authenticated_provider_pdf."""

    token: str
    href: str | None
    expected_filename: str | None
    kind: str
    label: str | None
    page_url: str | None = None
    citation_doi: str | None = None
    adapter_id: str | None = None
    source_signal: str | None = None


def _is_default_https_origin(parsed: Any) -> bool:
    """Require an HTTPS origin whose effective port is the standard 443."""
    try:
        port = parsed.port
    except ValueError:
        return False
    return bool(
        parsed.scheme.casefold() == "https"
        and parsed.hostname
        and port in (None, 443)
        and not parsed.username
        and not parsed.password
    )


def _normalized_https_origin(parsed: Any) -> tuple[str, int] | None:
    if not _is_default_https_origin(parsed):
        return None
    return (str(parsed.hostname).casefold().rstrip("."), 443)


def _is_resolved_public_https_url(url: str) -> bool:
    """A resolved public HTTPS URL with no userinfo, resolved to global IPs.

    Wraps acquisition._is_safe_public_https_url (which already performs the DNS
    global-address check and rejects localhost/.local/.internal).
    """
    from acquisition import _is_safe_public_https_url

    return _is_safe_public_https_url(url)


def _is_syntactically_public_https_url(url: str) -> bool:
    """Fast host sanity check WITHOUT DNS resolution.

    Rejects localhost/.local/.internal suffixes and literal private/loopback IPs, but
    does NOT call getaddrinfo, so tests that patch _is_resolved_public_https_url still
    catch syntactic private-host attempts without needing network.
    """
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
            return False
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and (
            address.is_loopback
            or address.is_link_local
            or address.is_private
            or address.is_reserved
            or address.is_unspecified
        ):
            return False
        return True
    except ValueError:
        return False


def _path_parameters_contain_secret(parsed: Any) -> bool:
    combined = str(parsed.path or "")
    if getattr(parsed, "params", ""):
        combined += ";" + str(parsed.params)
    from acquisition import _bounded_component_decode, _normalized_query_key, _is_secret_compact_key, _value_contains_secret_assignment

    decoded, stable = _bounded_component_decode(combined)
    if not stable:
        return True
    parameters = [
        parameter
        for segment in decoded.split("/")
        for parameter in segment.split(";")[1:]
        if parameter
    ]
    for parameter in parameters:
        key = parameter.split("=", 1)[0]
        compact, key_stable = _normalized_query_key(key)
        if not key_stable or _is_secret_compact_key(compact):
            return True
        if _value_contains_secret_assignment(parameter):
            return True
    return False


def _path_contains_secret_reference(parsed: Any) -> bool:
    combined = str(parsed.path or "")
    if getattr(parsed, "params", ""):
        combined += ";" + str(parsed.params)
    from acquisition import _bounded_component_decode, _value_contains_secret_assignment

    decoded, stable = _bounded_component_decode(combined)
    return bool(
        not stable
        or re.search(r"https?://", decoded, flags=re.I)
        or re.search(r"//[^/\s]*@", decoded)
        or _value_contains_secret_assignment(decoded)
    )


def _contains_secret_query(url: str, *, _depth: int = 0) -> bool:
    """Reject credential-bearing landing URLs, including encoded targets."""
    from acquisition import (
        _normalized_query_pairs,
        _normalized_query_key,
        _secret_query_keys,
        _value_contains_secret_assignment,
        _decode_nested_url,
    )

    try:
        parsed = urlparse(url)
        pairs, query_stable = _normalized_query_pairs(parsed.query)
    except (TypeError, ValueError):
        return True
    if not query_stable:
        return True
    if _path_parameters_contain_secret(parsed) or _path_contains_secret_reference(parsed):
        return True
    if any(not _normalized_query_key(key)[1] for key, _ in pairs):
        return True
    if _secret_query_keys(pairs):
        return True
    if parsed.fragment and _value_contains_secret_assignment(parsed.fragment):
        return True
    for _, value in pairs:
        nested_url, nested_stable = _decode_nested_url(value)
        if not nested_stable:
            return True
        if nested_url is not None:
            if _depth >= NESTED_URL_DEPTH_LIMIT:
                return True
            if _contains_secret_query(nested_url, _depth=_depth + 1):
                return True
        elif _value_contains_secret_assignment(value):
            return True
    return False


def _normalized_citation_doi(value: Any) -> str | None:
    """Normalize only a DOI value supplied in the citation itself.

    Stricter than acquire.normalize_doi (fullmatch, rejects double-encoding);
    load-bearing for the authenticated-provider DOI-equality checks and for
    building adapter entry URLs.
    """
    text = str(value or "").strip()
    text = re.sub(r"^(?:doi\s*:\s*|https?://(?:dx\.)?doi\.org/)", "", text, flags=re.I)
    decoded = unquote(text).rstrip(" .;,")
    if unquote(decoded) != decoded:
        return None
    if not re.fullmatch(r"10\.\d{4,9}/[-._;()+/:A-Za-z0-9]+", decoded, flags=re.I):
        return None
    return decoded.casefold()


# ---------------------------------------------------------------------------
# Public URL-safety primitives (for adapters whose vendor is not covered below)
# ---------------------------------------------------------------------------


def is_public_https_url(url: str) -> bool:
    """A default-port HTTPS origin without userinfo on a syntactically public host; no DNS lookup.

    Rejects localhost, ``.local``/``.internal`` suffixes and literal private, loopback, link-local,
    reserved or unspecified addresses. The core gates additionally require contains_secret_query and
    is_resolved_public_https_url; compose all three to match them on a URL the core has not checked.
    """
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return False
    return bool(_is_default_https_origin(parsed) and _is_syntactically_public_https_url(url))


def is_resolved_public_https_url(url: str) -> bool:
    """A public HTTPS URL whose host resolves (DNS) to global addresses only; the check the core gates run."""
    return _is_resolved_public_https_url(url)


def contains_secret_query(url: str) -> bool:
    """True when the path, query or fragment carries credentials, including encoded nested URLs."""
    return _contains_secret_query(url)


# ---------------------------------------------------------------------------
# Public vendor-protocol helpers (OpenAthens, Ex Libris Alma, ProQuest Ebook Central)
#
# Each helper verifies the default HTTPS origin itself, so it is safe to call on any URL,
# including a nested redirect target the core has not pre-checked. An adapter supplies only its
# own tenant, hosts, paths and IDs.
# ---------------------------------------------------------------------------

OPENATHENS_REDIRECTOR_HOST = "go.openathens.net"
ALMA_PROVIDER_SERVICE_PATH = "/view/action/uresolver.do"
ALMA_PROVIDER_SERVICE_OPERATION = "resolveService"
ALMA_PROVIDER_SERVICE_QUERY_KEYS = frozenset({"operation", "institutionid", "customerid", "packageserviceid"})
EBOOK_CENTRAL_HOST = "ebookcentral.proquest.com"
EBOOK_CENTRAL_QUERY_KEYS = frozenset({"docid", "ppg", "c"})


def _host(value: Any) -> str:
    """A host name as compared everywhere here: lower-cased, without the trailing root dot."""
    return str(value or "").casefold().rstrip(".")


def _query_pairs(query: str) -> list[tuple[str, str]] | None:
    """(normalised key, value) pairs, or None when any component fails to decode stably."""
    from acquisition import _normalized_query_key, _normalized_query_pairs

    pairs, stable = _normalized_query_pairs(query)
    if not stable:
        return None
    normalized: list[tuple[str, str]] = []
    for key, value in pairs:
        compact, key_stable = _normalized_query_key(key)
        if not key_stable:
            return None
        normalized.append((compact, value))
    return normalized


def _query_values(query: str, allowed: Iterable[str]) -> dict[str, list[str]] | None:
    """Values per key when every key decodes stably into ``allowed``; None otherwise.

    Repeats are kept so the caller can decide whether a repeated key is acceptable.
    """
    pairs = _query_pairs(query)
    if pairs is None:
        return None
    values: dict[str, list[str]] = {}
    for key, value in pairs:
        if key not in allowed:
            return None
        values.setdefault(key, []).append(value)
    return values


def _single(values: dict[str, list[str]], key: str) -> str | None:
    """The exactly-one value of ``key``; None when it is missing or repeated."""
    found = values.get(key, [])
    return found[0] if len(found) == 1 else None


def _nested_url(value: str) -> tuple[str | None, bool]:
    """The URL encoded inside a query value (however many times), and whether decoding was stable."""
    from acquisition import _decode_nested_url

    return _decode_nested_url(value)


def _path_segments(parsed: Any) -> list[str]:
    """The decoded, lower-cased, non-empty segments of a URL path."""
    return [part for part in unquote(parsed.path).casefold().split("/") if part]


def _is_safe_redirect_target(target: str, *, host: str) -> bool:
    """A redirector's nested destination: canonical, public (syntactically and by DNS), credential-free,
    and never a redirector URL on the same host (which would be a redirector chain)."""
    if target != target.strip() or "\\" in target or any(ord(character) < 32 for character in target):
        return False
    try:
        parsed = urlparse(target)
    except (TypeError, ValueError):
        return False
    if not _is_default_https_origin(parsed):
        return False
    if _host(parsed.hostname) == _host(host) and _path_segments(parsed)[:1] == ["redirector"]:
        return False
    return bool(_is_syntactically_public_https_url(target) and not _contains_secret_query(target) and _is_resolved_public_https_url(target))


def is_openathens_redirector_url(url: str, *, tenant: str, host: str = OPENATHENS_REDIRECTOR_HOST) -> bool:
    """True for ``https://<host>/redirector/<tenant>``, optionally carrying one nested ``url`` target.

    The target must be exactly one cleanly decoded canonical public HTTPS URL (checked syntactically
    and by DNS), free of credential-bearing queries, and never a redirector URL itself. Other query
    keys are left to the core's credential-hygiene gate.
    """
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return False
    if not _is_default_https_origin(parsed) or _host(parsed.hostname) != _host(host):
        return False
    if _path_segments(parsed) != ["redirector", _host(tenant)]:
        return False
    pairs = _query_pairs(parsed.query)
    if pairs is None:
        return False
    targets = [value for key, value in pairs if key == "url"]
    if not targets:
        return True
    if len(targets) != 1:
        return False
    target, stable = _nested_url(targets[0])
    return bool(stable and target is not None and _is_safe_redirect_target(target, host=host))


def openathens_entry_urls(doi: Any, *, tenant: str, host: str = OPENATHENS_REDIRECTOR_HOST) -> dict[str, str] | None:
    """``{"runtime_url": redirector entry, "recorded_url": "https://doi.org/<DOI>"}`` for a DOI, else None.

    Accepts an already-normalised DOI or any form a citation carries (``doi:`` prefix, doi.org URL);
    anything that does not normalise cleanly yields None.
    """
    normalized = _normalized_citation_doi(doi)
    if normalized is None:
        return None
    recorded_url = f"https://doi.org/{normalized}"
    return {
        "runtime_url": f"https://{host}/redirector/{tenant}?url={quote(recorded_url, safe='')}",
        "recorded_url": recorded_url,
    }


def _alma_resolver(url: str, *, resolver_host: str, resolver_path: str) -> Any:
    """The parsed Alma OpenURL resolver page of the institution, or None for anything else."""
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return None
    if not _is_default_https_origin(parsed) or parsed.params or parsed.fragment:
        return None
    if _host(parsed.hostname) != _host(resolver_host) or parsed.path != resolver_path:
        return None
    return parsed


def is_alma_resolver_url(url: str, *, resolver_host: str, resolver_path: str) -> bool:
    """True for the institution's exact ``https://<resolver_host><resolver_path>`` page, no params/fragment."""
    return _alma_resolver(url, resolver_host=resolver_host, resolver_path=resolver_path) is not None


def is_alma_provider_service_url(
    url: str,
    *,
    source_url: str,
    resolver_host: str,
    resolver_path: str,
    institution_id: str,
    customer_id: str,
) -> bool:
    """True for the one same-origin ``resolveService`` handoff offered on an accepted resolver page.

    ``source_url`` must be the institution's Alma resolver; ``url`` must share its HTTPS origin, use
    ``/view/action/uresolver.do`` with no params or fragment, carry exactly the keys ``operation``
    (``resolveService``), ``institutionId``, ``customerId`` and ``package_service_id`` once each, and
    name the institution's own IDs with a numeric package service ID.
    """
    source = _alma_resolver(source_url, resolver_host=resolver_host, resolver_path=resolver_path)
    if source is None:
        return False
    try:
        target = urlparse(url)
    except (TypeError, ValueError):
        return False
    if not _is_default_https_origin(target) or _normalized_https_origin(source) != _normalized_https_origin(target):
        return False
    if target.path != ALMA_PROVIDER_SERVICE_PATH or target.params or target.fragment:
        return False
    values = _query_values(target.query, ALMA_PROVIDER_SERVICE_QUERY_KEYS)
    if values is None or values.keys() != ALMA_PROVIDER_SERVICE_QUERY_KEYS:
        return False
    package_service_id = _single(values, "packageserviceid")
    return bool(
        package_service_id is not None
        and re.fullmatch(r"\d{1,20}", package_service_id)
        and _single(values, "operation") == ALMA_PROVIDER_SERVICE_OPERATION
        and _single(values, "institutionid") == institution_id
        and _single(values, "customerid") == customer_id
    )


def ebook_central_doc_id(url: str, *, slug: str) -> str | None:
    """The docID of the institution's stable Ebook Central reader page, or None for anything else.

    Accepts only ``https://ebookcentral.proquest.com/lib/<slug>/reader.action`` without params or
    fragment, exactly one ``docID`` of 1-12 digits, an optional ``ppg`` of 1-7 digits, an optional ``c``
    of ``[A-Za-z0-9_-]{1,32}``, and no other query key.
    """
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return None
    if not _is_default_https_origin(parsed) or _host(parsed.hostname) != EBOOK_CENTRAL_HOST:
        return None
    if parsed.path != f"/lib/{slug}/reader.action" or parsed.params or parsed.fragment:
        return None
    values = _query_values(parsed.query, EBOOK_CENTRAL_QUERY_KEYS)
    if values is None:
        return None
    doc_id = _single(values, "docid")
    if doc_id is None or not re.fullmatch(r"\d{1,12}", doc_id):
        return None
    pages, contexts = values.get("ppg", []), values.get("c", [])
    if len(pages) > 1 or (pages and not re.fullmatch(r"\d{1,7}", pages[0])):
        return None
    if len(contexts) > 1 or (contexts and not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", contexts[0])):
        return None
    return doc_id


def is_ebook_central_reader_url(url: str, *, slug: str) -> bool:
    """True for the institution's stable Ebook Central reader route (see ebook_central_doc_id)."""
    return ebook_central_doc_id(url, slug=slug) is not None


# ---------------------------------------------------------------------------
# Gate wrappers: shared safety checks around the active adapter
# ---------------------------------------------------------------------------


def _is_safe_entry_url(url: str) -> bool:
    """A resolved public HTTPS URL on the default port with no credentials anywhere."""
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return False
    return bool(_is_default_https_origin(parsed) and not _contains_secret_query(url) and _is_resolved_public_https_url(url))


def is_authenticated_landing_url(url: str) -> bool:
    """Allow the adapter's own entries: landings, resolver, redirector, reader routes.

    Publisher pages reached through one of these authenticated entry points may expose an
    explicit PDF control, but arbitrary publisher landing URLs are not accepted as initial
    authenticated-retrieval inputs. Without a configured adapter every entry is rejected
    (fail-closed); a broken configured plugin fails loud.
    """
    adapter = current_adapter()
    return bool(_is_safe_entry_url(url) and adapter.is_landing_url(url))


def is_authenticated_provider_service_url(url: str, *, source_url: str) -> bool:
    """Accept one adapter-approved same-origin full-text service handoff.

    Narrower than a publisher URL: useful only when discovered on a previously accepted
    ``source_url``, and never persisted after navigation.
    """
    adapter = current_adapter()
    if not is_authenticated_landing_url(source_url) or not _is_safe_entry_url(url):
        return False
    return bool(adapter.is_provider_service_url(url, source_url=source_url))


def is_authenticated_reader_url(url: str) -> bool:
    """The adapter's stable ebook reader route (the sole direct provider landing exception)."""
    adapter = current_adapter()
    return bool(_is_safe_entry_url(url) and adapter.is_reader_url(url))


def authenticated_entry_urls(*, doi: str | None = None, isbn: str | None = None, title: str | None = None) -> dict[str, str] | None:
    """The adapter's one fixed entitled navigation for a citation, or None.

    The DOI is normalised here so a plugin only ever embeds a canonical value. Both
    returned URLs must pass the shared safety gate and ``runtime_url`` must itself be
    an authenticated landing URL of the same adapter.
    """
    def clean(value: Any) -> str | None:
        return str(value or "").strip() or None

    entry = current_adapter().entry_urls(doi=_normalized_citation_doi(doi), isbn=clean(isbn), title=clean(title))
    if not isinstance(entry, dict):
        return None
    runtime_url, recorded_url = entry.get("runtime_url"), entry.get("recorded_url")
    if not isinstance(runtime_url, str) or not isinstance(recorded_url, str):
        return None
    if not (_is_safe_entry_url(recorded_url) and is_authenticated_landing_url(runtime_url)):
        return None
    return {"runtime_url": runtime_url, "recorded_url": recorded_url}


# ---------------------------------------------------------------------------
# Provider identity gates (vendor-generic; reuse publisher_discovery)
# ---------------------------------------------------------------------------


def _authenticated_provider_page_identity(url: str) -> tuple[str, str] | None:
    """Return a registry-backed provider and exact article identity."""
    if not _is_resolved_public_https_url(url) or _contains_secret_query(url):
        return None
    return publisher_discovery.provider_page_identity(url)


def is_supported_authenticated_provider_page_url(url: str) -> bool:
    """Gate DOM discovery to provider landing pages with implemented adapters."""
    return _authenticated_provider_page_identity(url) is not None


def _authenticated_provider_pdf_identity(url: str) -> tuple[str, str] | None:
    """Return a registry-backed provider and exact PDF identity."""
    if _contains_secret_query(url):
        return None
    return publisher_discovery.provider_pdf_identity(url)


def is_supported_authenticated_provider_pdf(
    control: LandingDownloadControl,
    *,
    citation: dict[str, Any] | None = None,
) -> bool:
    """Allow only provider attachment routes proven by the Zotero-aligned pilot.

    The zotero-generic-metadata adapter path is intentionally not automated
    here (it was a DOM-extraction branch that depended on browser state). The
    agent-driven protocol handles generic metadata discovery manually per
    references/institutional-access.md.
    """
    if control.kind != "pdf" or not control.href:
        return False
    if control.adapter_id == "zotero-generic-metadata":
        return False
    pdf_identity = _authenticated_provider_pdf_identity(control.href)
    if pdf_identity is None:
        return False
    if pdf_identity[0] in {"informit"}:
        return True
    if not control.page_url:
        return False
    page_identity = _authenticated_provider_page_identity(control.page_url)
    if not page_identity or page_identity != pdf_identity:
        return False
    declared_doi = _normalized_citation_doi(control.citation_doi)
    if declared_doi is None:
        return False
    if pdf_identity[0] in {"tandfonline", "wiley"} and declared_doi != pdf_identity[1]:
        return False
    if citation is not None:
        expected_doi = _normalized_citation_doi(citation.get("doi"))
        if expected_doi is None or expected_doi != declared_doi:
            return False
    return True
