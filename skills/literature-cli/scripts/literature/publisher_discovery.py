from __future__ import annotations

import ipaddress
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import InitVar, dataclass
from html import unescape as html_unescape
from typing import Any, Protocol, runtime_checkable
from urllib.parse import (
    ParseResult,
    parse_qsl,
    unquote,
    urljoin,
    urlparse,
    urlunparse,
)

DOI_PATTERN = re.compile(r"^10\.\d{4,9}/[-._;()+/:a-z0-9]+$", re.IGNORECASE)
DNS_LABEL_PATTERN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$",
    re.IGNORECASE,
)
GENERIC_SOURCE_SIGNALS = (
    "citation_pdf_url",
    "application_pdf_link",
    "embed",
)
AUTH_PATH_SEGMENTS = {
    "auth",
    "authorize",
    "callback",
    "login",
    "logout",
    "oauth",
    "oauth2",
    "saml",
    "signin",
    "sign-in",
    "sso",
}
AUTH_QUERY_KEYS = {
    "assertion",
    "callback",
    "code",
    "redirect_uri",
    "returnurl",
    "samlresponse",
    "state",
    "ticket",
}
PRIVATE_HOST_SUFFIXES = (
    ".home",
    ".internal",
    ".lan",
    ".local",
    ".localhost",
)
MAX_URL_DECODE_ROUNDS = 6
MAX_EVIDENCE_URL_LENGTH = 8_192
MAX_METADATA_DOI_VALUES = 8
MAX_SIGNAL_VALUES_PER_KIND = 12
MAX_GENERIC_CANDIDATES = 6
SECRET_QUERY_KEYS = {
    "accesstoken",
    "apikey",
    "assertion",
    "auth",
    "authorization",
    "clientsecret",
    "code",
    "credential",
    "idtoken",
    "jwt",
    "key",
    "nonce",
    "oauthsignature",
    "oauthtoken",
    "password",
    "refreshtoken",
    "relaystate",
    "samlrequest",
    "samlresponse",
    "secret",
    "session",
    "sessionid",
    "sig",
    "signature",
    "state",
    "ticket",
    "token",
}
SECRET_QUERY_KEY_MARKERS = {
    "accesstoken",
    "apikey",
    "authcode",
    "clientsecret",
    "codeverifier",
    "credential",
    "csrf",
    "idtoken",
    "oauth",
    "password",
    "privatekey",
    "refreshtoken",
    "relaystate",
    "saml",
    "secret",
    "session",
    "signature",
    "ticket",
    "token",
    "xsrf",
}


def normalize_doi(value: object) -> str | None:
    """Return a conservative lower-case DOI, or ``None`` for non-DOI input."""
    text = str(value or "").strip()
    if len(text) > 512:
        return None
    text = re.sub(r"^doi\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"^https?://(?:dx\.)?doi\.org/",
        "",
        text,
        flags=re.IGNORECASE,
    )
    try:
        text = unquote(text)
    except ValueError:
        return None
    text = text.strip().rstrip(".,;")
    if not DOI_PATTERN.fullmatch(text):
        return None
    return text.lower()


def _decoded_path_without_traversal(path: str) -> str | None:
    decoded = str(path or "")
    for _ in range(MAX_URL_DECODE_ROUNDS):
        try:
            next_value = unquote(decoded)
        except ValueError:
            return None
        if next_value == decoded:
            break
        decoded = next_value
    else:
        return None

    if (
        "\x00" in decoded
        or "\\" in decoded
        or any(ord(character) < 32 for character in decoded)
    ):
        return None
    if any(segment in {".", ".."} for segment in decoded.split("/")):
        return None
    return decoded


def _bounded_decode(value: object) -> str | None:
    decoded = str(value or "")
    for _ in range(MAX_URL_DECODE_ROUNDS):
        try:
            next_value = html_unescape(unquote(decoded))
        except ValueError:
            return None
        if next_value == decoded:
            return decoded
        decoded = next_value
    try:
        return decoded if html_unescape(unquote(decoded)) == decoded else None
    except ValueError:
        return None


def _normalized_query_key(key: str) -> str | None:
    decoded = _bounded_decode(key)
    if decoded is None:
        return None
    return re.sub(
        r"[^a-z0-9]",
        "",
        unicodedata.normalize("NFKC", decoded).casefold(),
    )


def _query_is_stable_and_non_secret(query: str) -> bool:
    normalized = _bounded_decode(query)
    if normalized is None:
        return False
    try:
        pairs = parse_qsl(
            normalized,
            keep_blank_values=True,
            max_num_fields=256,
        )
    except ValueError:
        return False
    for raw_key, raw_value in pairs:
        key = _normalized_query_key(raw_key)
        if (
            key is None
            or key in SECRET_QUERY_KEYS
            or key.startswith(("xamz", "xgoog"))
            or any(marker in key for marker in SECRET_QUERY_KEY_MARKERS)
        ):
            return False
        value = _bounded_decode(raw_value)
        if value is None:
            return False
        compact_value = re.sub(r"\s+", "", value).casefold()
        if re.search(
            r"(?:^|[?&;])(?:token|session|signature|code|state)=",
            compact_value,
        ):
            return False
    return True


def _canonical_exact_provider_path(path: str) -> str | None:
    html_normalized = str(path or "")
    for _ in range(MAX_URL_DECODE_ROUNDS):
        next_value = html_unescape(html_normalized)
        if next_value == html_normalized:
            break
        html_normalized = next_value
    else:
        return None
    try:
        decoded = unquote(html_normalized)
    except ValueError:
        return None
    if (
        unquote(decoded) != decoded
        or not decoded.startswith("/")
        or "%" in decoded
        or "\\" in decoded
        or "?" in decoded
        or "#" in decoded
        or any(ord(character) < 32 for character in decoded)
    ):
        return None
    segments = decoded.split("/")[1:]
    if not segments or any(
        segment in {"", ".", ".."}
        for segment in segments
    ):
        return None
    return decoded


def _safe_public_https_parts(url: str) -> tuple[str, int, str] | None:
    if not isinstance(url, str) or len(url) > MAX_EVIDENCE_URL_LENGTH:
        return None
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except (TypeError, ValueError):
        return None

    if (
        parsed.scheme.lower() != "https"
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not _query_is_stable_and_non_secret(parsed.query)
    ):
        return None
    if (
        host == "localhost"
        or host.endswith(PRIVATE_HOST_SUFFIXES)
        or "." not in host
        or len(host) > 253
        or any(
            not DNS_LABEL_PATTERN.fullmatch(label)
            for label in host.split(".")
        )
    ):
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        # Literal IPs are never acceptable, even if globally routable.
        return None

    decoded_path = _decoded_path_without_traversal(parsed.path)
    if decoded_path is None:
        return None
    path_segments = {
        segment.casefold()
        for segment in decoded_path.split("/")
        if segment
    }
    if path_segments.intersection(AUTH_PATH_SEGMENTS):
        return None

    try:
        query_keys = {
            key.casefold()
            for key, _ in parse_qsl(parsed.query, keep_blank_values=True)
        }
    except ValueError:
        return None
    if query_keys.intersection(AUTH_QUERY_KEYS):
        return None

    return host, 443, decoded_path


def is_safe_runtime_url(url: str) -> bool:
    """Check the fail-closed URL boundary for a passive browser GET."""
    return _safe_public_https_parts(url) is not None


def _origin(url: str) -> tuple[str, int] | None:
    parts = _safe_public_https_parts(url)
    if parts is None:
        return None
    return parts[0], parts[1]


def resolve_safe_pdf_url(
    page_url: str,
    candidate_url: str,
    *,
    allow_cross_origin_hosts: Sequence[str] = (),
) -> str | None:
    """Resolve a passive candidate and enforce same-origin by default."""
    if _safe_public_https_parts(page_url) is None:
        return None
    try:
        resolved = urljoin(page_url, str(candidate_url or "").strip())
        parsed = urlparse(resolved)
    except (TypeError, ValueError):
        return None
    if _safe_public_https_parts(resolved) is None:
        return None

    page_origin = _origin(page_url)
    candidate_origin = _origin(resolved)
    allowed_hosts = {
        str(host or "").lower().rstrip(".")
        for host in allow_cross_origin_hosts
        if host
    }
    if (
        page_origin is None
        or candidate_origin is None
        or (
            candidate_origin != page_origin
            and candidate_origin[0] not in allowed_hosts
        )
    ):
        return None

    # URL fragments are not sent to the server and must not affect deduplication.
    return urlunparse(parsed._replace(fragment=""))


@dataclass(frozen=True)
class PageEvidence:
    """Bounded DOM evidence collected without clicking or submitting anything."""

    page_url: str
    citation_doi: str
    metadata_dois: tuple[str, ...] = ()
    citation_pdf_urls: tuple[str, ...] = ()
    application_pdf_links: tuple[str, ...] = ()
    embed_urls: tuple[str, ...] = ()
    candidate_requires_post: bool = False
    candidate_requires_form_submission: bool = False
    candidate_drm_restricted: bool = False

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        citation_doi: str,
    ) -> PageEvidence:
        def values(
            name: str,
            *,
            limit: int = MAX_SIGNAL_VALUES_PER_KIND,
        ) -> tuple[str, ...]:
            raw = payload.get(name, ())
            if isinstance(raw, str):
                raw = (raw,)
            if not isinstance(raw, (list, tuple)):
                return ()
            return tuple(
                str(value).strip()
                for value in raw[:limit]
                if (
                    str(value or "").strip()
                    and len(str(value).strip()) <= MAX_EVIDENCE_URL_LENGTH
                )
            )

        return cls(
            page_url=str(payload.get("page_url") or "").strip(),
            citation_doi=citation_doi,
            metadata_dois=values(
                "metadata_dois",
                limit=MAX_METADATA_DOI_VALUES,
            ),
            citation_pdf_urls=values("citation_pdf_urls"),
            application_pdf_links=values("application_pdf_links"),
            embed_urls=values("embed_urls"),
            candidate_requires_post=bool(payload.get("candidate_requires_post")),
            candidate_requires_form_submission=bool(
                payload.get("candidate_requires_form_submission")
            ),
            candidate_drm_restricted=bool(
                payload.get("candidate_drm_restricted")
            ),
        )


@dataclass(frozen=True)
class PdfCandidate:
    """A validated candidate whose retrieval URL remains runtime-only."""

    adapter_id: str
    page_identity: str
    source_signal: str
    transport: str
    retrieval_url: InitVar[str]
    provider_profile: str | None = None
    translator_id: str | None = None
    translator_label: str | None = None
    translator_last_updated: str | None = None
    runtime_only: bool = True

    def __post_init__(self, retrieval_url: str) -> None:
        object.__setattr__(self, "_runtime_url", retrieval_url)

    @property
    def runtime_url(self) -> str:
        return str(self.__dict__["_runtime_url"])

    def to_manifest(self) -> dict[str, object]:
        """Return only durable provenance; never serialize the signed URL."""
        return {
            "adapter_id": self.adapter_id,
            "page_identity": self.page_identity,
            "source_signal": self.source_signal,
            "transport": self.transport,
            "provider_profile": self.provider_profile,
            "translator_id": self.translator_id,
            "translator_label": self.translator_label,
            "translator_last_updated": self.translator_last_updated,
            "runtime_only": self.runtime_only,
        }


@runtime_checkable
class PublisherProbe(Protocol):
    adapter_id: str

    def discover(self, page: PageEvidence) -> Sequence[PdfCandidate]:
        """Return safe passive candidates without downloading or mutating state."""


@dataclass(frozen=True)
class StrictProviderRoute:
    """Exact landing/PDF routes already proven by the institutional pilot."""

    provider_id: str
    host_pattern: re.Pattern[str]
    page_path_pattern: re.Pattern[str]
    pdf_path_pattern: re.Pattern[str]
    identity_case: str = "lower"
    browser_stream: bool = False
    pdf_query_policy: str = "non_secret"

    def matches_host(self, host: str) -> bool:
        return self.host_pattern.fullmatch(host) is not None

    def identity(self, match: re.Match[str]) -> str:
        value = match.group(1)
        return value.upper() if self.identity_case == "upper" else value.casefold()


STRICT_PROVIDER_ROUTES: tuple[StrictProviderRoute, ...] = (
    # Springer Link route removed: PDF discovery now handled by
    # observed publisher controls and explicit scholarly metadata.
    StrictProviderRoute(
        provider_id="informit",
        host_pattern=re.compile(r"search\.informit\.org", re.IGNORECASE),
        page_path_pattern=re.compile(
            r"/doi/(?:(?:abs|full)/)?"
            r"(10\.3316/(?:informit|aeipt)\.\d+)",
            re.IGNORECASE,
        ),
        pdf_path_pattern=re.compile(
            r"/doi/(?:pdf|epdf|pdfplus)/"
            r"(10\.3316/(?:informit|aeipt)\.\d+)",
            re.IGNORECASE,
        ),
    ),
    StrictProviderRoute(
        provider_id="tandfonline",
        host_pattern=re.compile(r"www\.tandfonline\.com", re.IGNORECASE),
        page_path_pattern=re.compile(
            r"/doi/(?:full|abs)/"
            r"(10\.\d{4,9}/[-._;()+:A-Za-z0-9]+)",
            re.IGNORECASE,
        ),
        pdf_path_pattern=re.compile(
            r"/doi/(?:pdf|epdf)/"
            r"(10\.\d{4,9}/[-._;()+:A-Za-z0-9]+)",
            re.IGNORECASE,
        ),
        browser_stream=True,
    ),
    StrictProviderRoute(
        provider_id="wiley",
        host_pattern=re.compile(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)?"
            r"onlinelibrary\.wiley\.com",
            re.IGNORECASE,
        ),
        page_path_pattern=re.compile(
            r"/doi/(10\.\d{4,9}/[-._;()+:A-Za-z0-9]+)",
            re.IGNORECASE,
        ),
        pdf_path_pattern=re.compile(
            r"/doi/(?:pdfdirect|pdf|epdf)/"
            r"(10\.\d{4,9}/[-._;()+:A-Za-z0-9]+)",
            re.IGNORECASE,
        ),
        browser_stream=True,
    ),
    StrictProviderRoute(
        provider_id="sciencedirect",
        host_pattern=re.compile(r"www\.sciencedirect\.com", re.IGNORECASE),
        page_path_pattern=re.compile(
            r"/science/article/pii/([A-Za-z0-9]{10,32})",
        ),
        pdf_path_pattern=re.compile(
            r"/science/article/pii/([A-Za-z0-9]{10,32})/pdfft",
        ),
        identity_case="upper",
        browser_stream=True,
        pdf_query_policy="sciencedirect_bounded",
    ),
)


def _strict_provider_url_parts(
    url: str,
) -> tuple[ParseResult, str, str] | None:
    if _safe_public_https_parts(url) is None:
        return None
    try:
        parsed = urlparse(url)
    except (TypeError, ValueError):
        return None
    if parsed.params or parsed.fragment:
        return None
    path = _canonical_exact_provider_path(parsed.path)
    if path is None:
        return None
    host = (parsed.hostname or "").casefold().rstrip(".")
    return parsed, host, path


def _sciencedirect_pdf_query_is_bounded(query: str) -> bool:
    normalized = _bounded_decode(query)
    if normalized is None:
        return False
    try:
        pairs = parse_qsl(
            normalized,
            keep_blank_values=True,
            max_num_fields=5,
        )
    except ValueError:
        return False
    if len(pairs) > 4:
        return False
    values: dict[str, str] = {}
    for raw_key, value in pairs:
        key = _normalized_query_key(raw_key)
        if (
            key is None
            or key in values
            or key not in {"download", "isdtmredir", "md5", "pid"}
        ):
            return False
        values[key] = value
    if (
        "download" in values
        and values["download"].casefold() not in {"1", "true"}
    ):
        return False
    if (
        "isdtmredir" in values
        and values["isdtmredir"].casefold() not in {"y", "true"}
    ):
        return False
    if (
        "md5" in values
        and not re.fullmatch(r"[A-Fa-f0-9]{16,64}", values["md5"])
    ):
        return False
    if (
        "pid" in values
        and not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", values["pid"])
    ):
        return False
    return ("md5" in values) == ("pid" in values)


def provider_page_identity(url: str) -> tuple[str, str] | None:
    """Return the provider id and exact DOI/PII for a proven landing route."""
    parts = _strict_provider_url_parts(url)
    if parts is None:
        return None
    parsed, host, path = parts
    if not _query_is_stable_and_non_secret(parsed.query):
        return None
    for route in STRICT_PROVIDER_ROUTES:
        if not route.matches_host(host):
            continue
        match = route.page_path_pattern.fullmatch(path)
        if match is not None:
            return route.provider_id, route.identity(match)
    return None


def provider_pdf_identity(url: str) -> tuple[str, str] | None:
    """Return the provider id and exact DOI/PII for a proven PDF route."""
    parts = _strict_provider_url_parts(url)
    if parts is None:
        return None
    parsed, host, path = parts
    for route in STRICT_PROVIDER_ROUTES:
        if not route.matches_host(host):
            continue
        match = route.pdf_path_pattern.fullmatch(path)
        if match is None:
            continue
        if route.pdf_query_policy == "sciencedirect_bounded":
            if not _sciencedirect_pdf_query_is_bounded(parsed.query):
                return None
        elif not _query_is_stable_and_non_secret(parsed.query):
            return None
        return route.provider_id, route.identity(match)
    return None


def provider_allows_browser_stream(provider_id: str) -> bool:
    normalized = str(provider_id or "").strip().casefold()
    return any(
        route.provider_id == normalized and route.browser_stream
        for route in STRICT_PROVIDER_ROUTES
    )


@dataclass(frozen=True)
class ProviderProfile:
    """Registry metadata for a platform family; not an access allowlist."""

    profile_id: str
    host_suffixes: tuple[str, ...]
    zotero_translator_labels: tuple[str, ...]
    transport: str = "browser_get"
    special_handling: str | None = None

    def matches(self, page_url: str) -> bool:
        parts = _safe_public_https_parts(page_url)
        if parts is None:
            return False
        host = parts[0]
        return any(
            host == suffix or host.endswith("." + suffix)
            for suffix in self.host_suffixes
        )


PROVIDER_PROFILES: tuple[ProviderProfile, ...] = (
    ProviderProfile(
        "springer-link",
        ("link.springer.com",),
        ("Springer Link",),
    ),
    ProviderProfile(
        "atypon-journals",
        (
            "tandfonline.com",
            "pubs.acs.org",
            "journals.sagepub.com",
        ),
        ("Atypon Journals", "Taylor & Francis Online"),
    ),
    ProviderProfile(
        "informit",
        ("search.informit.org",),
        ("Informit",),
    ),
    ProviderProfile(
        "wiley-online-library",
        ("onlinelibrary.wiley.com",),
        ("Wiley Online Library",),
    ),
    ProviderProfile(
        "sciencedirect",
        ("sciencedirect.com",),
        ("ScienceDirect",),
        special_handling="viewer_or_pdfft",
    ),
    ProviderProfile(
        "ieee-xplore",
        ("ieeexplore.ieee.org",),
        ("IEEE Xplore",),
        special_handling="viewer_or_stamp",
    ),
    ProviderProfile(
        "jstor",
        ("jstor.org",),
        ("JSTOR",),
    ),
    ProviderProfile(
        "ebsco",
        ("ebscohost.com", "research.ebsco.com"),
        ("EBSCOhost",),
        special_handling="authenticated_viewer",
    ),
    ProviderProfile(
        "ebook-central",
        ("ebookcentral.proquest.com",),
        ("ProQuest Ebook Central",),
        special_handling="page_range_export",
    ),
)


def match_provider_profile(page_url: str) -> ProviderProfile | None:
    matches = tuple(
        profile
        for profile in PROVIDER_PROFILES
        if profile.matches(page_url)
    )
    if len(matches) != 1:
        return None
    return matches[0]


@dataclass(frozen=True)
class GenericMetadataProbe:
    """Zotero-aligned generic probe for passive PDF metadata and DOM links."""

    adapter_id: str = "zotero-generic-metadata"

    def discover(self, page: PageEvidence) -> tuple[PdfCandidate, ...]:
        if (
            page.candidate_requires_post
            or page.candidate_requires_form_submission
            or page.candidate_drm_restricted
            or _safe_public_https_parts(page.page_url) is None
        ):
            return ()

        citation_doi = normalize_doi(page.citation_doi)
        metadata_dois = {
            normalized
            for raw in page.metadata_dois[:MAX_METADATA_DOI_VALUES]
            if (normalized := normalize_doi(raw)) is not None
        }
        if (
            citation_doi is None
            or len(metadata_dois) != 1
            or citation_doi not in metadata_dois
        ):
            return ()

        profile = match_provider_profile(page.page_url)
        profile_id = profile.profile_id if profile else None
        candidates: list[PdfCandidate] = []
        seen: set[str] = set()
        sources = (
            ("citation_pdf_url", page.citation_pdf_urls),
            ("application_pdf_link", page.application_pdf_links),
            ("embed", page.embed_urls),
        )
        for source_signal, urls in sources:
            for raw_url in urls[:MAX_SIGNAL_VALUES_PER_KIND]:
                runtime_url = resolve_safe_pdf_url(page.page_url, raw_url)
                if runtime_url is None or runtime_url in seen:
                    continue
                seen.add(runtime_url)
                candidates.append(
                    PdfCandidate(
                        adapter_id=self.adapter_id,
                        page_identity=f"doi:{citation_doi}",
                        source_signal=source_signal,
                        transport="browser_get",
                        retrieval_url=runtime_url,
                        provider_profile=profile_id,
                    )
                )
                if len(candidates) >= MAX_GENERIC_CANDIDATES:
                    return tuple(candidates)
        return tuple(candidates)


GENERIC_METADATA_PROBE = GenericMetadataProbe()


def discover_generic_pdf_candidates(
    page: PageEvidence,
) -> tuple[PdfCandidate, ...]:
    return GENERIC_METADATA_PROBE.discover(page)
