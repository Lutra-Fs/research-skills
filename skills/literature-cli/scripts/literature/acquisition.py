#!/usr/bin/env python3
"""Public resolvers, bounded downloads, and document validation. No project persistence."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unicodedata
from difflib import SequenceMatcher
from html import unescape as html_unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlparse

import requests

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover - exercised through the reported validation error
    PdfReader = None

import credentials


OPENALEX = "https://api.openalex.org"
SEMANTIC_SCHOLAR = "https://api.semanticscholar.org/graph/v1"
CROSSREF = "https://api.crossref.org/works"
ERIC = "https://api.ies.ed.gov/eric"
OPENALEX_PASS_URI_ENV = "OPENALEX_API_KEY_PASS_URI"
SEMANTIC_SCHOLAR_PASS_URI_ENV = "SEMANTIC_SCHOLAR_API_KEY_PASS_URI"
OPENALEX_PASS_REASON = "Use the OpenAlex API key to resolve user-supplied literature citations"
SEMANTIC_SCHOLAR_PASS_REASON = (
    "Use the Semantic Scholar API key to resolve user-supplied literature citations"
)
DEFAULT_TIMEOUT = 30
MAX_PDF_BYTES = 250 * 1024 * 1024
MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_LANDING_PAGES = 6
URL_COMPONENT_DECODE_LIMIT = 6
NESTED_URL_DEPTH_LIMIT = 6
BROWSER_HINTS = ("openathens", "ezproxy", "login", "signin", "shibboleth")
_EXTRA_BROWSER_HINTS: tuple[str, ...] = ()


def set_browser_hints(extras: Iterable[str]) -> None:
    """Merge institution-specific URL fragments (from the loaded institutional adapter plugin) into the browser gate."""
    global _EXTRA_BROWSER_HINTS
    _EXTRA_BROWSER_HINTS = tuple(
        dict.fromkeys(str(hint).strip().lower() for hint in extras if str(hint).strip())
    )


def _user_agent() -> str:
    return os.getenv("LITERATURE_ACQUISITION_USER_AGENT", "literature-acquisition/1.0")


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    result = {"User-Agent": _user_agent(), "Accept": "application/json, application/pdf;q=0.9, */*;q=0.1"}
    if extra:
        result.update(extra)
    return result


def normalize_doi(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    text = re.sub(r"^(?:doi\s*:\s*|https?://(?:dx\.)?doi\.org/)", "", text, flags=re.I)
    match = re.search(r"10\.\d{4,9}/\S+", text, flags=re.I)
    return match.group(0).rstrip(" .;,)").lower() if match else None


def normalize_isbn(value: Any) -> str | None:
    if not value:
        return None
    text = re.sub(r"[^0-9Xx]", "", str(value))
    return text.upper() if len(text) in {10, 13} else None


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def normalize_item_type(value: Any) -> str | None:
    text = normalize_text(value)
    if text in {"chap", "chapter", "book chapter"}:
        return "chapter"
    return text or None


def normalize_chapter_number(value: Any) -> int | None:
    match = re.search(r"\b(\d{1,4})\b", str(value or ""))
    return int(match.group(1)) if match else None


def _chapter_title_parts(value: Any) -> tuple[str, int | None]:
    text = str(value or "").strip()
    chapter_number: int | None = None
    trailing = re.search(
        r"\s*[\[(]\s*(?:chapter|ch\.?)\s+(\d{1,4})\s*[\])]\s*$",
        text,
        flags=re.I,
    )
    if trailing:
        chapter_number = int(trailing.group(1))
        text = text[:trailing.start()].strip()
    else:
        leading = re.match(r"^\s*chapter\s+(\d{1,4})\s*(?::|[.\-–—])?\s*(.+)$", text, flags=re.I)
        if leading:
            chapter_number = int(leading.group(1))
            text = leading.group(2).strip()
    return normalize_text(text), chapter_number


def normalize_year(value: Any) -> int | None:
    match = re.search(r"(?:19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else None


def normalize_edition(value: Any) -> int | None:
    text = normalize_text(value)
    if not text:
        return None
    words = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
        "sixth": 6,
        "seventh": 7,
        "eighth": 8,
        "ninth": 9,
        "tenth": 10,
    }
    for word, number in words.items():
        if re.search(rf"\b{word}\b", text):
            return number
    match = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", text)
    return int(match.group(1)) if match else None


def normalize_authors(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in re.split(r"\s*;\s*", str(value)) if part.strip()]


def normalize_urls(value: Any) -> list[str]:
    if not value:
        return []
    values = value if isinstance(value, list) else [value]
    output: list[str] = []
    for item in values:
        url = item.get("url") if isinstance(item, dict) else item
        url = str(url or "").strip()
        if url.startswith(("http://", "https://")) and url not in output:
            output.append(url)
    return output


def _is_safe_public_https_url(url: str | None) -> bool:
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
            return False
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return False
        try:
            literal = ipaddress.ip_address(host)
            return literal.is_global
        except ValueError:
            pass
        addresses = {
            ipaddress.ip_address(item[4][0])
            for item in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        }
        return bool(addresses) and all(address.is_global for address in addresses)
    except (OSError, ValueError):
        return False


_ALWAYS_SECRET_QUERY_KEYS = {
    "accesstoken",
    "apikey",
    "assertion",
    "auth",
    "authorization",
    "awsaccesskeyid",
    "clientsecret",
    "code",
    "credential",
    "googleaccessid",
    "idtoken",
    "jwt",
    "key",
    "keypairid",
    "nonce",
    "oauthsignature",
    "oauthtoken",
    "oauthverifier",
    "password",
    "passwd",
    "refreshtoken",
    "relaystate",
    "samlart",
    "samlrequest",
    "samlresponse",
    "secret",
    "session",
    "sessionid",
    "sharedaccesssignature",
    "sig",
    "sigalg",
    "signature",
    "state",
    "subscriptionkey",
    "ticket",
    "token",
}
_COMPOUND_SECRET_QUERY_KEY_MARKERS = {
    "accesstoken",
    "apikey",
    "assertion",
    "authorization",
    "authcode",
    "clientsecret",
    "codeverifier",
    "cookie",
    "credential",
    "csrf",
    "devicecode",
    "idtoken",
    "jwt",
    "nonce",
    "oauth",
    "password",
    "passwd",
    "privatekey",
    "refreshtoken",
    "relaystate",
    "saml",
    "secret",
    "sessid",
    "session",
    "sharedaccesssignature",
    "signature",
    "subscriptionkey",
    "ticket",
    "token",
    "usercode",
    "xsrf",
}


def _bounded_html_unescape(value: str) -> tuple[str, bool]:
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT):
        decoded = html_unescape(current)
        if decoded == current:
            return current, True
        current = decoded
    return current, html_unescape(current) == current


def _bounded_component_decode(value: Any) -> tuple[str, bool]:
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT):
        decoded = html_unescape(unquote(current))
        if decoded == current:
            return current, True
        current = decoded
    return current, html_unescape(unquote(current)) == current


def _normalized_query_pairs(query: str) -> tuple[list[tuple[str, str]], bool]:
    normalized, stable = _bounded_html_unescape(query)
    if not stable:
        return [], False
    try:
        return parse_qsl(
            normalized,
            keep_blank_values=True,
            max_num_fields=256,
        ), True
    except ValueError:
        return [], False


def _normalized_query_key(key: str) -> tuple[str, bool]:
    decoded, stable = _bounded_component_decode(key)
    decoded = unicodedata.normalize("NFKC", decoded)
    return re.sub(r"[^a-z0-9]", "", decoded.casefold()), stable


def _compact_query_key(key: str) -> str:
    return _normalized_query_key(key)[0]


def _is_secret_compact_key(key: str) -> bool:
    return bool(
        key in _ALWAYS_SECRET_QUERY_KEYS
        or key.startswith(("xamz", "xgoog"))
        or any(marker in key for marker in _COMPOUND_SECRET_QUERY_KEY_MARKERS)
    )


def _secret_query_keys(pairs: list[tuple[str, str]]) -> set[str]:
    keys = {_compact_query_key(key) for key, _ in pairs}
    secrets = {
        key
        for key in keys
        if _is_secret_compact_key(key)
    }
    signed_url = bool(
        keys & {"awsaccesskeyid", "googleaccessid", "keypairid", "signature"}
        or any(key.startswith(("xamz", "xgoog")) for key in keys)
    )
    if signed_url:
        secrets.update(keys & {"expires", "policy"})
    if "sig" in keys:
        secrets.update(
            keys
            & {
                "se",
                "si",
                "sip",
                "ske",
                "skoid",
                "sks",
                "skt",
                "sktid",
                "skv",
                "sp",
                "spr",
                "sr",
                "st",
                "sv",
            }
        )
    return secrets


def _strip_path_parameters(path: str) -> str:
    """Remove literal or repeatedly encoded matrix parameters from a URL path."""
    return "/".join(
        re.split(r";|%(?:25)*3b", segment, maxsplit=1, flags=re.I)[0]
        for segment in str(path).split("/")
    )


def _sanitize_url_path(path: str) -> str:
    """Remove path segments that encode nested URLs or credential assignments."""
    sanitized: list[str] = []
    for segment in _strip_path_parameters(path).split("/"):
        decoded, stable = _bounded_component_decode(segment)
        if (
            not stable
            or re.search(r"https?://", decoded, flags=re.I)
            or re.search(r"//[^/\s]*@", decoded)
            or _value_contains_secret_assignment(decoded)
        ):
            sanitized.append("redacted")
        else:
            sanitized.append(segment)
    return "/".join(sanitized)


def _decode_nested_url(value: Any) -> tuple[str | None, bool]:
    """Reveal an encoded URL without decoding its already-visible internals."""
    current = str(value)
    for _ in range(URL_COMPONENT_DECODE_LIMIT + 1):
        current, html_stable = _bounded_html_unescape(current)
        if re.match(r"^[a-z][a-z0-9+.-]*://", current, flags=re.I):
            return current, html_stable
        decoded = unquote(current)
        if decoded == current:
            return None, html_stable
        current = decoded
    return None, False


def _value_contains_secret_assignment(value: Any) -> bool:
    decoded, stable = _bounded_component_decode(value)
    if not stable:
        return True
    if "=" not in decoded:
        return False
    queryish = re.sub(r"[?#;]", "&", decoded)
    pairs, query_stable = _normalized_query_pairs(queryish)
    if not query_stable:
        return True
    if any(not _normalized_query_key(key)[1] for key, _ in pairs):
        return True
    return bool(_secret_query_keys(pairs))


def _is_auth_callback_url(parsed: Any) -> bool:
    decoded_path, _ = _bounded_component_decode(parsed.path)
    path_parts = {
        part for part in decoded_path.casefold().split("/") if part
    }

    def callback_part(part: str) -> bool:
        stem = part.split(".", 1)[0]
        return bool(
            stem
            in {
                "auth",
                "authenticate",
                "callback",
                "login",
                "oidc",
                "saml",
                "signin",
                "signin-oidc",
            }
            or stem.endswith(("-callback", "_callback"))
            or stem.startswith(("callback-", "callback_"))
        )

    return any(callback_part(part) for part in path_parts)


def _redact_url(url: str, *, _depth: int = 0) -> str:
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() not in {"http", "https"}:
            return url
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"{host}:{parsed.port}" if parsed.port else host
        safe_path = _sanitize_url_path(parsed.path)
        pairs, query_stable = _normalized_query_pairs(parsed.query)
        if not query_stable:
            return parsed._replace(
                netloc=netloc,
                path=safe_path,
                params="",
                query="",
                fragment="",
            ).geturl()
        if _is_auth_callback_url(parsed):
            return parsed._replace(
                netloc=netloc,
                path=safe_path,
                params="",
                query="",
                fragment="",
            ).geturl()
        secret_keys = _secret_query_keys(pairs)
        public_query: list[tuple[str, str]] = []
        for key, value in pairs:
            compact_key, key_stable = _normalized_query_key(key)
            if not key_stable or compact_key in secret_keys:
                continue
            nested_url, nested_stable = _decode_nested_url(value)
            if not nested_stable:
                continue
            if nested_url is not None:
                if _depth >= NESTED_URL_DEPTH_LIMIT:
                    continue
                if urlparse(nested_url).scheme.casefold() not in {"http", "https"}:
                    continue
                value = _redact_url(nested_url, _depth=_depth + 1)
                if value == "<redacted-url>":
                    continue
            elif _value_contains_secret_assignment(value):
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


def _sanitize_string(value: str) -> str:
    redacted_urls = re.sub(
        r"https?://[^\s\"'<>]+",
        lambda match: _redact_url(match.group(0)),
        value,
        flags=re.I,
    )
    redacted_urls = re.sub(
        r"(?<![:/\w])//[^\s\"'<>]+",
        lambda match: _redact_url(
            "https:" + match.group(0)
        ).removeprefix("https:"),
        redacted_urls,
    )
    redacted_urls = re.sub(
        r"(?P<path>(?<![:/\w])/(?!/)[^\s?#]*)\?[^\s#]+",
        lambda match: match.group("path"),
        redacted_urls,
    )

    def redact_assignment(match: re.Match[str]) -> str:
        compact, stable = _normalized_query_key(match.group("key"))
        if (
            not stable
            or _is_secret_compact_key(compact)
            or _value_contains_secret_assignment(match.group("value"))
        ):
            return f"{match.group('key')}=<redacted>"
        return match.group(0)

    return re.sub(
        r"(?P<key>[\w%.\-\[\]]+(?:[\s_-]+[\w%.\-\[\]]+){0,2})\s*="
        r"(?P<value>[^&\s#]+)",
        redact_assignment,
        redacted_urls,
        flags=re.UNICODE,
    )


def redact_for_output(value: Any) -> Any:
    if isinstance(value, dict):
        secrets = {'token','accesstoken','refreshtoken','idtoken','apikey','authorization','cookie','cookies','password','secret','passuri','sessionid','ticket','signature','samlresponse','samlrequest'}
        return {key: ('[REDACTED]' if re.sub(r'[^a-z0-9]','',str(key).casefold()) in secrets else redact_for_output(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_for_output(item) for item in value]
    if isinstance(value, tuple):
        return [redact_for_output(item) for item in value]
    if isinstance(value, str):
        return _sanitize_string(value)
    return value


def normalize_citation(row: dict[str, Any], index: int = 0) -> dict[str, Any]:
    result = dict(row)
    result["request_id"] = str(row.get("request_id") or row.get("canonical_id") or row.get("candidate_id") or row.get("id") or f"citation-{index + 1:04d}")
    result["title"] = str(row.get("title") or "").strip()
    result["item_type"] = normalize_item_type(row.get("item_type") or row.get("ris_type"))
    result["container_title"] = str(
        row.get("container_title")
        or row.get("source_title")
        or row.get("book_title")
        or row.get("publication_title")
        or ""
    ).strip() or None
    _chapter_title, inferred_chapter_number = _chapter_title_parts(result["title"])
    explicit_chapter_number = normalize_chapter_number(row.get("chapter_number"))
    result["chapter_number"] = explicit_chapter_number if explicit_chapter_number is not None else inferred_chapter_number
    result["chapter_number_conflict"] = bool(
        explicit_chapter_number is not None
        and inferred_chapter_number is not None
        and explicit_chapter_number != inferred_chapter_number
    )
    result["authors"] = normalize_authors(row.get("authors") or row.get("author"))
    result["year"] = normalize_year(row.get("year") or row.get("publication_year"))
    result["doi"] = normalize_doi(row.get("doi") or row.get("DO"))
    result["isbn"] = normalize_isbn(row.get("isbn") or row.get("ISBN"))
    result["edition"] = str(row.get("edition") or "").strip() or None
    result["pages"] = str(row.get("pages") or "").strip() or None
    supplied = row.get("candidate_urls") or []
    for key in ("pdf_url", "best_pdf_url", "full_text_url", "best_full_text_url", "landing_page_url", "url"):
        if row.get(key):
            supplied = [*normalize_urls(supplied), str(row[key])]
    result["candidate_urls"] = normalize_urls(supplied)
    if not result["doi"]:
        result["doi"] = next((normalize_doi(url) for url in result["candidate_urls"] if normalize_doi(url)), None)
    if row.get("file_path"):
        result["file_path"] = str(row["file_path"])
    return result


def parse_ris(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] = {}
    previous_tag: str | None = None
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        match = re.match(r"^([A-Z0-9]{2})\s*-\s?(.*)$", raw)
        if match:
            tag, value = match.groups()
            if tag == "TY" and current:
                records.append(current)
                current = {}
            current.setdefault(tag, []).append(value.strip())
            previous_tag = tag
            if tag == "ER":
                records.append(current)
                current = {}
                previous_tag = None
        elif raw.strip() and previous_tag and current.get(previous_tag):
            current[previous_tag][-1] += " " + raw.strip()
    if current:
        records.append(current)

    output: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        def first(*tags: str) -> str | None:
            for tag in tags:
                if record.get(tag):
                    return record[tag][0]
            return None

        start, end = first("SP"), first("EP")
        pages = f"{start}-{end}" if start and end else start or end
        serials = record.get("SN", [])
        isbn = next((normalize_isbn(item) for item in serials if normalize_isbn(item)), None)
        ris_type = first("TY")
        context = {}
        for note in record.get('N1', []):
            if note.startswith('literature-context:'):
                try:
                    candidate = json.loads(note[len('literature-context:'):])
                    if isinstance(candidate, dict):
                        context.update(candidate)
                except ValueError:
                    pass
        output.append(
            normalize_citation(
                {
                    **context,
                    "ris_fields": {k:v for k,v in record.items() if k != "N1"} | {"N1":[n for n in record.get("N1",[]) if not n.startswith("literature-context:")]},
                    "request_id": first("ID", "AN") or "ris-" + hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:16],
                    "title": first("TI", "T1", "CT") or "",
                    "item_type": context.get("item_type", normalize_item_type(ris_type)),
                    "container_title": first("T2", "BT"),
                    "authors": record.get("AU") or record.get("A1") or [],
                    "year": first("PY", "Y1", "DA"),
                    "doi": first("DO"),
                    "isbn": isbn,
                    "edition": first("ET"),
                    "pages": pages,
                    "candidate_urls": [*record.get("L1", []), *record.get("L2", []), *record.get("UR", [])],
                    "ris_type": ris_type if "item_type" not in context else None,
                },
                index,
            )
        )
    return output


def _reject_duplicate_request_ids(rows: list[dict[str, Any]]) -> None:
    """Reject duplicate explicit citation IDs before processing a batch."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for row in rows:
        rid = str(row.get("request_id") or "")
        if rid in seen:
            duplicates.append(rid)
        else:
            seen.add(rid)
    if duplicates:
        sample = duplicates[:10]
        suffix = "..." if len(duplicates) > 10 else ""
        raise ValueError(
            f"duplicate request_id values in input (request_id is the primary key): "
            f"{sample}{suffix}"
        )


def load_rows(path: str) -> list[dict[str, Any]]:
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"input file not found: {source}")
    if source.suffix.lower() == ".ris":
        rows = parse_ris(source)
        _reject_duplicate_request_ids(rows)
        return rows
    text = source.read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    raw_rows: list[Any]
    parsed_document: Any | None = None
    if stripped.startswith(("[", "{")):
        try:
            parsed_document = json.loads(text)
        except json.JSONDecodeError:
            parsed_document = None
    if isinstance(parsed_document, list):
        raw_rows = parsed_document
    elif isinstance(parsed_document, dict):
        raw_rows = parsed_document.get("data", []) if isinstance(parsed_document.get("data"), list) else [parsed_document]
    else:
        raw_rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not all(isinstance(row, dict) for row in raw_rows):
        raise ValueError("every citation must be a JSON object")
    rows = [normalize_citation(row, index) for index, row in enumerate(raw_rows)]
    _reject_duplicate_request_ids(rows)
    return rows


def load_citation(value: str) -> dict[str, Any]:
    stripped = value.lstrip()
    if stripped.startswith("{"):
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError("--citation must be a JSON object or a path containing one object")
        return normalize_citation(parsed)
    candidate = Path(value).expanduser()
    try:
        is_file = candidate.is_file()
    except OSError:
        is_file = False
    if is_file:
        rows = load_rows(str(candidate))
        if len(rows) != 1:
            raise ValueError("--citation file must contain exactly one citation")
        return rows[0]
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("--citation must be a JSON object or a path containing one object")
    return normalize_citation(parsed)


def _api_json(url: str, *, params: dict[str, Any] | None, headers: dict[str, str] | None, timeout: int) -> tuple[Any | None, str | None]:
    try:
        response = requests.get(
            url,
            params=params,
            headers=_headers(headers),
            timeout=timeout,
            allow_redirects=False,
        )
        if response.status_code != 200:
            return None, f"HTTP {response.status_code}"
        return response.json(), None
    except requests.Timeout:
        return None, "timeout"
    except requests.RequestException as exc:
        return None, f"request failed ({type(exc).__name__})"
    except ValueError:
        return None, "invalid JSON response"


def _credential_warning(provider: str, code: str | None) -> str | None:
    if not code:
        return None
    safe_code = code if re.fullmatch(r"[a-z0-9_]{1,64}", code) else "access_failed"
    return f"{provider} API credential unavailable ({safe_code}); anonymous access attempted"


def _openalex_mailto() -> str | None:
    """OpenAlex polite-pool contact.

    OpenAlex's `best_oa_location` and `oa_locations` data is sourced from
    Unpaywall, so the OpenAlex resolver already covers OA discovery. The
    polite pool (with mailto) returns more complete OA location data and is
    rate-limit friendlier than the anonymous pool.
    """
    return os.getenv("LITERATURE_ACQUISITION_OPENALEX_MAILTO") or os.getenv(
        "LITERATURE_ACQUISITION_MAILTO"
    )


def _openalex(citation: dict[str, Any], timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    doi = citation.get("doi")
    params: dict[str, Any] = {"per-page": 5}
    mailto = _openalex_mailto()
    if mailto:
        params["mailto"] = mailto
    api_key, credential_error = _provider_api_key(
        uri_env_var=OPENALEX_PASS_URI_ENV,
        reason=OPENALEX_PASS_REASON,
    )
    request_params = dict(params)
    if api_key:
        request_params["api_key"] = api_key
    if doi:
        params["filter"] = f"doi:https://doi.org/{doi}"
        request_params["filter"] = params["filter"]
    else:
        params["search"] = citation.get("title")
        request_params["search"] = params["search"]
    payload, error = _api_json(
        f"{OPENALEX}/works",
        params=request_params,
        headers=None,
        timeout=timeout,
    )
    if api_key and error in {"HTTP 401", "HTTP 403"}:
        payload, error = _api_json(
            f"{OPENALEX}/works",
            params=params,
            headers=None,
            timeout=timeout,
        )
        credential_error = "credential_rejected"
        _cache_provider_credential_failure(
            OPENALEX_PASS_URI_ENV,
            credential_error,
        )
    attempt = {"source": "openalex", "action": "resolve", "status": "failed" if error else "ok"}
    warning = _credential_warning("OpenAlex", credential_error)
    if warning:
        attempt["credential_warning"] = warning
    if error:
        attempt["error"] = error
        return [], attempt
    candidates = []
    for work in (payload or {}).get("results", []):
        base = {
            "title": work.get("title") or work.get("display_name"),
            "authors": [entry.get("author", {}).get("display_name") for entry in work.get("authorships", [])],
            "year": work.get("publication_year"),
            "doi": work.get("doi"),
        }
        best = work.get("best_oa_location") or {}
        primary = work.get("primary_location") or {}
        # Primary candidate: best OA location (or primary location) carries the
        # preferred landing/pdf URLs. OpenAlex's OA data is sourced from
        # Unpaywall, so best_oa_location already reflects Unpaywall's pick.
        candidates.append(
            {
                "source": "openalex",
                **base,
                "pdf_url": best.get("pdf_url") or primary.get("pdf_url"),
                "landing_url": best.get("landing_page_url") or primary.get("landing_page_url") or work.get("doi"),
            }
        )
        # Additional OA locations: when best_oa_location lacks a pdf_url but a
        # repository/preprint copy does, surface those as separate candidates so
        # the resolver can still reach an open copy. Dedup by pdf_url.
        seen_pdf = {candidates[-1].get("pdf_url")}
        for location in work.get("locations") or []:
            if not location.get("is_oa"):
                continue
            pdf_url = location.get("pdf_url")
            if not pdf_url or pdf_url in seen_pdf:
                continue
            seen_pdf.add(pdf_url)
            candidates.append(
                {
                    "source": "openalex_oa",
                    **base,
                    "pdf_url": pdf_url,
                    "landing_url": location.get("landing_page_url") or location.get("url") or pdf_url,
                }
            )
    attempt["count"] = len(candidates)
    return candidates, attempt


def _semantic_scholar(citation: dict[str, Any], timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    doi = citation.get("doi")
    api_key, credential_error = _provider_api_key(
        uri_env_var=SEMANTIC_SCHOLAR_PASS_URI_ENV,
        reason=SEMANTIC_SCHOLAR_PASS_REASON,
    )
    headers = {"x-api-key": api_key} if api_key else None
    fields = "title,year,authors,externalIds,url,openAccessPdf"
    if doi:
        url = f"{SEMANTIC_SCHOLAR}/paper/DOI:{quote(doi, safe='')}"
        payload, error = _api_json(url, params={"fields": fields}, headers=headers, timeout=timeout)
        if api_key and error in {"HTTP 401", "HTTP 403"}:
            payload, error = _api_json(
                url,
                params={"fields": fields},
                headers=None,
                timeout=timeout,
            )
            credential_error = "credential_rejected"
            _cache_provider_credential_failure(
                SEMANTIC_SCHOLAR_PASS_URI_ENV,
                credential_error,
            )
        papers = [payload] if payload and not error else []
    else:
        payload, error = _api_json(f"{SEMANTIC_SCHOLAR}/paper/search", params={"query": citation.get("title"), "limit": 5, "fields": fields}, headers=headers, timeout=timeout)
        if api_key and error in {"HTTP 401", "HTTP 403"}:
            payload, error = _api_json(
                f"{SEMANTIC_SCHOLAR}/paper/search",
                params={
                    "query": citation.get("title"),
                    "limit": 5,
                    "fields": fields,
                },
                headers=None,
                timeout=timeout,
            )
            credential_error = "credential_rejected"
            _cache_provider_credential_failure(
                SEMANTIC_SCHOLAR_PASS_URI_ENV,
                credential_error,
            )
        papers = (payload or {}).get("data", []) if not error else []
    attempt = {"source": "semantic_scholar", "action": "resolve", "status": "failed" if error else "ok"}
    warning = _credential_warning("Semantic Scholar", credential_error)
    if warning:
        attempt["credential_warning"] = warning
    if error:
        attempt["error"] = error
        return [], attempt
    candidates = []
    for paper in papers:
        external = paper.get("externalIds") or {}
        open_pdf = paper.get("openAccessPdf") or {}
        candidates.append(
            {
                "source": "semantic_scholar",
                "title": paper.get("title"),
                "authors": [entry.get("name") for entry in paper.get("authors", [])],
                "year": paper.get("year"),
                "doi": external.get("DOI"),
                "pdf_url": open_pdf.get("url"),
                "landing_url": paper.get("url") or (f"https://doi.org/{external.get('DOI')}" if external.get("DOI") else None),
            }
        )
    attempt["count"] = len(candidates)
    return candidates, attempt


def _crossref(citation: dict[str, Any], timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    doi = citation.get("doi")
    if doi:
        payload, error = _api_json(f"{CROSSREF}/{quote(doi, safe='')}", params=None, headers=None, timeout=timeout)
        items = [(payload or {}).get("message", {})] if not error else []
    else:
        payload, error = _api_json(CROSSREF, params={"query.bibliographic": citation.get("title"), "rows": 5}, headers=None, timeout=timeout)
        items = (payload or {}).get("message", {}).get("items", []) if not error else []
    attempt = {"source": "crossref", "action": "resolve", "status": "failed" if error else "ok"}
    if error:
        attempt["error"] = error
        return [], attempt
    candidates = []
    for item in items:
        links = item.get("link") or []
        pdf_url = next((link.get("URL") for link in links if link.get("URL") and ("pdf" in (link.get("content-type") or "").lower() or link.get("URL", "").lower().split("?")[0].endswith(".pdf"))), None)
        date_parts = ((item.get("published") or item.get("published-print") or item.get("published-online") or {}).get("date-parts") or [[None]])
        year = date_parts[0][0] if date_parts and date_parts[0] else None
        candidates.append(
            {
                "source": "crossref",
                "title": " ".join(item.get("title") or []),
                "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get("author", [])],
                "year": year,
                "doi": item.get("DOI"),
                "isbn": next((normalize_isbn(value) for value in item.get("ISBN", []) if normalize_isbn(value)), None),
                "pdf_url": pdf_url,
                "landing_url": f"https://doi.org/{item.get('DOI')}" if item.get("DOI") else item.get("URL"),
            }
        )
    attempt["count"] = len(candidates)
    return candidates, attempt


def _eric(citation: dict[str, Any], timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    def query_eric(query: str) -> tuple[Any | None, str | None]:
        params = {
            "search": query,
            "rows": 5,
            "format": "json",
            "fields": "id,title,author,publicationdateyear,doi,url,e_fulltextauth",
        }
        return _api_json(ERIC, params=params, headers=None, timeout=timeout)

    query = f'doi:"{citation["doi"]}"' if citation.get("doi") else f'title:"{citation.get("title", "")}"'
    payload, error = query_eric(query)
    docs = (payload or {}).get("response", {}).get("docs", []) if not error else []
    title_fallback = False
    if not error and citation.get("doi") and not docs and citation.get("title"):
        payload, error = query_eric(f'title:"{citation["title"]}"')
        docs = (payload or {}).get("response", {}).get("docs", []) if not error else []
        title_fallback = True
    attempt = {"source": "eric", "action": "resolve", "status": "failed" if error else "ok"}
    if title_fallback:
        attempt["doi_miss_title_fallback"] = True
    if error:
        attempt["error"] = error
        return [], attempt
    candidates = []
    for item in docs:
        eric_id = item.get("id")
        fulltext = str(item.get("e_fulltextauth") or "").lower() in {"1", "true", "t", "yes"}
        candidates.append(
            {
                "source": "eric",
                "title": item.get("title"),
                "authors": normalize_authors(item.get("author")),
                "year": item.get("publicationdateyear"),
                "doi": item.get("doi"),
                "pdf_url": f"https://files.eric.ed.gov/fulltext/{eric_id}.pdf" if fulltext and str(eric_id).startswith(("ED", "EJ")) else None,
                "landing_url": f"https://eric.ed.gov/?id={eric_id}" if eric_id else item.get("url"),
            }
        )
    attempt["count"] = len(candidates)
    return candidates, attempt


def _surname(author: str) -> str:
    raw = str(author or "").strip()
    normalized = normalize_text(raw)
    if not normalized:
        return ""
    return normalized.split()[0] if "," in raw else normalized.split()[-1]


def _score(citation: dict[str, Any], candidate: dict[str, Any]) -> tuple[float, str, dict[str, Any]]:
    if candidate.get("source") == "provided" and candidate.get("pdf_url"):
        return 0.95, "caller_supplied_url", {"caller_supplied_url": True}
    expected_doi, actual_doi = normalize_doi(citation.get("doi")), normalize_doi(candidate.get("doi"))
    if expected_doi and actual_doi and expected_doi == actual_doi:
        return 1.0, "doi_exact", {"doi_exact": True}
    expected_isbn, actual_isbn = normalize_isbn(citation.get("isbn")), normalize_isbn(candidate.get("isbn"))
    if expected_isbn and actual_isbn and expected_isbn == actual_isbn:
        return 0.99, "isbn_exact", {"isbn_exact": True}

    left, right = normalize_text(citation.get("title")), normalize_text(candidate.get("title"))
    title_similarity = SequenceMatcher(None, left, right).ratio() if left and right else 0.0
    expected_authors = {_surname(author) for author in citation.get("authors", []) if _surname(author)}
    actual_authors = {_surname(author) for author in normalize_authors(candidate.get("authors")) if _surname(author)}
    author_evidence = bool(expected_authors and actual_authors)
    author_overlap = len(expected_authors & actual_authors) / len(expected_authors) if author_evidence else 0.0
    expected_year, actual_year = citation.get("year"), normalize_year(candidate.get("year"))
    year_evidence = bool(expected_year and actual_year)
    year_match = bool(year_evidence and abs(expected_year - actual_year) <= 1)
    score = (0.7 * title_similarity) + (0.2 * author_overlap) + (0.1 if year_match else 0.0)
    method = "title_author_year" if title_similarity >= 0.93 and author_evidence and author_overlap >= 0.5 and year_match else "similarity"
    return round(score, 4), method, {
        "title_similarity": round(title_similarity, 4),
        "author_overlap": round(author_overlap, 4),
        "author_evidence": author_evidence,
        "year_match": year_match,
        "year_evidence": year_evidence,
    }


def _is_browser_url(url: str | None) -> bool:
    lowered = str(url or "").lower()
    return any(hint in lowered for hint in (*BROWSER_HINTS, *_EXTRA_BROWSER_HINTS))


def _looks_like_pdf_url(url: str | None) -> bool:
    parsed = urlparse(str(url or ""))
    target = f"{parsed.path}?{parsed.query}".lower()
    return parsed.path.lower().endswith(".pdf") or any(
        hint in target for hint in ("/pdf/", "download=", "download?", "fulltext", "viewcontent", "type=pdf")
    )


class _LandingPagePDFParser(HTMLParser):
    """Collect explicit PDF metadata and links from one public landing page."""

    _AUTHORITATIVE_META = {
        "citation_pdf_url",
        "bepress_citation_pdf_url",
        "eprints.document_url",
        "eprints.document_url_1",
        "pdf_url",
    }
    _IDENTIFIER_META = {"dc.identifier", "dcterms.identifier"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta_urls: list[str] = []
        self.anchor_urls: list[str] = []
        self._anchor: dict[str, Any] | None = None

    @staticmethod
    def _attributes(attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        return {str(key).lower(): str(value or "").strip() for key, value in attrs}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = self._attributes(attrs)
        lowered_tag = tag.lower()
        if lowered_tag == "meta":
            key = (attributes.get("name") or attributes.get("property") or attributes.get("itemprop") or "").lower()
            content = attributes.get("content", "")
            if content and (
                key in self._AUTHORITATIVE_META
                or (key in self._IDENTIFIER_META and _looks_like_pdf_url(content))
            ):
                self.meta_urls.append(content)
            return
        if lowered_tag == "link":
            media_type = attributes.get("type", "").split(";", 1)[0].strip().lower()
            rel = set(attributes.get("rel", "").lower().split())
            href = attributes.get("href", "")
            if href and media_type == "application/pdf" and rel & {"alternate", "document", "enclosure"}:
                self.meta_urls.append(href)
            return
        if lowered_tag == "a":
            href = attributes.get("href", "")
            download = attributes.get("download", "")
            media_type = attributes.get("type", "").split(";", 1)[0].strip().lower()
            self._anchor = {
                "href": href,
                "text": [],
                "explicit": bool(
                    href
                    and (
                        _looks_like_pdf_url(href)
                        or media_type == "application/pdf"
                        or download.lower().endswith(".pdf")
                    )
                ),
            }

    def handle_data(self, data: str) -> None:
        if self._anchor is not None:
            self._anchor["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or self._anchor is None:
            return
        href = str(self._anchor.get("href") or "").strip()
        text = normalize_text(" ".join(self._anchor.get("text") or []))
        explicit_text = bool(re.search(r"\b(?:download |view |full text )?pdf\b", text))
        if href and (self._anchor.get("explicit") or explicit_text):
            self.anchor_urls.append(href)
        self._anchor = None


def _discover_public_pdf_urls(landing_url: str, timeout: int) -> tuple[list[str], dict[str, Any]]:
    """Inspect one public HTML page and return PDF candidates without downloading them."""

    attempt: dict[str, Any] = {
        "source": "public_landing_page",
        "action": "discover_pdf_urls",
        "url": _redact_url(landing_url),
        "status": "failed",
    }
    if _is_browser_url(landing_url):
        attempt["error"] = "authentication required"
        return [], attempt
    if not _is_safe_public_https_url(landing_url):
        attempt["error"] = "unsafe or non-public HTTPS URL"
        return [], attempt

    current_url = landing_url
    try:
        for _redirect_count in range(6):
            if not _is_safe_public_https_url(current_url):
                attempt["error"] = "redirect target is unsafe or non-public"
                return [], attempt
            with requests.get(
                current_url,
                headers=_headers({"Accept": "text/html, application/xhtml+xml, application/pdf;q=0.8, */*;q=0.1"}),
                timeout=timeout,
                stream=True,
                allow_redirects=False,
            ) as response:
                attempt["http_status"] = response.status_code
                attempt["final_url"] = _redact_url(response.url or current_url)
                content_type = str(response.headers.get("content-type") or "").lower()
                attempt["content_type"] = content_type
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        attempt["error"] = "redirect response has no Location"
                        return [], attempt
                    current_url = urljoin(current_url, location)
                    continue
                if response.status_code in {401, 403}:
                    attempt["error"] = "authentication required"
                    return [], attempt
                if response.status_code != 200:
                    attempt["error"] = f"HTTP {response.status_code}"
                    return [], attempt

                chunks: list[bytes] = []
                size = 0
                declared_length: int | None = None
                try:
                    declared_length = int(response.headers.get("content-length") or 0) or None
                except ValueError:
                    pass
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    if not chunks and chunk.startswith(b"%PDF-"):
                        attempt.update({"status": "ok", "count": 1, "direct_pdf_response": True})
                        return [current_url], attempt
                    if not chunks and declared_length and declared_length > MAX_HTML_BYTES:
                        attempt["error"] = f"landing page exceeds {MAX_HTML_BYTES} bytes"
                        return [], attempt
                    size += len(chunk)
                    if size > MAX_HTML_BYTES:
                        attempt["error"] = f"landing page exceeds {MAX_HTML_BYTES} bytes"
                        return [], attempt
                    chunks.append(chunk)

                body = b"".join(chunks)
                sniff = body[:1024].lstrip().lower()
                is_html = "html" in content_type or sniff.startswith((b"<!doctype html", b"<html", b"<head", b"<meta"))
                if not is_html:
                    attempt["error"] = "landing response is not HTML or PDF"
                    return [], attempt

                parser = _LandingPagePDFParser()
                parser.feed(body.decode("utf-8", errors="replace"))
                parser.close()
                candidates: list[str] = []
                for raw_url in [*parser.meta_urls, *parser.anchor_urls]:
                    candidate_url = urljoin(current_url, raw_url.strip())
                    parsed = urlparse(candidate_url)
                    candidate_url = parsed._replace(fragment="").geturl()
                    if (
                        candidate_url not in candidates
                        and candidate_url != urlparse(current_url)._replace(fragment="").geturl()
                        and not _is_browser_url(candidate_url)
                        and _is_safe_public_https_url(candidate_url)
                    ):
                        candidates.append(candidate_url)
                attempt.update({"status": "ok", "count": len(candidates), "size_bytes": size})
                if not candidates:
                    sample = normalize_text(body[:65536].decode("utf-8", errors="ignore"))
                    auth_markers = ("login", "sign in", "authenticate", "openathens", "ezproxy", "shibboleth", "institutional access")
                    if any(marker in sample for marker in auth_markers):
                        attempt["status"] = "failed"
                        attempt["error"] = "authentication required"
                return candidates, attempt
        attempt["error"] = "too many redirects"
        return [], attempt
    except (requests.RequestException, OSError, ValueError) as exc:
        attempt["error"] = (
            f"landing request failed ({type(exc).__name__})"
            if isinstance(exc, requests.RequestException)
            else f"landing response rejected ({type(exc).__name__})"
        )
        return [], attempt


def _add_landing_page_candidates(
    citation: dict[str, Any],
    candidates: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    timeout: int,
) -> None:
    """Resolve a small, identity-linked set of landing pages into PDF URL candidates."""

    pages: list[tuple[str, dict[str, Any]]] = []
    direct_urls = {
        str(candidate.get("pdf_url"))
        for candidate in candidates
        if candidate.get("pdf_url")
    }
    for url in citation.get("candidate_urls", []):
        if (
            url not in direct_urls
            and not _looks_like_pdf_url(url)
            and not _is_browser_url(url)
            and _is_safe_public_https_url(url)
        ):
            pages.append(
                (
                    url,
                    {
                        "source": "provided_landing",
                        "title": citation.get("title"),
                        "authors": citation.get("authors"),
                        "year": citation.get("year"),
                        "doi": citation.get("doi"),
                        "isbn": citation.get("isbn"),
                        "landing_url": url,
                    },
                )
            )

    for candidate in candidates:
        landing_url = candidate.get("landing_url")
        if not landing_url or candidate.get("pdf_url") or _is_browser_url(landing_url):
            continue
        score, method, _evidence = _score(citation, candidate)
        if score >= 0.9 and method in {"doi_exact", "isbn_exact", "title_author_year"}:
            pages.append((landing_url, candidate))

    seen_pages: set[str] = set()
    discovered: list[dict[str, Any]] = []
    for landing_url, template in pages:
        if len(seen_pages) >= MAX_LANDING_PAGES:
            break
        if landing_url in seen_pages or not _is_safe_public_https_url(landing_url):
            continue
        seen_pages.add(landing_url)
        pdf_urls, attempt = _discover_public_pdf_urls(landing_url, timeout)
        attempt["via"] = template.get("source")
        attempts.append(attempt)
        for pdf_url in pdf_urls:
            if pdf_url in direct_urls:
                continue
            direct_urls.add(pdf_url)
            discovered.append({**template, "pdf_url": pdf_url})
    candidates.extend(discovered)


def resolve_citation(citation: dict[str, Any], timeout: int = DEFAULT_TIMEOUT) -> dict[str, Any]:
    citation = normalize_citation(citation)
    attempts: list[dict[str, Any]] = []

    if citation.get("file_path") and Path(citation["file_path"]).expanduser().is_file():
        validation = validate_pdf(Path(citation["file_path"]).expanduser(), citation)
        if validation["valid"] and validation["identity_match"]:
            return {**citation, "status": "existing", "file_path": str(Path(citation["file_path"]).expanduser()), "validation": validation, "attempts": attempts, "match_method": "existing_valid", "confidence": 1.0}

    direct_public = [
        url
        for url in citation.get("candidate_urls", [])
        if not _is_browser_url(url)
        and not normalize_doi(url)
        and _looks_like_pdf_url(url)
        and _is_safe_public_https_url(url)
    ]
    candidates: list[dict[str, Any]] = [
        {
            "source": "provided",
            "title": citation.get("title"),
            "authors": citation.get("authors"),
            "year": citation.get("year"),
            "doi": citation.get("doi"),
            "isbn": citation.get("isbn"),
            "pdf_url": url,
            "landing_url": url,
        }
        for url in direct_public
    ]
    for resolver in (_openalex, _semantic_scholar, _crossref, _eric):
        found, attempt = resolver(citation, timeout)
        candidates.extend(found)
        attempts.append(attempt)

    for candidate in candidates:
        if candidate.get("pdf_url") and not _is_safe_public_https_url(candidate["pdf_url"]):
            candidate["pdf_url"] = None

    _add_landing_page_candidates(citation, candidates, attempts, timeout)

    scored: list[tuple[float, str, dict[str, Any], dict[str, Any]]] = []
    for candidate in candidates:
        score, method, evidence = _score(citation, candidate)
        scored.append((score, method, evidence, candidate))
    scored.sort(key=lambda entry: (entry[0], bool(entry[3].get("pdf_url"))), reverse=True)

    if scored:
        best_score, method, evidence, best = scored[0]
        second = scored[1][3] if len(scored) > 1 else {}
        best_doi = normalize_doi(best.get("doi"))
        second_doi = normalize_doi(second.get("doi"))
        same_candidate_title = normalize_text(best.get("title")) == normalize_text(second.get("title"))
        close_competitor = (
            best.get("source") != "provided"
            and len(scored) > 1
            and scored[1][0] >= best_score - 0.02
            and not (method == "doi_exact" and (not second_doi or second_doi == best_doi))
            and ((best_doi and second_doi and best_doi != second_doi) or not same_candidate_title)
        )
        high_confidence = method in {"caller_supplied_url", "doi_exact", "isbn_exact", "title_author_year"} and best_score >= 0.9
        if high_confidence and not close_competitor:
            if best.get("pdf_url"):
                alternate_urls = []
                alternate_candidates = []
                for score, alternate_method, _alternate_evidence, candidate in scored:
                    url = candidate.get("pdf_url")
                    if score >= 0.9 and alternate_method in {"caller_supplied_url", "doi_exact", "isbn_exact", "title_author_year"} and url and url not in alternate_urls:
                        alternate_urls.append(url)
                        alternate_candidates.append({
                            "source": candidate.get("source"),
                            "landing_url": candidate.get("landing_url"),
                            "pdf_url": url,
                        })
                return {**citation, "status": "resolved", "match_method": method, "confidence": best_score, "match_evidence": evidence, "source": best.get("source"), "landing_url": best.get("landing_url"), "pdf_url": best.get("pdf_url"), "alternate_pdf_urls": alternate_urls, "alternate_candidates": alternate_candidates, "attempts": attempts}
            if best.get("landing_url"):
                return {**citation, "status": "institutional_required", "match_method": method, "confidence": best_score, "match_evidence": evidence, "source": best.get("source"), "landing_url": best.get("landing_url"), "pdf_url": None, "attempts": attempts, "error": "exact or high-confidence citation found without a public PDF URL"}
        if citation.get("doi"):
            return {**citation, "status": "institutional_required", "match_method": "doi_unresolved", "confidence": 0.0, "source": None, "landing_url": f"https://doi.org/{citation['doi']}", "pdf_url": None, "attempts": attempts, "error": "no exact public PDF match found for supplied DOI"}
        if citation.get("isbn"):
            supplied_landing = next((url for url in citation.get("candidate_urls", []) if _is_safe_public_https_url(url)), None)
            return {**citation, "status": "institutional_required", "match_method": "isbn_unresolved", "confidence": 0.0, "source": None, "landing_url": supplied_landing or f"https://search.worldcat.org/isbn/{citation['isbn']}", "pdf_url": None, "attempts": attempts, "error": "no exact public PDF match found for supplied ISBN"}
        return {**citation, "status": "ambiguous_match", "match_method": method, "confidence": best_score, "match_evidence": evidence, "source": best.get("source"), "landing_url": best.get("landing_url"), "pdf_url": best.get("pdf_url"), "attempts": attempts, "error": "no unique exact or high-confidence match"}

    browser_urls = [url for url in citation.get("candidate_urls", []) if _is_browser_url(url)]
    if browser_urls:
        return {**citation, "status": "browser_required", "match_method": None, "confidence": 0.0, "landing_url": browser_urls[0], "pdf_url": None, "attempts": attempts, "error": "supplied URL requires an authenticated browser"}
    if citation.get("doi"):
        return {**citation, "status": "institutional_required", "match_method": "doi_unresolved", "confidence": 0.0, "landing_url": f"https://doi.org/{citation['doi']}", "pdf_url": None, "attempts": attempts, "error": "no public PDF location found for DOI"}
    if citation.get("isbn"):
        supplied_landing = next((url for url in citation.get("candidate_urls", []) if _is_safe_public_https_url(url)), None)
        return {**citation, "status": "institutional_required", "match_method": "isbn_unresolved", "confidence": 0.0, "landing_url": supplied_landing or f"https://search.worldcat.org/isbn/{citation['isbn']}", "pdf_url": None, "attempts": attempts, "error": "no public PDF location found for ISBN"}
    public_landing = next((url for url in citation.get("candidate_urls", []) if not _is_browser_url(url)), None)
    if public_landing:
        return {**citation, "status": "browser_required", "match_method": "provided_landing_page", "confidence": 0.0, "landing_url": public_landing, "pdf_url": None, "attempts": attempts, "error": "supplied public page did not expose a validated direct PDF"}
    return {**citation, "status": "not_found", "match_method": None, "confidence": 0.0, "landing_url": None, "pdf_url": None, "attempts": attempts, "error": "no public full-text candidate found"}


def _pdf_text(reader: Any, limit_pages: int = 8, max_chars: int = 120_000) -> str:
    chunks: list[str] = []
    total = 0
    for page in list(reader.pages)[:limit_pages]:
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        chunks.append(text)
        total += len(text)
        if total >= max_chars:
            break
    return "\n".join(chunks)[:max_chars]


def _pdf_page_texts(
    reader: Any,
    *,
    limit_pages: int = 200,
    max_chars_per_page: int = 40_000,
) -> list[str]:
    """Extract bounded page-separated text for printed-label verification."""
    texts: list[str] = []
    for page in list(reader.pages)[:limit_pages]:
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        texts.append(text[:max_chars_per_page])
    return texts


def _pdftotext_identity_text(
    path: Path,
    *,
    first_page: int = 1,
    last_page: int = 8,
    max_chars: int = 120_000,
) -> tuple[str, dict[str, Any]]:
    """Use Poppler as a bounded second extractor for visually ordered PDF text."""
    executable = shutil.which("pdftotext")
    trace: dict[str, Any] = {
        "backend": "pdftotext",
        "available": bool(executable),
        "used": False,
        "pages": [first_page, last_page],
        "error": None,
    }
    if not executable:
        return "", trace
    try:
        completed = subprocess.run(
            [
                executable,
                "-f",
                str(first_page),
                "-l",
                str(last_page),
                "-enc",
                "UTF-8",
                str(path),
                "-",
            ],
            check=False,
            capture_output=True,
            timeout=20,
        )
        if completed.returncode != 0:
            trace["error"] = _sanitize_string(
                completed.stderr.decode("utf-8", errors="replace")[:500]
                or f"pdftotext exited {completed.returncode}"
            )
            return "", trace
        text = completed.stdout.decode("utf-8", errors="replace")[:max_chars]
        trace["used"] = bool(text.strip())
        trace["chars"] = len(text)
        return text, trace
    except (OSError, subprocess.SubprocessError) as exc:
        trace["error"] = _sanitize_string(str(exc))
        return "", trace


def _ocr_identity_text(
    path: Path,
    *,
    first_page: int = 1,
    last_page: int = 8,
    max_chars: int = 40_000,
) -> tuple[str, dict[str, Any]]:
    """Use local OCR only for scanned front matter with no extractable text."""
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    trace: dict[str, Any] = {
        "backend": "tesseract",
        "available": bool(pdftoppm and tesseract),
        "used": False,
        "pages": [first_page, last_page],
        "error": None,
    }
    if not (pdftoppm and tesseract):
        return "", trace
    try:
        with tempfile.TemporaryDirectory(prefix="lit-acq-ocr-") as temp_dir:
            prefix = str(Path(temp_dir) / "page")
            rendered = subprocess.run(
                [pdftoppm, "-f", str(first_page), "-l", str(last_page), "-r", "150", "-jpeg", str(path), prefix],
                check=False,
                capture_output=True,
                timeout=45,
            )
            if rendered.returncode != 0:
                trace["error"] = _sanitize_string(rendered.stderr.decode("utf-8", errors="replace")[:500])
                return "", trace
            chunks: list[str] = []
            for image in sorted(Path(temp_dir).glob("page-*.jpg")):
                completed = subprocess.run(
                    [tesseract, str(image), "stdout", "-l", "eng"],
                    check=False,
                    capture_output=True,
                    timeout=30,
                )
                if completed.returncode == 0:
                    chunks.append(completed.stdout.decode("utf-8", errors="replace"))
            text = "\n".join(chunks)[:max_chars]
            trace["used"] = bool(text.strip())
            trace["chars"] = len(text)
            return text, trace
    except (OSError, subprocess.SubprocessError) as exc:
        trace["error"] = _sanitize_string(str(exc))
        return "", trace


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _edition_candidates(value: Any) -> set[int]:
    text = normalize_text(value)
    labels = "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|[0-9]{1,2}(?:st|nd|rd|th)?"
    matches = [
        *re.findall(rf"\b({labels})\s+(?:ed|edition)\b", text, flags=re.I),
        *re.findall(rf"\b(?:ed|edition)\s+({labels})\b", text, flags=re.I),
    ]
    return {edition for match in matches if (edition := normalize_edition(match)) is not None}


def _expected_page_bounds(value: Any) -> tuple[int, int] | None:
    text = str(value or "")
    numbers = [int(item) for item in re.findall(r"\b\d{1,6}\b", text)]
    if len(numbers) != 2:
        return None
    start, end = numbers
    delimiter = re.search(
        rf"(?<!\d){start}\s*(?:[-–—]|\bto\b)\s*{end}(?!\d)",
        text,
        flags=re.I,
    )
    if delimiter is None:
        return None
    return (start, end) if start > 0 and end >= start else None


def _expected_page_span(value: Any) -> int | None:
    bounds = _expected_page_bounds(value)
    return bounds[1] - bounds[0] + 1 if bounds else None


def _document_page_bounds(
    front_text: str,
    page_count: int,
    expected_bounds: tuple[int, int] | None,
) -> tuple[int, int] | None:
    """Find a printed publication range whose inclusive span matches the PDF."""
    candidates: list[tuple[int, int]] = []
    for match in re.finditer(r"\b(\d{1,6})\s*[-–—]\s*(\d{1,6})\b", front_text):
        start, end = int(match.group(1)), int(match.group(2))
        if start > 0 and end >= start and end - start + 1 == page_count:
            candidate = (start, end)
            if candidate not in candidates:
                candidates.append(candidate)
    if expected_bounds:
        expected_start, expected_end = expected_bounds
        close = [
            item
            for item in candidates
            if item[1] == expected_end and abs(item[0] - expected_start) <= 1
        ]
        if close:
            return close[0]
    return candidates[0] if len(candidates) == 1 else None


def _printed_page_label_evidence(
    page_texts: list[str],
    bounds: tuple[int, int] | None,
    *,
    opening_non_page_numbers: set[int] | None = None,
) -> dict[str, Any]:
    allowed_opening_numbers = opening_non_page_numbers or set()
    if bounds is None:
        return {
            "match": False,
            "expected_labels": [],
            "matched_positions": [],
            "opening_label_omitted": False,
            "opening_competing_labels": [],
        }
    start, end = bounds
    expected = list(range(start, end + 1))
    if len(page_texts) != len(expected) or not page_texts:
        return {
            "match": False,
            "expected_labels": expected,
            "matched_positions": [],
            "opening_label_omitted": False,
            "opening_competing_labels": [],
        }
    matches: list[bool] = []
    page_label_candidates: list[set[int]] = []
    for text, label in zip(page_texts, expected):
        lines = [line.strip() for line in str(text).splitlines() if line.strip()]
        edge_lines = [*lines[:5], *lines[-5:]]
        candidates: set[int] = set()
        for line in edge_lines:
            for pattern in (
                r"^(?:page\s+)?(\d{1,6})$",
                r"^(\d{1,6})(?:\s+|[.:\-–—]\s*)\D",
                r"\D(?:\s+|[.:\-–—]\s*)(\d{1,6})$",
            ):
                match = re.search(pattern, line, flags=re.I)
                if match:
                    candidates.add(int(match.group(1)))
        page_label_candidates.append(candidates)
        matches.append(label in candidates)
    competing_opening = (
        page_label_candidates[0] - {expected[0]} - allowed_opening_numbers
    )
    opening_omitted = bool(
        len(matches) > 1
        and not matches[0]
        and not competing_opening
        and all(matches[1:])
    )
    match = all(matches) or opening_omitted
    return {
        "match": match,
        "expected_labels": expected,
        "matched_positions": [
            index + 1 for index, matched in enumerate(matches) if matched
        ],
        "opening_label_omitted": opening_omitted,
        "opening_competing_labels": sorted(competing_opening),
    }


def _extract_identity_evidence(
    *,
    metadata: dict[str, Any],
    text: str,
    front_text: str,
    poppler_text: str,
    pypdf_front_text: str,
    page_texts: list[str],
    page_count: int,
    citation: dict[str, Any],
) -> dict[str, Any]:
    """Collect identity evidence from extracted text + metadata.

    Pure function: no I/O, no side effects. Reads the already-extracted text
    surfaces and the citation, returns a flat dict of every evidence value
    the identity decision and the rendered ``evidence``/``checks`` dicts need.

    The caller must supply the same text surfaces ``validate_pdf`` previously
    computed inline (``front_text``, ``text``, ``poppler_text``,
    ``pypdf_front_text``, ``page_texts``); this function does not re-extract.
    """
    identity_haystack = normalize_text(
        " ".join([
            str(metadata.get("/Title") or ""),
            str(metadata.get("/Author") or ""),
            front_text[:8_000],
        ])
    )
    non_bibliographic_metadata = {
        "/creationdate",
        "/moddate",
        "/creator",
        "/producer",
        "/trapped",
    }
    metadata_identity = " ".join(
        f"{key} {value}"
        for key, value in metadata.items()
        if str(key).casefold() not in non_bibliographic_metadata
    )
    raw_identity = " ".join([metadata_identity, text])
    trusted_identity = " ".join([metadata_identity, front_text])
    normalized_front_text = normalize_text(front_text)
    normalized_trusted_identity = normalize_text(trusted_identity)
    trusted_identity_tokens = set(normalized_trusted_identity.split())

    expected_doi = normalize_doi(citation.get("doi"))
    doi_candidates = {
        doi
        for match in re.findall(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", raw_identity, flags=re.I)
        if (doi := normalize_doi(match))
    }
    front_doi_candidates = {
        doi
        for match in re.findall(
            r"(?:doi\s*:?\s*|https?://(?:dx\.)?doi\.org/)(10\.\d{4,9}/[-._;()/:A-Z0-9]+)",
            trusted_identity,
            flags=re.I,
        )
        if (doi := normalize_doi(match))
    }
    metadata_dois = {
        doi
        for match in re.findall(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", metadata_identity, flags=re.I)
        if (doi := normalize_doi(match))
    }
    trusted_doi_candidates = front_doi_candidates | metadata_dois
    doi_found = bool(expected_doi and expected_doi in trusted_doi_candidates)
    # A labeled DOI on the first page can belong to a cited reference. It is
    # positive evidence when it matches, but only document metadata is
    # trusted as negative/conflicting DOI evidence.
    doi_conflict = bool(expected_doi and metadata_dois and expected_doi not in metadata_dois)

    expected_isbn = normalize_isbn(citation.get("isbn"))
    isbn_candidates = {
        isbn
        for match in re.findall(r"ISBN(?:-1[03])?\s*:?\s*([0-9Xx -]{10,24})", trusted_identity, flags=re.I)
        if (isbn := normalize_isbn(match))
    }
    metadata_isbn_candidates = {
        isbn
        for match in re.findall(r"ISBN(?:-1[03])?\s*:?\s*([0-9Xx -]{10,24})", metadata_identity, flags=re.I)
        if (isbn := normalize_isbn(match))
    }
    isbn_found = bool(expected_isbn and expected_isbn in isbn_candidates)
    isbn_conflict = bool(expected_isbn and metadata_isbn_candidates and expected_isbn not in metadata_isbn_candidates)

    expected_edition = normalize_edition(citation.get("edition"))
    edition_candidates = _edition_candidates(trusted_identity)
    edition_found = bool(expected_edition and expected_edition in edition_candidates)
    edition_conflict = bool(expected_edition and edition_candidates and expected_edition not in edition_candidates)

    expected_title = normalize_text(citation.get("title"))
    metadata_title = normalize_text(metadata.get("/Title") or "")
    title_similarity = SequenceMatcher(None, expected_title, metadata_title).ratio() if expected_title and metadata_title else 0.0
    title_tokens = set(expected_title.split())
    title_token_coverage = len(title_tokens & set(identity_haystack.split())) / len(title_tokens) if title_tokens else 1.0
    title_phrase_found = bool(expected_title and expected_title in identity_haystack)
    surnames = {_surname(author) for author in citation.get("authors", []) if _surname(author)}
    author_found = not surnames or any(surname in set(identity_haystack.split()) for surname in surnames)
    expected_year = normalize_year(citation.get("year"))
    year_candidates = {
        int(match)
        for match in re.findall(r"\b((?:19|20)\d{2})\b", trusted_identity)
    }
    year_found = bool(expected_year and any(abs(expected_year - year) <= 1 for year in year_candidates))
    year_exact_found = bool(expected_year and expected_year in year_candidates)
    has_identity = bool(expected_doi or expected_isbn or expected_title)
    title_author_year_identity = bool(
        expected_title
        and bool(surnames)
        and author_found
        and expected_year
        and year_found
        and (title_similarity >= 0.92 or title_phrase_found)
        and (not expected_edition or edition_found)
    )
    isbn_identity = bool(expected_isbn and isbn_found and not edition_conflict)

    expected_page_bounds = _expected_page_bounds(citation.get("pages"))
    expected_page_span = _expected_page_span(citation.get("pages"))
    page_range_complete = expected_page_span is None or page_count >= expected_page_span
    page_span_exact = bool(expected_page_span is not None and page_count == expected_page_span)
    document_page_bounds = _document_page_bounds(
        poppler_text or pypdf_front_text,
        page_count,
        expected_page_bounds,
    )
    document_page_range_correction = bool(
        expected_page_bounds
        and document_page_bounds
        and document_page_bounds[1] == expected_page_bounds[1]
        and abs(document_page_bounds[0] - expected_page_bounds[0]) == 1
    )
    page_range_complete_or_corrected = bool(
        page_range_complete
        or (doi_found and document_page_range_correction)
    )

    item_type = normalize_item_type(citation.get("item_type") or citation.get("ris_type"))
    expected_container_title = normalize_text(
        citation.get("container_title")
        or citation.get("source_title")
        or citation.get("book_title")
        or citation.get("publication_title")
    )
    chapter_title_core, inferred_chapter_number = _chapter_title_parts(citation.get("title"))
    explicit_chapter_number = normalize_chapter_number(citation.get("chapter_number"))
    expected_chapter_number = (
        explicit_chapter_number
        if explicit_chapter_number is not None
        else inferred_chapter_number
    )
    detected_chapter_numbers = {
        int(number)
        for number in re.findall(
            r"(?:^|\s)chapter\s+(\d{1,4})(?:\s|$)",
            normalize_text(page_texts[0][:8_000] if page_texts else ""),
        )
    }
    opening_first_line = next(
        (
            line.strip()
            for line in str(page_texts[0] if page_texts else "").splitlines()
            if line.strip()
        ),
        "",
    )
    opening_chapter_heading = bool(
        item_type == "chapter"
        and expected_chapter_number is not None
        and chapter_title_core
        and re.search(
            rf"^(?:chapter\s+)?{expected_chapter_number}\s+"
            rf"{re.escape(chapter_title_core)}(?:\s|$)",
            normalize_text(opening_first_line),
        )
    )
    printed_page_labels = _printed_page_label_evidence(
        page_texts,
        expected_page_bounds,
        opening_non_page_numbers=(
            {
                number
                for number in (
                    (
                        expected_chapter_number
                        if opening_chapter_heading
                        else None
                    ),
                    expected_year,
                    *detected_chapter_numbers,
                )
                if number is not None
            }
        ),
    )
    chapter_number_conflict = bool(
        citation.get("chapter_number_conflict")
        or (
            explicit_chapter_number is not None
            and inferred_chapter_number is not None
            and explicit_chapter_number != inferred_chapter_number
        )
    )
    chapter_title_phrase_found = bool(
        chapter_title_core
        and chapter_title_core in normalized_front_text
    )
    chapter_number_found = bool(
        expected_chapter_number is not None
        and chapter_title_core
        and re.search(
            rf"(?:^|\s)(?:chapter\s+)?{expected_chapter_number}\s+{re.escape(chapter_title_core)}(?:\s|$)",
            normalized_front_text,
        )
    )
    chapter_number_consistent = bool(
        expected_chapter_number is None
        or chapter_number_found
        or expected_chapter_number in detected_chapter_numbers
    )
    container_title_phrase_found = bool(
        expected_container_title
        and expected_container_title in normalized_trusted_identity
    )
    chapter_author_found = bool(
        surnames
        and any(surname in trusted_identity_tokens for surname in surnames)
    )
    chapter_doi_relation = bool(
        expected_doi
        and any(
            doi.startswith(f"{expected_doi}_")
            or doi.startswith(f"{expected_doi}/")
            for doi in trusted_doi_candidates
        )
    )
    container_corroborated = bool(
        container_title_phrase_found or isbn_found or chapter_doi_relation
    )
    chapter_year_consistent = bool(
        not expected_year
        or year_exact_found
        or len(year_candidates) != 1
    )
    chapter_container_consistent = bool(
        container_corroborated
        if expected_container_title
        else (container_corroborated or expected_chapter_number is not None)
    )
    chapter_core_exact = bool(
        item_type == "chapter"
        and chapter_title_core
        and chapter_title_phrase_found
        and chapter_number_consistent
        and chapter_author_found
        and chapter_year_consistent
        and expected_page_span is not None
        and page_span_exact
        and printed_page_labels["match"]
    )
    chapter_excerpt_identity = bool(
        chapter_core_exact
        and not chapter_number_conflict
        and chapter_container_consistent
    )

    return {
        "expected_doi": expected_doi,
        "expected_isbn": expected_isbn,
        "expected_edition": expected_edition,
        "expected_title": expected_title,
        "expected_year": expected_year,
        "expected_container_title": expected_container_title,
        "expected_page_bounds": expected_page_bounds,
        "expected_page_span": expected_page_span,
        "expected_chapter_number": expected_chapter_number,
        "has_identity": has_identity,
        "item_type": item_type,
        "doi_found": doi_found,
        "doi_conflict": doi_conflict,
        "doi_candidates": doi_candidates,
        "front_doi_candidates": front_doi_candidates,
        "trusted_doi_candidates": trusted_doi_candidates,
        "isbn_found": isbn_found,
        "isbn_conflict": isbn_conflict,
        "isbn_candidates": isbn_candidates,
        "metadata_isbn_candidates": metadata_isbn_candidates,
        "isbn_identity": isbn_identity,
        "edition_found": edition_found,
        "edition_conflict": edition_conflict,
        "edition_candidates": edition_candidates,
        "title_similarity": title_similarity,
        "title_token_coverage": title_token_coverage,
        "title_phrase_found": title_phrase_found,
        "author_found": author_found,
        "year_found": year_found,
        "year_exact_found": year_exact_found,
        "year_candidates": year_candidates,
        "title_author_year_identity": title_author_year_identity,
        "page_range_complete": page_range_complete,
        "page_range_complete_or_corrected": page_range_complete_or_corrected,
        "page_span_exact": page_span_exact,
        "document_page_bounds": document_page_bounds,
        "document_page_range_correction": document_page_range_correction,
        "chapter_title_core": chapter_title_core,
        "chapter_number_conflict": chapter_number_conflict,
        "chapter_title_phrase_found": chapter_title_phrase_found,
        "chapter_number_found": chapter_number_found,
        "detected_chapter_numbers": detected_chapter_numbers,
        "chapter_number_consistent": chapter_number_consistent,
        "container_title_phrase_found": container_title_phrase_found,
        "chapter_author_found": chapter_author_found,
        "chapter_doi_relation": chapter_doi_relation,
        "container_corroborated": container_corroborated,
        "chapter_year_consistent": chapter_year_consistent,
        "chapter_container_consistent": chapter_container_consistent,
        "chapter_core_exact": chapter_core_exact,
        "chapter_excerpt_identity": chapter_excerpt_identity,
        "printed_page_labels": printed_page_labels,
        "extracted_text_chars": len(text),
    }


def _decide_identity(
    evidence: dict[str, Any],
) -> tuple[bool, str | None]:
    """Apply identity acceptance rules to collected evidence.

    Pure function. Article vs chapter branching lives here. Returns
    ``(identity_match, identity_method)`` where ``identity_method`` is one of
    ``doi`` / ``isbn`` / ``title_author_year`` / ``chapter_excerpt`` or None.

    Book-level identifiers prove the container, not which chapter or excerpt
    was downloaded. A chapter therefore has one strict acceptance path:
    chapter title/number + container + author + exact year + exact physical
    page span.
    """
    item_type = evidence["item_type"]
    has_identity = evidence["has_identity"]
    identifier_conflict = bool(
        evidence["doi_conflict"] or evidence["isbn_conflict"] or evidence["edition_conflict"]
    )
    if item_type == "chapter":
        identity_match = bool(
            has_identity
            and not identifier_conflict
            and evidence["chapter_excerpt_identity"]
        )
        identity_method: str | None = "chapter_excerpt" if identity_match else None
        return identity_match, identity_method
    page_range_complete_or_corrected = evidence["page_range_complete_or_corrected"]
    doi_found = evidence["doi_found"]
    isbn_identity = evidence["isbn_identity"]
    expected_isbn = evidence["expected_isbn"]
    title_author_year_identity = evidence["title_author_year_identity"]
    identity_match = bool(
        has_identity
        and page_range_complete_or_corrected
        and not identifier_conflict
        and (
            doi_found
            or isbn_identity
            or (not expected_isbn and title_author_year_identity)
        )
    )
    if not identity_match:
        return False, None
    if doi_found:
        identity_method = "doi"
    elif isbn_identity:
        identity_method = "isbn"
    elif not expected_isbn and title_author_year_identity:
        identity_method = "title_author_year"
    else:  # defensive: decision matched but no method — keep contract honest
        identity_method = None
    return identity_match, identity_method


def _render_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    """Render the public ``evidence`` dict from the flat evidence store.

    Pure mapping. Single source of truth: ``evidence`` holds the raw values,
    this applies presentation formatting (sorted sets, rounded floats, None
    for absent bounds). No value is recomputed here.
    """
    expected_page_bounds = evidence["expected_page_bounds"]
    document_page_bounds = evidence["document_page_bounds"]
    printed_page_labels = evidence["printed_page_labels"]
    return {
        "doi_found": evidence["doi_found"],
        "doi_conflict": evidence["doi_conflict"],
        "doi_candidates": sorted(evidence["doi_candidates"]),
        "front_doi_candidates": sorted(evidence["front_doi_candidates"]),
        "trusted_doi_candidates": sorted(evidence["trusted_doi_candidates"]),
        "isbn_found": evidence["isbn_found"],
        "isbn_conflict": evidence["isbn_conflict"],
        "isbn_candidates": sorted(evidence["isbn_candidates"]),
        "metadata_isbn_candidates": sorted(evidence["metadata_isbn_candidates"]),
        "edition_found": evidence["edition_found"],
        "edition_conflict": evidence["edition_conflict"],
        "edition_candidates": sorted(evidence["edition_candidates"]),
        "title_similarity": round(evidence["title_similarity"], 4),
        "title_token_coverage": round(evidence["title_token_coverage"], 4),
        "title_phrase_found": evidence["title_phrase_found"],
        "author_found": evidence["author_found"],
        "year_found": evidence["year_found"],
        "year_exact_found": evidence["year_exact_found"],
        "year_candidates": sorted(evidence["year_candidates"]),
        "title_author_year_match": evidence["title_author_year_identity"],
        "expected_page_span": evidence["expected_page_span"],
        "expected_page_bounds": (
            list(expected_page_bounds)
            if expected_page_bounds is not None
            else None
        ),
        "page_range_complete": evidence["page_range_complete"],
        "page_range_complete_or_corrected": evidence["page_range_complete_or_corrected"],
        "page_span_exact": evidence["page_span_exact"],
        "document_page_bounds": (
            list(document_page_bounds)
            if document_page_bounds is not None
            else None
        ),
        "document_page_range_correction": evidence["document_page_range_correction"],
        "printed_page_labels_match": printed_page_labels["match"],
        "printed_page_label_positions": printed_page_labels["matched_positions"],
        "opening_printed_page_label_omitted": (
            printed_page_labels["opening_label_omitted"]
        ),
        "opening_competing_printed_page_labels": (
            printed_page_labels["opening_competing_labels"]
        ),
        "item_type": evidence["item_type"],
        "expected_container_title": evidence["expected_container_title"] or None,
        "container_title_phrase_found": evidence["container_title_phrase_found"],
        "chapter_title_core": evidence["chapter_title_core"] or None,
        "expected_chapter_number": evidence["expected_chapter_number"],
        "chapter_number_conflict": evidence["chapter_number_conflict"],
        "chapter_title_phrase_found": evidence["chapter_title_phrase_found"],
        "chapter_number_found": evidence["chapter_number_found"],
        "detected_chapter_numbers": sorted(evidence["detected_chapter_numbers"]),
        "chapter_number_consistent": evidence["chapter_number_consistent"],
        "chapter_author_found": evidence["chapter_author_found"],
        "chapter_doi_relation": evidence["chapter_doi_relation"],
        "container_corroborated": evidence["container_corroborated"],
        "chapter_year_consistent": evidence["chapter_year_consistent"],
        "chapter_container_consistent": evidence["chapter_container_consistent"],
        "chapter_core_exact": evidence["chapter_core_exact"],
        "chapter_excerpt_match": evidence["chapter_excerpt_identity"],
        "extracted_text_chars": evidence["extracted_text_chars"],
    }


def _render_checks(
    valid: bool,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Render the public ``decision_trace.checks`` summary from evidence."""
    return {
        "pdf_integrity": valid,
        "doi_exact": evidence["doi_found"],
        "isbn_exact": evidence["isbn_identity"],
        "title_author_year": evidence["title_author_year_identity"],
        "page_range_complete": evidence["page_range_complete"],
        "page_range_corrected_by_document": evidence["document_page_range_correction"],
        "chapter_core_exact": evidence["chapter_core_exact"],
        "chapter_container_corroborated": evidence["container_corroborated"],
        "chapter_excerpt_exact": evidence["chapter_excerpt_identity"],
        "identifier_conflict": bool(
            evidence["doi_conflict"]
            or evidence["isbn_conflict"]
            or evidence["edition_conflict"]
        ),
    }


def _append_identity_errors(
    result: dict[str, Any],
    evidence: dict[str, Any],
    identity_match: bool,
) -> None:
    """Append the canonical identity-rejection error message, if rejected.

    Mirrors the previous inline branch so error text stays byte-identical for
    the existing assertion-free contract.
    """
    if identity_match:
        return
    if not evidence["has_identity"]:
        result["errors"].append("citation has no usable DOI, ISBN, or title identity")
    elif not evidence["page_range_complete"]:
        result["errors"].append(
            f"PDF has {result['page_count']} pages but citation range requires at least {evidence['expected_page_span']}"
        )
    else:
        result["errors"].append("citation identity could not be confirmed from PDF metadata or extracted text")


def _check_pdf_integrity_core(path: Path) -> tuple[dict[str, Any], Any]:
    """Run the structural integrity sequence and return ``(result, reader)``.

    Shared core for ``check_pdf_integrity`` and ``validate_pdf`` so the two
    public paths cannot drift apart. ``result`` carries the integrity fields
    (``valid``, ``signature_valid``, ``eof_marker_valid``, ``parse_valid``,
    ``page_count``, ``size_bytes``, ``sha256``, ``errors``) and the
    ``decision_trace`` skeleton with ``schema_version`` already set.

    On any integrity failure ``reader`` is None and the early-returns carry
    the canonical error message; the caller just returns ``result``.
    On success ``reader`` is the opened ``PdfReader`` for the caller to mine
    for identity evidence (text, metadata, page texts).
    """
    result: dict[str, Any] = {
        "valid": False,
        "signature_valid": False,
        "eof_marker_valid": False,
        "parse_valid": False,
        "page_count": 0,
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "sha256": None,
        "errors": [],
        "decision_trace": {
            "schema_version": 1,
            "text_extraction": [],
            "checks": {},
            "accepted_by": None,
            "decision": "invalid_response",
        },
    }
    if not path.is_file():
        result["errors"].append("file not found")
        return result, None
    try:
        with path.open("rb") as handle:
            signature = handle.read(5)
            handle.seek(max(0, result["size_bytes"] - 65_536))
            trailer = handle.read()
        result["signature_valid"] = signature == b"%PDF-"
        if not result["signature_valid"]:
            result["errors"].append("missing PDF signature")
            return result, None
        result["eof_marker_valid"] = b"%%EOF" in trailer
        if not result["eof_marker_valid"]:
            result["errors"].append("missing PDF EOF marker; download may be incomplete")
            return result, None
        result["sha256"] = _file_sha256(path)
        if PdfReader is None:
            result["errors"].append("pypdf is not installed")
            return result, None
        reader = PdfReader(str(path), strict=False)
        result["page_count"] = len(reader.pages)
        result["parse_valid"] = result["page_count"] > 0
        if not result["parse_valid"]:
            result["errors"].append("PDF has no parseable pages")
            return result, None
        result["valid"] = True
        return result, reader
    except Exception as exc:
        result["errors"].append(
            f"PDF parse failed: {_sanitize_string(str(exc))}"
        )
        return result, None


def check_pdf_integrity(path: Path) -> dict[str, Any]:
    """Structural PDF check only: signature, EOF, parseable, page count, sha256.

    No citation needed. Trusted sources (publisher direct, institutional
    entitlement) stop here: the file is the right file because the source is
    authoritative, so the 467-line identity resolver is unnecessary overhead.

    Returns a subset of :func:`validate_pdf`'s shape:

    - ``valid``, ``signature_valid``, ``eof_marker_valid``, ``parse_valid``,
      ``page_count``, ``size_bytes``, ``sha256``, ``errors``
    - ``identity_match`` = False, ``identity_method`` = None
    - ``evidence`` = {} (identity not evaluated)
    - ``decision_trace`` with ``decision`` and a ``checks`` dict whose only
      key is ``pdf_integrity``

    Untrusted sources must call :func:`check_pdf_identity` (or
    :func:`validate_pdf`) for full identity validation.
    """
    core, _reader = _check_pdf_integrity_core(path)
    return {
        "valid": core["valid"],
        "identity_match": False,
        "identity_method": None,
        "signature_valid": core["signature_valid"],
        "eof_marker_valid": core["eof_marker_valid"],
        "parse_valid": core["parse_valid"],
        "page_count": core["page_count"],
        "size_bytes": core["size_bytes"],
        "sha256": core["sha256"],
        "content_fingerprint": None,
        "evidence": {},
        "errors": list(core["errors"]),
        "decision_trace": {
            "schema_version": 1,
            "text_extraction": [],
            "checks": {"pdf_integrity": core["valid"]},
            "accepted_by": None,
            "decision": "invalid_response" if not core["valid"] else "ambiguous_match",
        },
    }


def check_pdf_identity(path: Path, citation: dict[str, Any]) -> dict[str, Any]:
    """Full validation: structural integrity + bibliographic identity match.

    Equivalent to :func:`validate_pdf`; the alias makes the integrity/identity
    layering explicit at the call site. Use this for untrusted sources where
    the identity gate is required (third-party repositories, Anna's Archive,
    unknown sites).
    """
    return validate_pdf(path, citation)


def validate_pdf(path: Path, citation: dict[str, Any]) -> dict[str, Any]:
    trace_citation = {
        key: citation.get(key)
        for key in (
            "request_id",
            "title",
            "item_type",
            "container_title",
            "authors",
            "year",
            "doi",
            "isbn",
            "edition",
            "pages",
            "chapter_number",
        )
    }
    result: dict[str, Any] = {
        "valid": False,
        "identity_match": False,
        "identity_method": None,
        "signature_valid": False,
        "eof_marker_valid": False,
        "parse_valid": False,
        "page_count": 0,
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "sha256": None,
        "content_fingerprint": None,
        "evidence": {},
        "errors": [],
        "decision_trace": {
            "schema_version": 1,
            "normalized_citation": trace_citation,
            "text_extraction": [],
            "checks": {},
            "accepted_by": None,
            "decision": "invalid_response",
        },
    }
    # Integrity gate is shared with check_pdf_integrity via the core helper so
    # the two public paths cannot drift apart. The core returns the populated
    # integrity fields and the opened reader (None on any integrity failure).
    integrity, reader = _check_pdf_integrity_core(path)
    result["signature_valid"] = integrity["signature_valid"]
    result["eof_marker_valid"] = integrity["eof_marker_valid"]
    result["parse_valid"] = integrity["parse_valid"]
    result["page_count"] = integrity["page_count"]
    result["sha256"] = integrity["sha256"]
    if not integrity["valid"]:
        result["errors"].extend(integrity["errors"])
        result["decision_trace"]["text_extraction"] = integrity["decision_trace"]["text_extraction"]
        return result
    try:
        metadata = reader.metadata or {}
        pypdf_front_text = _pdf_text(reader, limit_pages=1, max_chars=40_000)
        pypdf_text = _pdf_text(reader)
        poppler_text, poppler_trace = _pdftotext_identity_text(path, last_page=1)
        ocr_text = ""
        ocr_trace: dict[str, Any] | None = None
        front_text = "\n".join(
            _front_matter(part) for part in (pypdf_front_text, poppler_text) if part
        )
        text = "\n".join(part for part in (pypdf_text, poppler_text, ocr_text) if part)
        result["decision_trace"]["text_extraction"] = [
            {
                "backend": "pypdf",
                "available": True,
                "used": bool(pypdf_text.strip()),
                "chars": len(pypdf_text),
            },
            poppler_trace,
        ]
        if ocr_trace is not None:
            result["decision_trace"]["text_extraction"].append(ocr_trace)
        page_texts = _pdf_page_texts(reader)
        normalized_body = normalize_text(text)
        if len(normalized_body) >= 200:
            result["content_fingerprint"] = hashlib.sha256(normalized_body.encode("utf-8")).hexdigest()

        evidence = _extract_identity_evidence(
            metadata=metadata,
            text=text,
            front_text=front_text,
            poppler_text=poppler_text,
            pypdf_front_text=pypdf_front_text,
            page_texts=page_texts,
            page_count=result["page_count"],
            citation=citation,
        )
        identity_match, identity_method = _decide_identity(evidence)

        result["evidence"] = _render_evidence(evidence)
        result["identity_match"] = identity_match
        result["identity_method"] = identity_method
        result["valid"] = bool(result["signature_valid"] and result["eof_marker_valid"] and result["parse_valid"])
        result["decision_trace"]["checks"] = _render_checks(result["valid"], evidence)
        result["decision_trace"]["accepted_by"] = identity_method
        result["decision_trace"]["decision"] = (
            "existing"
            if result["valid"] and result["identity_match"]
            else "ambiguous_match"
            if result["valid"]
            else "invalid_response"
        )
        _append_identity_errors(result, evidence, identity_match)
        return result
    except Exception as exc:
        result["errors"].append(
            f"PDF parse failed: {_sanitize_string(str(exc))}"
        )
        return result


def _safe_filename(citation: dict[str, Any]) -> str:
    first_author = _surname(citation.get("authors", [""])[0]) if citation.get("authors") else ""
    title = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(citation.get("title") or citation.get("request_id") or "paper"))
    parts = [part for part in (first_author, str(citation.get("year") or ""), title[:80]) if part]
    return "_".join(parts).replace(" ", "_").strip("._") or "paper"


def _download_to_temp(url: str, directory: Path, timeout: int) -> tuple[Path | None, dict[str, Any]]:
    attempt: dict[str, Any] = {"source": "direct_pdf", "action": "download", "url": url, "status": "failed"}
    if _is_browser_url(url):
        attempt["error"] = "authentication required"
        return None, attempt
    if not _is_safe_public_https_url(url):
        attempt["error"] = "unsafe or non-public HTTPS URL"
        return None, attempt
    temp_path: Path | None = None
    try:
        current_url = url
        for redirect_count in range(6):
            if not _is_safe_public_https_url(current_url):
                attempt["error"] = "redirect target is unsafe or non-public"
                return None, attempt
            with requests.get(current_url, headers=_headers(), timeout=timeout, stream=True, allow_redirects=False) as response:
                attempt["http_status"] = response.status_code
                attempt["final_url"] = _redact_url(response.url or current_url)
                attempt["content_type"] = response.headers.get("content-type")
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        attempt["error"] = "redirect response has no Location"
                        return None, attempt
                    current_url = urljoin(current_url, location)
                    continue
                if response.status_code in {401, 403}:
                    attempt["error"] = "authentication required"
                    return None, attempt
                if response.status_code != 200:
                    attempt["error"] = f"HTTP {response.status_code}"
                    return None, attempt
                iterator = response.iter_content(chunk_size=64 * 1024)
                first = next(iterator, b"")
                if not first.startswith(b"%PDF-"):
                    sample = first[:65536].decode("utf-8", errors="ignore").lower()
                    content_type = str(response.headers.get("content-type") or "").lower()
                    auth_markers = ("login", "sign in", "authenticate", "openathens", "ezproxy", "shibboleth", "institutional access")
                    if "html" in content_type and (any(marker in sample for marker in auth_markers) or _is_browser_url(response.url)):
                        attempt["error"] = "authentication required"
                    else:
                        attempt["error"] = "response body is not a PDF"
                    return None, attempt
                handle = tempfile.NamedTemporaryFile(prefix="acquire-", suffix=".pdf.part", dir=directory, delete=False)
                temp_path = Path(handle.name)
                size = 0
                with handle:
                    handle.write(first)
                    size += len(first)
                    for chunk in iterator:
                        if not chunk:
                            continue
                        size += len(chunk)
                        if size > MAX_PDF_BYTES:
                            raise ValueError(f"PDF exceeds {MAX_PDF_BYTES} bytes")
                        handle.write(chunk)
                attempt["status"] = "downloaded"
                attempt["size_bytes"] = size
                return temp_path, attempt
        attempt["error"] = "too many redirects"
        return None, attempt
    except StopIteration:
        attempt["error"] = "empty response"
    except requests.Timeout:
        attempt["error"] = "timeout"
    except requests.RequestException as exc:
        attempt["error"] = f"request failed ({type(exc).__name__})"
    except OSError as exc:
        attempt["error"] = f"local I/O failed ({type(exc).__name__})"
    except ValueError:
        attempt["error"] = "download rejected by size or format policy"
    if temp_path and temp_path.exists():
        temp_path.unlink()
    return None, attempt


def _front_matter(text: str) -> str:
    """Do not use a first-page bibliography as positive document identity."""
    return re.split(r"(?im)^\s*(?:references|bibliography|works cited)\b[^\n]*", text, maxsplit=1)[0]


def _provider_api_key(*, uri_env_var: str, reason: str):
    key, status = credentials.key_for_uri(uri_env_var, reason)
    return key, None if status in {"configured", "credential_not_configured"} else status


def _cache_provider_credential_failure(uri_env_var: str, code: str):
    credentials.CACHE[uri_env_var] = (None, code)


def _clear_provider_credential_cache_for_tests():
    credentials.CACHE.clear()
