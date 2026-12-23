"""WSU institutional URL-safety and provider-identity layer.

Pure-compute functions migrated from blackboard-downloader's reading_acquisition
layer. These gate authenticated WSU retrieval: which URLs count as legitimate
institutional entry points (WSU library landings, WSU Alma resolver, WSU
OpenAthens redirector, Ebook Central reader), and which provider pages carry
exact article/PDF identity the agent can trust during authenticated retrieval.

This module imports the shared URL-hygiene helpers from acquisition.py
(`_is_safe_public_https_url`, `_normalized_query_pairs`, `_normalized_query_key`,
`_decode_nested_url`, `_bounded_html_unescape`, `_bounded_component_decode`,
`_secret_query_keys`, `_is_secret_compact_key`, `_value_contains_secret_assignment`)
rather than duplicating them. lit-acq's versions are the strict superset.

The agent-driven authenticated retrieval protocol lives in
references/wsu-institutional-acquisition.md; this module supplies the
deterministic decisions that protocol invokes.
"""

from __future__ import annotations

import re
import socket
import ipaddress
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlparse

import publisher_discovery


# ---------------------------------------------------------------------------
# Constants (migrated from reading_acquisition.py)
# ---------------------------------------------------------------------------

EBOOK_CENTRAL_HOST = "ebookcentral.proquest.com"
EBOOK_CENTRAL_READER_PATH = "/lib/uwsau/reader.action"
EBOOK_CENTRAL_DETAIL_PATH = "/lib/uwsau/detail.action"
EBOOK_CENTRAL_QUERY_KEYS = {"docid", "ppg", "c"}
EBOOK_CENTRAL_MAX_METADATA_BYTES = 512_000
WSU_ALMA_RESOLVER_HOST = "ap02.alma.exlibrisgroup.com"
WSU_ALMA_RESOLVER_PATH = "/view/uresolver/61UWSTSYD_INST/openurl"
WSU_LIBRARY_LANDING_HOSTS = {
    "library.westernsydney.edu.au",
    "subjectguides.library.westernsydney.edu.au",
    "west-sydney-primo.hosted.exlibrisgroup.com",
    "uws.primo.exlibrisgroup.com",
}
WSU_LEGANTO_HOST = "uws.leganto.exlibrisgroup.com"
OPENATHENS_REDIRECTOR_HOST = "go.openathens.net"
OPENATHENS_REDIRECTOR_TENANTS = {
    "westernsydney.edu.au",
}
OPENATHENS_AUTOPROXY_SCHEME = (
    "https://go.openathens.net/redirector/westernsydney.edu.au?url=%u"
)
WSU_ALMA_PROVIDER_SERVICE_QUERY_KEYS = {
    "operation",
    "institutionid",
    "customerid",
    "packageserviceid",
}
WSU_ALMA_PROVIDER_SERVICE_OPERATION = "resolveService"
WSU_ALMA_PROVIDER_SERVICE_INSTITUTION = "1571"
WSU_ALMA_PROVIDER_SERVICE_CUSTOMER = "1560"
NESTED_URL_DEPTH_LIMIT = 6


@dataclass(frozen=True)
class LandingDownloadControl:
    """A discovered download control on an authenticated provider page.

    Migrated verbatim from reading_acquisition.py; it is the parameter type of
    is_supported_authenticated_provider_pdf and the stream variant.
    """

    token: str
    href: str | None
    expected_filename: str | None
    kind: str
    label: str | None
    page_url: str | None = None
    citation_doi: str | None = None
    adapter_id: str | None = None
    source_signal: str | None = None


# ---------------------------------------------------------------------------
# URL-hygiene helpers missing from acquisition.py (migrated, reuse acquire's shared)
# ---------------------------------------------------------------------------

# These four are not present in acquisition.py and are load-bearing for the WSU
# authenticated-URL gates. They build on acquisition.py's shared helpers.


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

    Mirrors blackboard-downloader's url_policy._safe_https_host: rejects
    localhost/.local/.internal suffixes and literal private/loopback IPs, but
    does NOT call getaddrinfo. Use this for gates that run before the resolved
    (DNS-checked) gate, so tests that patch _is_resolved_public_https_url still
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
    )
    from acquisition import _decode_nested_url

    try:
        parsed = urlparse(url)
        pairs, query_stable = _normalized_query_pairs(parsed.query)
    except (TypeError, ValueError):
        return True
    if not query_stable:
        return True
    if (
        _path_parameters_contain_secret(parsed)
        or _path_contains_secret_reference(parsed)
    ):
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


# ---------------------------------------------------------------------------
# Canonical provider path + DOI normalization (migrated)
# ---------------------------------------------------------------------------


def _canonical_provider_path(path: str) -> str | None:
    """Fully decode and reject ambiguous or traversal-capable provider paths."""
    from acquisition import _bounded_html_unescape

    html_normalized, stable = _bounded_html_unescape(path)
    decoded = unquote(html_normalized)
    if (
        not stable
        or unquote(decoded) != decoded
        or not decoded.startswith("/")
        or "%" in decoded
        or "\\" in decoded
        or "?" in decoded
        or "#" in decoded
        or any(ord(character) < 32 for character in decoded)
    ):
        return None
    segments = decoded.split("/")[1:]
    if not segments or any(segment in {"", ".", ".."} for segment in segments):
        return None
    return decoded


def _normalized_citation_doi(value: Any) -> str | None:
    """Normalize only a DOI value supplied in the citation itself.

    Stricter than acquire.normalize_doi (fullmatch, rejects double-encoding);
    load-bearing for the WSU authenticated-provider DOI-equality checks.
    """
    text = str(value or "").strip()
    text = re.sub(
        r"^(?:doi\s*:\s*|https?://(?:dx\.)?doi\.org/)",
        "",
        text,
        flags=re.I,
    )
    decoded = unquote(text).rstrip(" .;,")
    if unquote(decoded) != decoded:
        return None
    if not re.fullmatch(
        r"10\.\d{4,9}/[-._;()+/:A-Za-z0-9]+",
        decoded,
        flags=re.I,
    ):
        return None
    return decoded.casefold()


# ---------------------------------------------------------------------------
# WSU Alma resolver + Ebook Central + OpenAthens redirector gates
# ---------------------------------------------------------------------------


def _is_wsu_alma_resolver_url(parsed: Any) -> bool:
    return bool(
        _is_default_https_origin(parsed)
        and (parsed.hostname or "").casefold().rstrip(".") == WSU_ALMA_RESOLVER_HOST
        and parsed.path == WSU_ALMA_RESOLVER_PATH
        and not parsed.params
        and not parsed.fragment
    )


def _ebook_central_reader_doc_id(url: str, *, strict_query: bool = True) -> str | None:
    """Recognize only WSU's stable Ebook Central reader route."""
    from acquisition import _normalized_query_pairs, _normalized_query_key

    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return None
    if (
        not _is_default_https_origin(parsed)
        or (parsed.hostname or "").casefold().rstrip(".") != EBOOK_CENTRAL_HOST
        or parsed.path != EBOOK_CENTRAL_READER_PATH
        or parsed.username
        or parsed.password
        or parsed.params
        or parsed.fragment
    ):
        return None
    pairs, query_stable = _normalized_query_pairs(parsed.query)
    if not query_stable:
        return None
    normalized_pairs: list[tuple[str, str]] = []
    for key, value in pairs:
        normalized_key, stable = _normalized_query_key(key)
        if not stable:
            return None
        if strict_query and normalized_key not in EBOOK_CENTRAL_QUERY_KEYS:
            return None
        normalized_pairs.append((normalized_key, value))

    def values(key: str) -> list[str]:
        return [value for candidate_key, value in normalized_pairs if candidate_key == key]

    doc_ids = values("docid")
    if len(doc_ids) != 1 or not re.fullmatch(r"\d{1,12}", doc_ids[0]):
        return None
    page_values = values("ppg")
    if len(page_values) > 1 or (page_values and not re.fullmatch(r"\d{1,7}", page_values[0])):
        return None
    context_values = values("c")
    if len(context_values) > 1 or (
        context_values and not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", context_values[0])
    ):
        return None
    return doc_ids[0]


def is_ebook_central_reader_url(url: str) -> bool:
    return bool(
        _is_resolved_public_https_url(url)
        and not _contains_secret_query(url)
        and _ebook_central_reader_doc_id(url)
    )


def _is_approved_openathens_redirector(parsed: Any) -> bool:
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host != OPENATHENS_REDIRECTOR_HOST:
        return False
    path_parts = [
        part for part in unquote(parsed.path).casefold().split("/") if part
    ]
    return (
        len(path_parts) == 2
        and path_parts[0] == "redirector"
        and path_parts[1] in OPENATHENS_REDIRECTOR_TENANTS
    )


def _openathens_redirect_target_is_safe(parsed: Any) -> bool:
    from acquisition import (
        _normalized_query_pairs,
        _normalized_query_key,
        _decode_nested_url,
    )

    pairs, query_stable = _normalized_query_pairs(parsed.query)
    if not query_stable:
        return False
    target_values = [
        value
        for key, value in pairs
        if _normalized_query_key(key) == ("url", True)
    ]
    if not target_values:
        return True
    if len(target_values) != 1:
        return False
    target, target_stable = _decode_nested_url(target_values[0])
    if not target_stable or target is None:
        return False
    if (
        target != target.strip()
        or "\\" in target
        or any(ord(character) < 32 for character in target)
    ):
        return False
    try:
        target_parsed = urlparse(target)
    except (TypeError, ValueError):
        return False
    if not _is_default_https_origin(target_parsed):
        return False
    if _is_approved_openathens_redirector(target_parsed):
        return False
    # Syntactic host sanity (no DNS, not patched in tests) before the resolved
    # gate, mirroring blackboard-downloader's two-stage guard.
    if not _is_syntactically_public_https_url(target):
        return False
    if _contains_secret_query(target):
        return False
    return _is_resolved_public_https_url(target)


def is_authenticated_landing_url(url: str) -> bool:
    """Allow institution-owned entries and one exact WSU provider route.

    Publisher pages reached through one of these authenticated entry points may
    expose an explicit PDF control, but arbitrary publisher landing URLs are not
    accepted as initial authenticated-retrieval inputs. Ebook Central's stable
    WSU reader route is the sole direct provider exception.
    """
    if not _is_resolved_public_https_url(url):
        return False
    parsed = urlparse(url)
    if not _is_default_https_origin(parsed) or _contains_secret_query(url):
        return False
    if _ebook_central_reader_doc_id(url):
        return True
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in WSU_LIBRARY_LANDING_HOSTS or host == WSU_LEGANTO_HOST:
        return True
    if _is_approved_openathens_redirector(parsed):
        return _openathens_redirect_target_is_safe(parsed)
    if host == WSU_ALMA_RESOLVER_HOST:
        return _is_wsu_alma_resolver_url(parsed)
    return False


def is_wsu_alma_provider_service_url(url: str, *, source_url: str) -> bool:
    """Accept one same-origin WSU Alma full-text service handoff.

    The service URL is intentionally narrower than a normal publisher URL. It
    is useful only when discovered on a previously accepted WSU Alma resolver
    page, and it is never persisted after navigation.
    """
    from acquisition import _normalized_query_pairs, _normalized_query_key

    if not is_authenticated_landing_url(source_url):
        return False
    if not _is_resolved_public_https_url(url) or _contains_secret_query(url):
        return False
    try:
        source = urlparse(source_url)
        target = urlparse(url)
    except (TypeError, ValueError):
        return False
    source_origin = _normalized_https_origin(source)
    target_origin = _normalized_https_origin(target)
    if (
        not _is_wsu_alma_resolver_url(source)
        or source_origin is None
        or source_origin != target_origin
        or target.path != "/view/action/uresolver.do"
        or target.params
        or target.fragment
    ):
        return False
    pairs, query_stable = _normalized_query_pairs(target.query)
    if not query_stable:
        return False
    normalized_keys: list[str] = []
    for key, _ in pairs:
        normalized_key, key_stable = _normalized_query_key(key)
        if (
            not key_stable
            or normalized_key not in WSU_ALMA_PROVIDER_SERVICE_QUERY_KEYS
        ):
            return False
        normalized_keys.append(normalized_key)
    if (
        len(normalized_keys) != len(WSU_ALMA_PROVIDER_SERVICE_QUERY_KEYS)
        or set(normalized_keys) != WSU_ALMA_PROVIDER_SERVICE_QUERY_KEYS
    ):
        return False

    def single_value(key: str) -> str | None:
        normalized_key = re.sub(r"[^a-z0-9]", "", key.casefold())
        values = [
            value
            for candidate_key, value in pairs
            if _normalized_query_key(candidate_key) == (normalized_key, True)
        ]
        return values[0] if len(values) == 1 else None

    package_service_id = single_value("package_service_id")
    return bool(
        single_value("operation") == WSU_ALMA_PROVIDER_SERVICE_OPERATION
        and single_value("institutionId") == WSU_ALMA_PROVIDER_SERVICE_INSTITUTION
        and single_value("customerId") == WSU_ALMA_PROVIDER_SERVICE_CUSTOMER
        and package_service_id
        and re.fullmatch(r"\d{1,20}", package_service_id)
    )


def openathens_autoproxy_urls(
    citation: dict[str, Any],
) -> tuple[str, str] | None:
    """Build one fixed WSU OpenAthens navigation from a citation DOI."""
    doi = _normalized_citation_doi(citation.get("doi"))
    if doi is None:
        return None
    target_url = f"https://doi.org/{doi}"
    runtime_url = OPENATHENS_AUTOPROXY_SCHEME.replace(
        "%u",
        quote(target_url, safe=""),
    )
    if not is_authenticated_landing_url(runtime_url):
        return None
    return target_url, runtime_url


# ---------------------------------------------------------------------------
# Provider identity gates (reuse publisher_discovery)
# ---------------------------------------------------------------------------


def _authenticated_provider_page_identity(
    url: str,
) -> tuple[str, str] | None:
    """Return a registry-backed provider and exact article identity."""
    if (
        not _is_resolved_public_https_url(url)
        or _contains_secret_query(url)
    ):
        return None
    return publisher_discovery.provider_page_identity(url)


def is_supported_authenticated_provider_page_url(url: str) -> bool:
    """Gate DOM discovery to provider landing pages with implemented adapters."""
    return _authenticated_provider_page_identity(url) is not None


def _authenticated_provider_pdf_identity(
    url: str,
) -> tuple[str, str] | None:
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
    here (it was a DOM-extraction branch in blackboard-downloader that depended
    on browser state). The agent-driven protocol handles generic metadata
    discovery manually per references/wsu-institutional-acquisition.md.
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
    if (
        pdf_identity[0] in {"tandfonline", "wiley"}
        and declared_doi != pdf_identity[1]
    ):
        return False
    if citation is not None:
        expected_doi = _normalized_citation_doi(citation.get("doi"))
        if expected_doi is None or expected_doi != declared_doi:
            return False
    return True


