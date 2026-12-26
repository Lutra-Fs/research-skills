"""Stdlib-only primitives shared by every literature-cli module.

Single source of truth for DOI normalisation, public-HTTPS URL safety (syntactic and
DNS-resolved), credential-hygiene checks and output redaction, and file hashing.
``acquisition``, ``institutional``, ``publisher_discovery``, ``workflows``, ``store`` and
``cli`` import these public names instead of reaching into each other's private helpers.
This module imports nothing from its siblings.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import unicodedata
from html import unescape as html_unescape
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlparse

URL_COMPONENT_DECODE_LIMIT = 6
NESTED_URL_DEPTH_LIMIT = 6
MAX_QUERY_FIELDS = 256
MAX_DOI_LENGTH = 512

DNS_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
PRIVATE_HOST_SUFFIXES = (".home", ".internal", ".lan", ".local", ".localhost")
_DOI_PREFIX_PATTERN = re.compile(r"^(?:doi\s*:\s*|https?://(?:dx\.)?doi\.org/)", re.IGNORECASE)
_LENIENT_DOI_PATTERN = re.compile(r"10\.\d{4,9}/\S+", re.IGNORECASE)
_STRICT_DOI_PATTERN = re.compile(r"10\.\d{4,9}/[-._;()+/:A-Za-z0-9]+")

# Query keys that always carry a credential, whatever the host: the union of every key set the
# acquisition, institutional and publisher-discovery gates ever rejected.
ALWAYS_SECRET_QUERY_KEYS = frozenset({
    "accesstoken", "apikey", "assertion", "auth", "authorization", "awsaccesskeyid", "clientsecret",
    "code", "credential", "googleaccessid", "idtoken", "jwt", "key", "keypairid", "nonce",
    "oauthsignature", "oauthtoken", "oauthverifier", "password", "passwd", "refreshtoken", "relaystate",
    "samlart", "samlrequest", "samlresponse", "secret", "session", "sessionid", "sharedaccesssignature",
    "sig", "sigalg", "signature", "state", "subscriptionkey", "ticket", "token",
})
# Substrings that mark a compound key as secret (``session_token``, ``x_amz_signature`` ...).
COMPOUND_SECRET_MARKERS = frozenset({
    "accesstoken", "apikey", "assertion", "authorization", "authcode", "clientsecret", "codeverifier",
    "cookie", "credential", "csrf", "devicecode", "idtoken", "jwt", "nonce", "oauth", "password", "passwd",
    "privatekey", "refreshtoken", "relaystate", "saml", "secret", "sessid", "session",
    "sharedaccesssignature", "signature", "subscriptionkey", "ticket", "token", "usercode", "xsrf",
})
# Query keys that mark an authentication flow rather than a credential; publisher discovery rejects
# them on top of ALWAYS_SECRET_QUERY_KEYS, while redaction keeps them (they route, they do not grant).
AUTH_QUERY_KEYS = frozenset({
    "assertion", "callback", "code", "redirect_uri", "returnurl", "samlresponse", "state", "ticket",
})
# Lower-cased path segments (before any ``.ext``) that mark an authentication endpoint.
AUTH_PATH_SEGMENTS = frozenset({
    "auth", "authenticate", "authorize", "callback", "login", "logout", "oauth", "oauth2", "oidc",
    "saml", "signin", "sign-in", "signin-oidc", "sso",
})
_OUTPUT_SECRET_DICT_KEYS = frozenset({
    "token", "accesstoken", "refreshtoken", "idtoken", "apikey", "authorization", "cookie", "cookies",
    "password", "secret", "passuri", "sessionid", "ticket", "signature", "samlresponse", "samlrequest",
})
_SIGNED_URL_KEYS = frozenset({"awsaccesskeyid", "googleaccessid", "keypairid", "signature"})
_AZURE_SAS_KEYS = frozenset({"se", "si", "sip", "ske", "skoid", "sks", "skt", "sktid", "skv", "sp", "spr", "sr", "st", "sv"})


# ---------------------------------------------------------------------------
# DOIs
# ---------------------------------------------------------------------------


def normalize_doi(value: Any, *, strict: bool = False, reject_double_encoded: bool = False) -> str | None:
    """Return one lower-case DOI, or None when ``value`` does not carry one.

    Lenient (default): the first ``10.NNNN/…`` run anywhere in the text (a citation field, a search
    hit, a doi.org URL), with trailing punctuation removed. ``strict``: the whole value must be one
    DOI, optionally ``doi:``-prefixed or a doi.org URL, percent-decoded once, at most
    ``MAX_DOI_LENGTH`` characters; provider identity comparisons and adapter entry URLs use it.
    ``reject_double_encoded``: additionally refuse a value that still decodes after one pass
    (``%252F``), for URLs the host builds itself.
    """
    if not value:
        return None
    text = str(value).strip()
    if strict and len(text) > MAX_DOI_LENGTH:
        return None
    text = _DOI_PREFIX_PATTERN.sub("", text)
    if not strict:
        match = _LENIENT_DOI_PATTERN.search(text)
        return match.group(0).rstrip(" .;,)").lower() if match else None
    try:
        decoded = unquote(text)
    except ValueError:
        return None
    decoded = decoded.rstrip(" .;,")
    if reject_double_encoded:
        try:
            if unquote(decoded) != decoded:
                return None
        except ValueError:
            return None
    return decoded.lower() if _STRICT_DOI_PATTERN.fullmatch(decoded) else None


# ---------------------------------------------------------------------------
# Public HTTPS URL safety
# ---------------------------------------------------------------------------


def is_syntactically_public_https_url(
    url: Any,
    *,
    require_default_port: bool = False,
    allow_public_ip_literals: bool = True,
) -> bool:
    """Fast public-HTTPS sanity check without DNS: no network, no userinfo, no private host.

    Requires an HTTPS origin whose host is not ``localhost`` or a ``.local``/``.internal``/… name,
    whose labels are legal DNS labels (a dot is required), and that is not a non-global literal IP.
    ``require_default_port`` accepts only port 443 (or none); ``allow_public_ip_literals=False``
    rejects every literal IP even when globally routable. DNS resolution is ``is_resolved_public_https_url``.
    """
    if not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").casefold().rstrip(".")
        port = parsed.port
    except (TypeError, ValueError):
        return False
    if parsed.scheme.casefold() != "https" or not host or parsed.username or parsed.password:
        return False
    if require_default_port and port not in (None, 443):
        return False
    if host == "localhost" or host.endswith(PRIVATE_HOST_SUFFIXES):
        return False
    try:
        address: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        return bool(allow_public_ip_literals and address.is_global)
    if "." not in host or len(host) > 253:
        return False
    return all(DNS_LABEL_PATTERN.fullmatch(label) for label in host.split("."))


def is_resolved_public_https_url(
    url: Any,
    *,
    require_default_port: bool = False,
    allow_public_ip_literals: bool = True,
) -> bool:
    """``is_syntactically_public_https_url`` plus DNS: every resolved address must be global."""
    if not is_syntactically_public_https_url(
        url,
        require_default_port=require_default_port,
        allow_public_ip_literals=allow_public_ip_literals,
    ):
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").casefold().rstrip(".")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        return bool(literal.is_global)
    try:
        addresses = {
            ipaddress.ip_address(item[4][0])
            for item in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        }
    except (OSError, ValueError):
        return False
    return bool(addresses) and all(address.is_global for address in addresses)


# ---------------------------------------------------------------------------
# Credential hygiene: decoding helpers and secret detection
# ---------------------------------------------------------------------------


def bounded_html_unescape(value: Any) -> tuple[str, bool]:
    """HTML-unescape up to ``URL_COMPONENT_DECODE_LIMIT`` rounds; ``(text, stable)``."""
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT):
        decoded = html_unescape(current)
        if decoded == current:
            return current, True
        current = decoded
    return current, html_unescape(current) == current


def bounded_component_decode(value: Any) -> tuple[str, bool]:
    """HTML-unescape and percent-decode up to ``URL_COMPONENT_DECODE_LIMIT`` rounds; ``(text, stable)``.

    Unstable means the value kept changing after the limit (an evasion attempt); callers treat it as
    unsafe.
    """
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT):
        decoded = html_unescape(unquote(current))
        if decoded == current:
            return current, True
        current = decoded
    return current, html_unescape(unquote(current)) == current


def normalized_query_pairs(query: str) -> tuple[list[tuple[str, str]], bool]:
    """``parse_qsl`` of an HTML-unescaped query, bounded to ``MAX_QUERY_FIELDS``; ``(pairs, stable)``."""
    normalized, stable = bounded_html_unescape(query)
    if not stable:
        return [], False
    try:
        return parse_qsl(normalized, keep_blank_values=True, max_num_fields=MAX_QUERY_FIELDS), True
    except ValueError:
        return [], False


def normalized_query_key(key: str) -> tuple[str, bool]:
    """Lower-case the key with every non-alphanumeric character removed (after NFKC); ``(compact, stable)``.

    ``session_token``, ``Session.Token`` and ``SESSION-TOKEN`` all compare equal to ``sessiontoken``.
    """
    decoded, stable = bounded_component_decode(key)
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", decoded).casefold()), stable


def compact_query_key(key: str) -> str:
    """``normalized_query_key`` when the caller already knows the key decodes stably."""
    return normalized_query_key(key)[0]


def is_secret_compact_key(key: str) -> bool:
    """True for a compact key that is always secret, a cloud-signature prefix or a compound marker."""
    return bool(
        key in ALWAYS_SECRET_QUERY_KEYS
        or key.startswith(("xamz", "xgoog"))
        or any(marker in key for marker in COMPOUND_SECRET_MARKERS)
    )


def secret_query_keys(pairs: list[tuple[str, str]]) -> set[str]:
    """The compact keys whose values must never be kept, including the companions of signed URLs."""
    keys = {compact_query_key(key) for key, _ in pairs}
    secrets = {key for key in keys if is_secret_compact_key(key)}
    signed_url = bool(
        keys & _SIGNED_URL_KEYS
        or any(key.startswith(("xamz", "xgoog")) for key in keys)
    )
    if signed_url:
        secrets.update(keys & {"expires", "policy"})
    if "sig" in keys:
        secrets.update(keys & _AZURE_SAS_KEYS)
    return secrets


def strip_path_parameters(path: str) -> str:
    """Remove literal or repeatedly encoded matrix parameters from a URL path."""
    return "/".join(
        re.split(r";|%(?:25)*3b", segment, maxsplit=1, flags=re.I)[0]
        for segment in str(path).split("/")
    )


def sanitize_url_path(path: str) -> str:
    """Remove path segments that encode nested URLs or credential assignments."""
    sanitized: list[str] = []
    for segment in strip_path_parameters(path).split("/"):
        decoded, stable = bounded_component_decode(segment)
        if (
            not stable
            or re.search(r"https?://", decoded, flags=re.I)
            or re.search(r"//[^/\s]*@", decoded)
            or value_contains_secret_assignment(decoded)
        ):
            sanitized.append("redacted")
        else:
            sanitized.append(segment)
    return "/".join(sanitized)


def decode_nested_url(value: Any) -> tuple[str | None, bool]:
    """Reveal a URL encoded inside a query value without decoding its already-visible internals."""
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT + 1):
        current, html_stable = bounded_html_unescape(current)
        if re.match(r"^[a-z][a-z0-9+.-]*://", current, flags=re.I):
            return current, html_stable
        decoded = unquote(current)
        if decoded == current:
            return None, html_stable
        current = decoded
    return None, False


def value_contains_secret_assignment(value: Any) -> bool:
    """True when a value hides ``key=secret`` pairs (``token=…``, encoded or spaced) inside itself."""
    decoded, stable = bounded_component_decode(value)
    if not stable:
        return True
    if "=" not in decoded:
        return False
    queryish = re.sub(r"[?#;]", "&", decoded)
    pairs, query_stable = normalized_query_pairs(queryish)
    if not query_stable:
        return True
    if any(not normalized_query_key(key)[1] for key, _ in pairs):
        return True
    return bool(secret_query_keys(pairs))


def is_auth_callback_url(parsed: Any) -> bool:
    """True when any decoded path segment names an authentication endpoint."""
    decoded_path, _ = bounded_component_decode(parsed.path)
    for part in decoded_path.casefold().split("/"):
        if not part:
            continue
        stem = part.split(".", 1)[0]
        if (
            stem in AUTH_PATH_SEGMENTS
            or stem.endswith(("-callback", "_callback"))
            or stem.startswith(("callback-", "callback_"))
        ):
            return True
    return False


def _path_parameters_contain_secret(parsed: Any) -> bool:
    combined = str(parsed.path or "")
    if getattr(parsed, "params", ""):
        combined += ";" + str(parsed.params)
    decoded, stable = bounded_component_decode(combined)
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
        compact, key_stable = normalized_query_key(key)
        if not key_stable or is_secret_compact_key(compact):
            return True
        if value_contains_secret_assignment(parameter):
            return True
    return False


def _path_contains_secret_reference(parsed: Any) -> bool:
    combined = str(parsed.path or "")
    if getattr(parsed, "params", ""):
        combined += ";" + str(parsed.params)
    decoded, stable = bounded_component_decode(combined)
    return bool(
        not stable
        or re.search(r"https?://", decoded, flags=re.I)
        or re.search(r"//[^/\s]*@", decoded)
        or value_contains_secret_assignment(decoded)
    )


def contains_secret_query(url: str) -> bool:
    """True when the path, query or fragment carries credentials, including encoded nested URLs.

    Fail-closed: anything that is not a string, fails to decode stably, hides a secret-bearing key
    or an ``key=value`` assignment, or nests a credential-bearing URL (to ``NESTED_URL_DEPTH_LIMIT``)
    counts as secret.
    """
    if not isinstance(url, str):
        return True
    return _contains_secret_query(url, _depth=0)


def _contains_secret_query(url: str, *, _depth: int) -> bool:
    try:
        parsed = urlparse(url)
        pairs, query_stable = normalized_query_pairs(parsed.query)
    except (TypeError, ValueError):
        return True
    if not query_stable:
        return True
    if _path_parameters_contain_secret(parsed) or _path_contains_secret_reference(parsed):
        return True
    if any(not normalized_query_key(key)[1] for key, _ in pairs):
        return True
    if secret_query_keys(pairs):
        return True
    if parsed.fragment and value_contains_secret_assignment(parsed.fragment):
        return True
    for _, value in pairs:
        nested_url, nested_stable = decode_nested_url(value)
        if not nested_stable:
            return True
        if nested_url is not None:
            if _depth >= NESTED_URL_DEPTH_LIMIT:
                return True
            if _contains_secret_query(nested_url, _depth=_depth + 1):
                return True
        elif value_contains_secret_assignment(value):
            return True
    return False


# ---------------------------------------------------------------------------
# Redaction for output and persistence
# ---------------------------------------------------------------------------


def redact_url(url: str, *, _depth: int = 0) -> str:
    """Drop userinfo, matrix parameters, fragments, secret keys and nested URLs from one URL.

    Non-HTTP(S) schemes are returned unchanged; non-string input and URLs that fail to decode become
    ``<redacted-url>``; authentication callback URLs lose their whole query.
    """
    if not isinstance(url, str):
        return "<redacted-url>"
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() not in {"http", "https"}:
            return url
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"{host}:{parsed.port}" if parsed.port else host
        safe_path = sanitize_url_path(parsed.path)
        pairs, query_stable = normalized_query_pairs(parsed.query)
        if not query_stable or is_auth_callback_url(parsed):
            return parsed._replace(netloc=netloc, path=safe_path, params="", query="", fragment="").geturl()
        secret_keys = secret_query_keys(pairs)
        public_query: list[tuple[str, str]] = []
        for key, value in pairs:
            compact_key, key_stable = normalized_query_key(key)
            if not key_stable or compact_key in secret_keys:
                continue
            nested_url, nested_stable = decode_nested_url(value)
            if not nested_stable:
                continue
            if nested_url is not None:
                if _depth >= NESTED_URL_DEPTH_LIMIT:
                    continue
                if urlparse(nested_url).scheme.casefold() not in {"http", "https"}:
                    continue
                value = redact_url(nested_url, _depth=_depth + 1)
                if value == "<redacted-url>":
                    continue
            elif value_contains_secret_assignment(value):
                continue
            public_query.append((key, value))
        return parsed._replace(
            netloc=netloc,
            path=safe_path,
            params="",
            query=urlencode(public_query, doseq=True),
            fragment="",
        ).geturl()
    except (TypeError, ValueError):
        return "<redacted-url>"


def sanitize_string(value: str) -> str:
    """Redact absolute URLs, network-path references, relative URL queries and ``key=value`` secrets in free text.

    Assignments are matched with or without spaces around ``=`` (``code=abc``, ``token = xyz``).
    """
    redacted_urls = re.sub(
        r"https?://[^\s\"'<>]+",
        lambda match: redact_url(match.group(0)),
        value,
        flags=re.I,
    )
    redacted_urls = re.sub(
        r"(?<![:/\w])//[^\s\"'<>]+",
        lambda match: redact_url("https:" + match.group(0)).removeprefix("https:"),
        redacted_urls,
    )
    redacted_urls = re.sub(
        r"(?P<path>(?<![:/\w])/(?!/)[^\s?#]*)\?[^\s#]+",
        lambda match: match.group("path"),
        redacted_urls,
    )

    def redact_assignment(match: re.Match[str]) -> str:
        # The key may span up to three words ("session token = x", "the code=abc"): treat it as secret
        # when the whole key or any trailing word group of it is, so a preceding word cannot hide one.
        words = re.split(r"[\s_-]+", match.group("key"))
        for index in range(len(words)):
            compact, stable = normalized_query_key(" ".join(words[index:]))
            if not stable or is_secret_compact_key(compact):
                return f"{match.group('key')}=<redacted>"
        if value_contains_secret_assignment(match.group("value")):
            return f"{match.group('key')}=<redacted>"
        return match.group(0)

    return re.sub(
        r"(?P<key>[\w%.\-\[\]]+(?:[\s_-]+[\w%.\-\[\]]+){0,2})\s*=\s*(?P<value>[^&\s#]+)",
        redact_assignment,
        redacted_urls,
        flags=re.UNICODE,
    )


def redact_for_output(value: Any) -> Any:
    """Recursively redact strings and replace secret-named dict values with ``[REDACTED]``."""
    if isinstance(value, dict):
        return {
            key: ("[REDACTED]" if compact_query_key(str(key)) in _OUTPUT_SECRET_DICT_KEYS else redact_for_output(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_for_output(item) for item in value]
    if isinstance(value, str):
        return sanitize_string(value)
    return value


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def file_sha256(path: Path) -> str:
    """The SHA-256 digest of a file's bytes, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
