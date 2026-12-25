import importlib.util
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qsl, quote, urlparse

from pypdf import PdfWriter


import sys
sys.path.insert(0,str(Path(__file__).parents[1] / 'scripts/literature'))
import acquisition as acquire
import credentials
import institutional


def setUpModule():
    # Keep the institutional adapter loader away from the host's ~/.config and env.
    global _HOME,_ENV
    _HOME=tempfile.TemporaryDirectory();_ENV=mock.patch.dict(os.environ,{'HOME':_HOME.name});_ENV.start()
    os.environ.pop(institutional.PLUGIN_ENV_VAR,None);institutional.reset_institution_adapter()
    credentials._LOADED = True
    credentials._RUNTIME = None
    credentials.CACHE.clear()


def tearDownModule():
    institutional.reset_institution_adapter();_ENV.stop();_HOME.cleanup()


class FakeResponse:
    def __init__(self, body=b"", status=200, content_type="application/pdf", url="https://example.test/paper.pdf"):
        self.body = body
        self.status_code = status
        self.headers = {"content-type": content_type}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size=8192):
        yield self.body


class FakeLandingResponse(FakeResponse):
    def __init__(self, body=b"", status=200, headers=None, url="https://repository.example/item/1"):
        super().__init__(body=body, status=status, content_type="text/html; charset=utf-8", url=url)
        self.headers = {"content-type": "text/html; charset=utf-8", **(headers or {})}


def pdf_bytes(
    title: str,
    author: str = "Jane Doe",
    subject: str = "",
    page_count: int = 1,
    extra_metadata: dict[str, str] | None = None,
) -> bytes:
    buffer = BytesIO()
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=300, height=300)
    metadata = {"/Title": title, "/Author": author, "/Subject": subject}
    metadata.update(extra_metadata or {})
    writer.add_metadata(metadata)
    writer.write(buffer)
    return buffer.getvalue()


def chapter_page_texts(
    start: int = 8,
    end: int = 14,
    title: str = "Factors affecting learning",
) -> list[str]:
    return [
        f"2 {title}" if label == start else f"{label} {title}"
        for label in range(start, end + 1)
    ]


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        acquire._clear_provider_credential_cache_for_tests()


    def test_credentialed_api_requests_never_follow_redirects(self):
        response = mock.Mock()
        response.status_code = 302
        with mock.patch.object(acquire.requests, "get", return_value=response) as get:
            payload, error = acquire._api_json(
                "https://api.example.test/works",
                params={"api_key": "KEY_SENTINEL"},
                headers={"x-api-key": "KEY_SENTINEL"},
                timeout=7,
            )
        self.assertIsNone(payload)
        self.assertEqual(error, "HTTP 302")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])


    def test_ris_mapping_preserves_urls_and_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "list.ris"
            path.write_text(
                "TY  - JOUR\nTI  - A useful paper\nAU  - Doe, Jane\nPY  - 2024\nDO  - https://doi.org/10.1000/test\nSP  - 5\nEP  - 12\nUR  - https://example.test/paper.pdf\nER  -\n",
                encoding="utf-8",
            )
            rows = acquire.parse_ris(path)
        self.assertEqual(rows[0]["doi"], "10.1000/test")
        self.assertEqual(rows[0]["pages"], "5-12")
        self.assertEqual(rows[0]["candidate_urls"], ["https://example.test/paper.pdf"])

    def test_ris_chapter_maps_container_title_type_and_number(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chapters.ris"
            path.write_text(
                "TY  - CHAP\nT1  - Factors affecting learning (Chapter 2)\n"
                "T2  - Dyslexia, dyscalculia and mathematics: A practical guide\n"
                "AU  - Henderson, A.\nY1  - 2012\nSP  - page 8\nEP  - 14\nER  -\n",
                encoding="utf-8",
            )
            rows = acquire.parse_ris(path)
        self.assertEqual(rows[0]["item_type"], "chapter")
        self.assertEqual(
            rows[0]["container_title"],
            "Dyslexia, dyscalculia and mathematics: A practical guide",
        )
        self.assertEqual(rows[0]["chapter_number"], 2)
        self.assertEqual(rows[0]["pages"], "page 8-14")

    def test_doi_exact_is_high_confidence(self):
        score, method, evidence = acquire._score(
            {"doi": "10.1000/example", "title": "Wrong"},
            {"doi": "https://doi.org/10.1000/EXAMPLE", "title": "Other"},
        )
        self.assertEqual((score, method), (1.0, "doi_exact"))
        self.assertTrue(evidence["doi_exact"])

    def test_normal_url_is_not_a_doi(self):
        self.assertIsNone(acquire.normalize_doi("https://repository.example/article/123"))

    def test_doi_is_inferred_from_candidate_url(self):
        row = acquire.normalize_citation({"title": "T", "candidate_urls": ["https://doi.org/10.1000/example"]})
        self.assertEqual(row["doi"], "10.1000/example")

    def test_abbreviated_parenthetical_chapter_number_is_normalized(self):
        row = acquire.normalize_citation({
            "title": "STEM education and problem-based learning (Ch 29)",
            "ris_type": "CHAP",
        })
        self.assertEqual(row["item_type"], "chapter")
        self.assertEqual(row["chapter_number"], 29)


    def test_supplied_pdf_is_resolved_but_public_apis_can_add_alternates(self):
        citation = acquire.normalize_citation(
            {"title": "Exact title", "authors": ["Doe, Jane"], "year": 2024, "candidate_urls": ["https://repo.test/paper.pdf"]}
        )
        alternate = {
            "source": "openalex",
            "title": "Exact title",
            "authors": ["Jane Doe"],
            "year": 2024,
            "pdf_url": "https://other.test/paper.pdf",
            "landing_url": "https://other.test/item",
        }
        with mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(acquire, "_openalex", return_value=([alternate], {"source": "openalex", "status": "ok"})), mock.patch.object(
            acquire, "_semantic_scholar", return_value=([], {"source": "semantic_scholar", "status": "ok"})
        ), mock.patch.object(acquire, "_crossref", return_value=([], {"source": "crossref", "status": "ok"})), mock.patch.object(
            acquire, "_eric", return_value=([], {"source": "eric", "status": "ok"})
        ):
            result = acquire.resolve_citation(citation)
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(
            set(result["alternate_pdf_urls"]),
            {"https://repo.test/paper.pdf", "https://other.test/paper.pdf"},
        )

    def test_public_landing_page_extracts_metadata_and_explicit_pdf_anchors(self):
        html = b"""<!doctype html><html><head>
        <meta name="citation_pdf_url" content="/bitstreams/abc/content">
        <meta name="DC.identifier" content="https://cdn.example/paper.pdf">
        <meta name="DC.identifier" content="https://repository.example/item/1">
        <link rel="alternate" type="application/pdf" href="/alternate.pdf">
        </head><body>
        <a href="/download/opaque">Download PDF</a>
        <a href="/about">About this item</a>
        </body></html>"""
        safe = lambda url: str(url).startswith("https://") and "localhost" not in str(url)
        response = FakeLandingResponse(html, url="https://repository.example/item/1")
        with mock.patch.object(acquire, "_is_safe_public_https_url", side_effect=safe), mock.patch.object(
            acquire.requests, "get", return_value=response
        ):
            urls, attempt = acquire._discover_public_pdf_urls("https://repository.example/item/1", 1)
        self.assertEqual(
            urls,
            [
                "https://repository.example/bitstreams/abc/content",
                "https://cdn.example/paper.pdf",
                "https://repository.example/alternate.pdf",
                "https://repository.example/download/opaque",
            ],
        )
        self.assertEqual(attempt["status"], "ok")
        self.assertEqual(attempt["count"], 4)

    def test_landing_page_redirect_is_rechecked_before_second_request(self):
        response = FakeLandingResponse(
            status=302,
            headers={"location": "https://localhost/private"},
            url="https://repository.example/item/1?token=TOPSECRET&article=1",
        )

        def safe(url):
            return str(url).startswith("https://") and "localhost" not in str(url)

        with mock.patch.object(acquire, "_is_safe_public_https_url", side_effect=safe), mock.patch.object(
            acquire.requests, "get", return_value=response
        ) as get:
            urls, attempt = acquire._discover_public_pdf_urls(
                "https://repository.example/item/1?token=TOPSECRET&article=1", 1
            )
        self.assertEqual(urls, [])
        self.assertIn("unsafe", attempt["error"])
        self.assertNotIn("TOPSECRET", json.dumps(attempt))
        self.assertEqual(get.call_count, 1)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_landing_page_html_size_is_capped(self):
        response = FakeLandingResponse(b"<html>" + (b"x" * acquire.MAX_HTML_BYTES) + b"</html>")
        with mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire.requests, "get", return_value=response
        ):
            urls, attempt = acquire._discover_public_pdf_urls("https://repository.example/item/1", 1)
        self.assertEqual(urls, [])
        self.assertIn("exceeds", attempt["error"])

    def test_direct_pdf_landing_response_is_returned_without_html_size_limit(self):
        response = FakeLandingResponse(
            b"%PDF-1.7\nresolver only sniffs this chunk",
            headers={"content-type": "application/pdf", "content-length": str(acquire.MAX_HTML_BYTES + 1)},
            url="https://repository.example/download/opaque",
        )
        with mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire.requests, "get", return_value=response
        ):
            urls, attempt = acquire._discover_public_pdf_urls("https://repository.example/download/opaque", 1)
        self.assertEqual(urls, ["https://repository.example/download/opaque"])
        self.assertTrue(attempt["direct_pdf_response"])

    def test_landing_network_errors_are_generic_and_secret_free(self):
        error = acquire.requests.RequestException(
            "failed https://repository.example/item/1?article=1&token=TOPSECRET"
        )
        with mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire.requests, "get", side_effect=error
        ):
            urls, attempt = acquire._discover_public_pdf_urls(
                "https://repository.example/item/1?article=1&token=TOPSECRET", 1
            )
        self.assertEqual(urls, [])
        self.assertNotIn("TOPSECRET", json.dumps(attempt))
        self.assertEqual(
            attempt["error"],
            "landing request failed (RequestException)",
        )

    def test_resolver_returns_landing_pdf_for_normal_fetch_validation(self):
        citation = acquire.normalize_citation(
            {
                "title": "Exact title",
                "authors": ["Doe, Jane"],
                "year": 2024,
                "candidate_urls": ["https://repository.example/item/1"],
            }
        )
        with mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire, "_discover_public_pdf_urls", return_value=(["https://repository.example/download/opaque"], {"source": "public_landing_page", "status": "ok"})
        ), mock.patch.object(acquire, "_openalex", return_value=([], {"source": "openalex", "status": "ok"})), mock.patch.object(
            acquire, "_semantic_scholar", return_value=([], {"source": "semantic_scholar", "status": "ok"})
        ), mock.patch.object(acquire, "_crossref", return_value=([], {"source": "crossref", "status": "ok"})), mock.patch.object(
            acquire, "_eric", return_value=([], {"source": "eric", "status": "ok"})
        ), mock.patch.object(acquire, "_download_to_temp") as download:
            result = acquire.resolve_citation(citation)
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["source"], "provided_landing")
        self.assertEqual(result["pdf_url"], "https://repository.example/download/opaque")
        download.assert_not_called()

    def test_non_pdf_body_is_rejected_even_with_pdf_headers(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire.requests, "get", return_value=FakeResponse(b"<html>not a PDF</html>", content_type="application/pdf")
        ):
            path, attempt = acquire._download_to_temp("https://example.test/paper.pdf", Path(directory), 1)
        self.assertIsNone(path)
        self.assertIn("not a PDF", attempt["error"])

    def test_pdf_without_eof_marker_is_rejected_as_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "truncated.pdf"
            body = pdf_bytes("Expected Reading", subject="Published 2024").replace(b"%%EOF", b"XXXXX")
            path.write_bytes(body)
            validation = acquire.validate_pdf(
                path,
                acquire.normalize_citation({"title": "Expected Reading", "authors": ["Jane Doe"], "year": 2024}),
            )
        self.assertTrue(validation["signature_valid"])
        self.assertFalse(validation["eof_marker_valid"])
        self.assertFalse(validation["valid"])

    def test_html_login_page_requests_browser_fallback(self):
        response = FakeResponse(b"<html>Please sign in with OpenAthens</html>", content_type="text/html")
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(acquire, "_is_safe_public_https_url", return_value=True), mock.patch.object(
            acquire.requests, "get", return_value=response
        ):
            path, attempt = acquire._download_to_temp("https://example.test/paper.pdf", Path(directory), 1)
        self.assertIsNone(path)
        self.assertEqual(attempt["error"], "authentication required")

    def test_private_target_is_rejected_before_network(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(acquire.requests, "get") as get:
            path, attempt = acquire._download_to_temp("https://localhost/private.pdf", Path(directory), 1)
        self.assertIsNone(path)
        self.assertIn("unsafe", attempt["error"])
        get.assert_not_called()


    def test_load_jsonl_preserves_caller_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "citations.jsonl"
            path.write_text(json.dumps({"request_id": "r1", "title": "T", "teaching_week": 2}) + "\n", encoding="utf-8")
            row = acquire.load_rows(str(path))[0]
        self.assertEqual(row["teaching_week"], 2)
        self.assertEqual(row["request_id"], "r1")

    def test_load_rows_rejects_duplicate_request_id_jsonl(self):
        # request_id is the primary key; duplicates would silently last-wins
        # overwrite in the acquisition merge. load_rows must fail fast.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dup.jsonl"
            path.write_text(
                json.dumps({"request_id": "dup", "title": "A"}) + "\n"
                + json.dumps({"request_id": "dup", "title": "B"}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                acquire.load_rows(str(path))
            self.assertIn("duplicate request_id", str(ctx.exception))
            self.assertIn("dup", str(ctx.exception))

    def test_load_rows_accepts_unique_request_ids(self):
        # Regression guard: distinct ids must still load normally.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ok.jsonl"
            path.write_text(
                json.dumps({"request_id": "a", "title": "A"}) + "\n"
                + json.dumps({"request_id": "b", "title": "B"}) + "\n",
                encoding="utf-8",
            )
            rows = acquire.load_rows(str(path))
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["request_id"] for r in rows}, {"a", "b"})

    def test_load_rows_rejects_duplicate_request_id_ris(self):
        # The RIS branch (parse_ris assigns request_id from ID/AN tags) must
        # also be covered — load_rows calls _reject_duplicate_request_ids
        # after parse_ris, not only after the JSON/JSONL normalize pass.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dup.ris"
            path.write_text(
                "TY  - JOUR\nID  - dup\nTI  - First\nER  -\n"
                "TY  - JOUR\nID  - dup\nTI  - Second\nER  -\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                acquire.load_rows(str(path))
            self.assertIn("duplicate request_id", str(ctx.exception))

    def test_pretty_resolve_envelope_can_be_loaded_by_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resolved.json"
            path.write_text(json.dumps({"command": "resolve", "data": [{"request_id": "r1", "title": "T"}]}, indent=2), encoding="utf-8")
            rows = acquire.load_rows(str(path))
        self.assertEqual(rows[0]["request_id"], "r1")

    def test_long_inline_citation_is_parsed_before_path_probe(self):
        citation = json.dumps({"title": "x" * 500})
        self.assertEqual(acquire.load_citation(citation)["title"], "x" * 500)

    def test_output_redacts_signed_url_queries_and_userinfo(self):
        payload = {"candidate_urls": [
            "https://user:secret@example.org/paper.pdf?article=3469&context=ajte&token=TOPSECRET&code=AUTHCODE&state=OAUTHSTATE&SAMLResponse=SECRET&RelayState=STATE&AWSAccessKeyId=AWSKEY&GoogleAccessId=GKEY#frag"
        ]}
        safe = acquire.redact_for_output(payload)
        serialized = json.dumps(safe)
        for secret in ("TOPSECRET", "AUTHCODE", "OAUTHSTATE", "SECRET", "STATE", "AWSKEY", "GKEY", "secret"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(safe["candidate_urls"], ["https://example.org/paper.pdf?article=3469&context=ajte"])

    def test_state_and_nonce_are_always_removed_while_routing_survives(self):
        url = "https://repository.example.org/item?article=3469&state=published"
        redacted = acquire.redact_for_output(url)
        self.assertEqual(
            dict(parse_qsl(urlparse(redacted).query, keep_blank_values=True)),
            {"article": "3469"},
        )

    def test_compound_secret_keys_and_matrix_sessions_are_never_persisted(self):
        value = (
            "HTTPS://user:password@example.org/openurl;PHPSESSID=PATH_SECRET?"
            "article=3469&session_token=QUERY_SECRET"
            "&code_verifier=PKCE_SECRET&device_code=DEVICE_SECRET"
            "&user_code=USER_SECRET"
            "&%EF%BD%94%EF%BD%8F%EF%BD%8B%EF%BD%85%EF%BD%8E=FULLWIDTH_SECRET"
            "&public=ok"
        )
        redacted = acquire.redact_for_output(value)

        self.assertEqual(
            redacted,
            "https://example.org/openurl?article=3469&public=ok",
        )
        for secret in (
            "PATH_SECRET",
            "QUERY_SECRET",
            "PKCE_SECRET",
            "DEVICE_SECRET",
            "USER_SECRET",
            "FULLWIDTH_SECRET",
            "password",
        ):
            self.assertNotIn(secret, redacted)

    def test_output_scrubs_relative_and_nested_secret_assignments(self):
        value = (
            "failed GET /works?per-page=5&api_key=RELATIVE_SECRET "
            "bare session token=BARE_SECRET "
            "redirect=token%3DNESTED_SECRET "
            "foo[token]=BRACKET_SECRET "
            "%2574oken=DOUBLE_SECRET"
        )
        redacted = acquire.redact_for_output(value)

        self.assertIn("failed GET /works", redacted)
        for secret in (
            "RELATIVE_SECRET",
            "BARE_SECRET",
            "NESTED_SECRET",
            "BRACKET_SECRET",
            "DOUBLE_SECRET",
        ):
            self.assertNotIn(secret, redacted)

    def test_output_scrubs_encoded_nested_path_urls_and_network_userinfo(self):
        value = {
            "nested_path": (
                "https://example.org/proxy/"
                "https%3A%2F%2Fcdn.example%2Ffile%3Ftoken%3DPATH_SECRET"
            ),
            "network_ref": (
                "//user:password@example.org/file?token=NETWORK_SECRET"
            ),
        }
        redacted = acquire.redact_for_output(value)
        serialized = json.dumps(redacted)

        self.assertIn("/proxy/redacted", redacted["nested_path"])
        self.assertEqual(redacted["network_ref"], "//example.org/file")
        for secret in ("PATH_SECRET", "NETWORK_SECRET", "user", "password"):
            self.assertNotIn(secret, serialized)

    def test_auth_callbacks_and_nested_multi_encoded_secrets_are_redacted(self):
        callback = (
            "https://connect.openathens.net/saml/2/auth?"
            "response_type=code&scope=openid&client_id=reader&state=CALLBACK_STATE"
            "&nonce=CALLBACK_NONCE&redirect_uri=https%3A%2F%2Fpublisher.example%2Fprivate"
        )
        inner = "https://publisher.example/article?id=42&token=NESTED_TOKEN"
        nested = (
            "https://go.openathens.net/redirector/example.edu?"
            f"url={quote(quote(inner, safe=''), safe='')}"
            "&amp;%252574oken=TRIPLE_TOKEN"
        )
        redacted = acquire.redact_for_output({"callback": callback, "nested": nested})
        serialized = json.dumps(redacted)

        for secret in (
            "CALLBACK_STATE",
            "CALLBACK_NONCE",
            "NESTED_TOKEN",
            "TRIPLE_TOKEN",
        ):
            self.assertNotIn(secret, serialized)
        self.assertEqual(urlparse(redacted["callback"]).query, "")
        outer = dict(parse_qsl(urlparse(redacted["nested"]).query, keep_blank_values=True))
        nested_query = dict(parse_qsl(urlparse(outer["url"]).query, keep_blank_values=True))
        self.assertEqual(nested_query, {"id": "42"})

    def test_failed_direct_download_redacts_auth_final_url(self):
        callback = (
            "https://connect.openathens.net/saml/2/auth?"
            "response_type=code&state=FINAL_STATE&nonce=FINAL_NONCE"
        )
        response = FakeResponse(
            b"<html>Please sign in with OpenAthens</html>",
            content_type="text/html",
            url=callback,
        )
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
            acquire, "_is_safe_public_https_url", return_value=True
        ), mock.patch.object(acquire.requests, "get", return_value=response):
            path, attempt = acquire._download_to_temp(
                "https://example.test/paper.pdf",
                Path(directory),
                1,
            )

        self.assertIsNone(path)
        self.assertEqual(attempt["error"], "authentication required")
        self.assertEqual(attempt["final_url"], "https://connect.openathens.net/saml/2/auth")
        self.assertNotIn("FINAL_", json.dumps(attempt))

    def test_request_exceptions_never_persist_relative_url_secrets(self):
        failure = acquire.requests.ConnectionError(
            "Max retries exceeded with url: "
            "/works?per-page=5&api_key=RELATIVE_SECRET"
        )
        with mock.patch.object(acquire.requests, "get", side_effect=failure):
            _, api_error = acquire._api_json(
                "https://api.openalex.org/works",
                params={"api_key": "RELATIVE_SECRET"},
                headers=None,
                timeout=1,
            )
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
            acquire,
            "_is_safe_public_https_url",
            return_value=True,
        ), mock.patch.object(acquire.requests, "get", side_effect=failure):
            _, download_attempt = acquire._download_to_temp(
                "https://example.org/paper.pdf?api_key=RELATIVE_SECRET",
                Path(directory),
                timeout=1,
            )

        serialized = json.dumps({
            "api_error": api_error,
            "download_error": download_attempt.get("error"),
        })
        self.assertNotIn("RELATIVE_SECRET", serialized)
        self.assertIn("ConnectionError", serialized)

    def test_query_addressed_repository_url_survives_resolve_fetch_round_trip(self):
        url = "https://repository.example.org/cgi/viewcontent.cgi?article=3469&context=ajte"
        safe = acquire.redact_for_output({"data": [{"request_id": "r1", "title": "T", "status": "resolved", "pdf_url": url}]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resolved.json"
            path.write_text(json.dumps(safe, indent=2), encoding="utf-8")
            row = acquire.load_rows(str(path))[0]
        self.assertEqual(row["pdf_url"], url)

    def test_conflicting_doi_overrides_matching_title(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong-doi.pdf"
            path.write_bytes(pdf_bytes("Right Article", subject="doi:10.9999/wrong"))
            citation = acquire.normalize_citation({
                "title": "Right Article", "authors": ["Jane Doe"], "doi": "10.1234/expected",
            })
            metadata_only = acquire.validate_pdf(path, citation)
            with mock.patch.object(acquire, "_pdf_text", return_value="Right Article Jane Doe DOI:10.1234/expected"):
                matching_front = acquire.validate_pdf(path, citation)
        for doi_found, validation in [(False, metadata_only), (True, matching_front)]:
            with self.subTest(doi_found=doi_found):
                self.assertTrue(validation["valid"])
                self.assertEqual(validation["evidence"]["doi_found"], doi_found)
                self.assertTrue(validation["evidence"]["doi_conflict"])
                self.assertFalse(validation["identity_match"])

    def test_title_author_year_gate_rejects_title_only_and_wrong_year(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reading.pdf"
            path.write_bytes(pdf_bytes(
                "Expected Reading",
                subject="Published 1999",
                extra_metadata={"/CreationDate": "D:20240101000000"},
            ))
            title_only = acquire.validate_pdf(path, acquire.normalize_citation({"title": "Expected Reading"}))
            wrong_year = acquire.validate_pdf(
                path,
                acquire.normalize_citation({"title": "Expected Reading", "authors": ["Jane Doe"], "year": 2024}),
            )
        self.assertFalse(title_only["identity_match"])
        self.assertFalse(wrong_year["identity_match"])

    def test_title_author_year_can_confirm_pdf_when_expected_doi_is_not_extractable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reading.pdf"
            path.write_bytes(pdf_bytes("Expected Reading", subject="Published 2024"))
            validation = acquire.validate_pdf(
                path,
                acquire.normalize_citation({
                    "title": "Expected Reading",
                    "authors": ["Jane Doe"],
                    "year": 2024,
                    "doi": "10.1234/expected",
                }),
            )
        self.assertTrue(validation["identity_match"])
        self.assertEqual(validation["identity_method"], "title_author_year")
        self.assertTrue(validation["evidence"]["year_exact_found"])

    def test_secondary_text_extractor_recovers_exact_doi_and_records_trace(self):
        citation = acquire.normalize_citation({
            "title": "A Review into Effective Classroom Management",
            "authors": ["Franklin, Hayley"],
            "year": 2019,
            "doi": "10.11114/jets.v7i12.4491",
            "pages": "1",
        })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "two-column.pdf"
            path.write_bytes(pdf_bytes("layout-artifact", page_count=12))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=["doi:10.11114/j", "doi:10.11114/j"],
            ), mock.patch.object(
                acquire,
                "_pdftotext_identity_text",
                return_value=(
                    "A Review into Effective Classroom Management Franklin 2019 "
                    "doi:10.11114/jets.v7i12.4491",
                    {
                        "backend": "pdftotext",
                        "available": True,
                        "used": True,
                        "pages": [1, 8],
                        "chars": 100,
                        "error": None,
                    },
                ),
            ):
                validation = acquire.validate_pdf(path, citation)
        self.assertTrue(validation["identity_match"])
        self.assertEqual(validation["identity_method"], "doi")
        self.assertIn("10.11114/jets.v7i12.4491", validation["evidence"]["trusted_doi_candidates"])
        self.assertIsNone(validation["evidence"]["expected_page_span"])
        self.assertIsNone(validation["evidence"]["expected_page_bounds"])
        self.assertEqual(validation["decision_trace"]["decision"], "existing")
        self.assertEqual(validation["decision_trace"]["accepted_by"], "doi")
        self.assertTrue(
            validation["decision_trace"]["text_extraction"][1]["used"]
        )

    def test_exact_doi_accepts_documented_one_page_citation_range_correction(self):
        # Synthetic DOI: the case is the 292–311 citation vs. the 293–311 printed span.
        citation = acquire.normalize_citation({
            "title": "Expected Reading",
            "authors": ["Crawshaw, Michael"],
            "year": 2015,
            "doi": "10.1177/0004944123456789",
            "pages": "292-311",
        })
        identity = (
            "Expected Reading Michael Crawshaw 2015, Vol. 59(3) 293–311 "
            "DOI: 10.1177/0004944123456789"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "publisher-pagination-correction.pdf"
            path.write_bytes(pdf_bytes("Expected Reading", page_count=19))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[identity, identity],
            ), mock.patch.object(
                acquire,
                "_pdftotext_identity_text",
                return_value=(
                    identity,
                    {
                        "backend": "pdftotext",
                        "available": True,
                        "used": True,
                        "pages": [1, 8],
                        "chars": len(identity),
                        "error": None,
                    },
                ),
            ):
                validation = acquire.validate_pdf(path, citation)
        self.assertFalse(validation["evidence"]["page_range_complete"])
        self.assertEqual(
            validation["evidence"]["document_page_bounds"],
            [293, 311],
        )
        self.assertTrue(
            validation["evidence"]["document_page_range_correction"]
        )
        self.assertTrue(validation["identity_match"])
        self.assertTrue(validation["evidence"]["title_author_year_match"])

    def test_cited_front_page_doi_is_not_negative_identity_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reading.pdf"
            path.write_bytes(pdf_bytes("Expected Reading", subject="Published 2024"))
            citation = acquire.normalize_citation({
                "title": "Expected Reading",
                "authors": ["Jane Doe"],
                "year": 2024,
                "doi": "10.1234/expected",
            })
            cited_reference = "Expected Reading Jane Doe 2024 References doi:10.9999/cited-work"
            with mock.patch.object(acquire, "_pdf_text", side_effect=[cited_reference, cited_reference]):
                validation = acquire.validate_pdf(path, citation)
        self.assertFalse(validation["evidence"]["doi_conflict"])
        self.assertTrue(validation["identity_match"])

    def test_exact_isbn_rejects_explicit_edition_conflict(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.pdf"
            path.write_bytes(pdf_bytes(
                "Expected Reading",
                subject="Published 2024, Third edition, ISBN 9781111111113",
            ))
            matching = acquire.validate_pdf(
                path,
                acquire.normalize_citation({
                    "title": "Expected Reading",
                    "authors": ["Jane Doe"],
                    "year": 2024,
                    "isbn": "9781111111113",
                    "edition": "Third edition",
                }),
            )
            validation = acquire.validate_pdf(
                path,
                acquire.normalize_citation({
                    "title": "Expected Reading",
                    "authors": ["Jane Doe"],
                    "year": 2024,
                    "isbn": "9781111111113",
                    "edition": "Second edition",
                }),
            )
        self.assertTrue(validation["evidence"]["isbn_found"])
        self.assertTrue(validation["evidence"]["edition_conflict"])
        self.assertFalse(validation["identity_match"])
        self.assertFalse(validation["decision_trace"]["checks"]["isbn_exact"])
        self.assertTrue(matching["identity_match"])
        self.assertEqual(matching["identity_method"], "isbn")
        self.assertTrue(matching["decision_trace"]["checks"]["isbn_exact"])

    def test_numeric_page_range_rejects_incomplete_excerpt(self):
        citation = acquire.normalize_citation({
            "title": "Expected Reading",
            "authors": ["Jane Doe"],
            "year": 2024,
            "pages": "21-34",
        })
        with tempfile.TemporaryDirectory() as directory:
            short_path = Path(directory) / "short.pdf"
            complete_path = Path(directory) / "complete.pdf"
            short_path.write_bytes(pdf_bytes("Expected Reading", subject="Published 2024", page_count=1))
            complete_path.write_bytes(pdf_bytes("Expected Reading", subject="Published 2024", page_count=14))
            short = acquire.validate_pdf(short_path, citation)
            complete = acquire.validate_pdf(complete_path, citation)
        self.assertFalse(short["evidence"]["page_range_complete"])
        self.assertFalse(short["identity_match"])
        self.assertTrue(complete["evidence"]["page_range_complete"])
        self.assertTrue(complete["identity_match"])

    def test_chapter_excerpt_accepts_exact_chapter_container_author_year_and_span(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "isbn": "1136636625",
            "edition": "2nd ed.",
            "pages": "page 8-14",
        })
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, Taylor & Francis Group, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chapter.pdf"
            path.write_bytes(pdf_bytes(
                "someTitle",
                author="someAuthor",
                page_count=7,
                extra_metadata={
                    "/Keywords": (
                        "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
                        "A Practical Guide, Taylor & Francis Group, 2012."
                    )
                },
            ))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(),
            ):
                validation = acquire.validate_pdf(path, citation)
        self.assertTrue(validation["valid"])
        self.assertTrue(validation["identity_match"])
        self.assertEqual(validation["identity_method"], "chapter_excerpt")
        self.assertTrue(validation["evidence"]["chapter_excerpt_match"])
        self.assertTrue(validation["evidence"]["chapter_number_found"])
        self.assertTrue(validation["evidence"]["container_title_phrase_found"])
        self.assertTrue(validation["evidence"]["year_exact_found"])
        self.assertTrue(validation["evidence"]["page_span_exact"])
        self.assertFalse(validation["evidence"]["isbn_found"])
        self.assertFalse(validation["evidence"]["edition_found"])

    def test_chapter_excerpt_rejects_wrong_container_or_nonexact_physical_span(self):
        base = {
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "isbn": "1136636625",
            "edition": "2nd ed.",
            "pages": "8-14",
        }
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            wrong_container_path = Path(directory) / "wrong-container.pdf"
            wrong_span_path = Path(directory) / "wrong-span.pdf"
            wrong_container_path.write_bytes(pdf_bytes("someTitle", page_count=7))
            wrong_span_path.write_bytes(pdf_bytes("someTitle", page_count=8))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text, front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(),
            ):
                wrong_container = acquire.validate_pdf(
                    wrong_container_path,
                    acquire.normalize_citation({
                        **base,
                        "container_title": "A different container",
                    }),
                )
                wrong_span = acquire.validate_pdf(
                    wrong_span_path,
                    acquire.normalize_citation(base),
                )
        self.assertFalse(wrong_container["evidence"]["container_title_phrase_found"])
        self.assertFalse(wrong_container["identity_match"])
        self.assertTrue(wrong_span["evidence"]["page_range_complete"])
        self.assertFalse(wrong_span["evidence"]["page_span_exact"])
        self.assertFalse(wrong_span["identity_match"])

    def test_chapter_excerpt_rejects_wrong_chapter_number_or_adjacent_year(self):
        base = {
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "isbn": "1136636625",
            "pages": "8-14",
        }
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chapter.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text, front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(),
            ):
                wrong_number = acquire.validate_pdf(
                    path,
                    acquire.normalize_citation({
                        **base,
                        "title": "Factors affecting learning (Chapter 3)",
                    }),
                )
                adjacent_year = acquire.validate_pdf(
                    path,
                    acquire.normalize_citation({**base, "year": 2013}),
                )
        self.assertFalse(wrong_number["evidence"]["chapter_number_found"])
        self.assertFalse(wrong_number["identity_match"])
        self.assertTrue(adjacent_year["evidence"]["year_found"])
        self.assertFalse(adjacent_year["evidence"]["year_exact_found"])
        self.assertFalse(adjacent_year["identity_match"])

    def test_chapter_cannot_pass_via_container_isbn_when_chapter_is_wrong(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Expected chapter (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Expected textbook",
            "authors": ["Doe, Jane"],
            "year": 2012,
            "isbn": "9781136636622",
            "doi": "10.1234/chapter",
            "edition": "2nd ed.",
            "pages": "8-14",
        })
        wrong_chapter = (
            "3 Different chapter\n"
            "Doe, Jane. Expected textbook, Second edition, 2012. "
            "ISBN 9781136636622. DOI:10.1234/chapter"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong-chapter.pdf"
            path.write_bytes(pdf_bytes(
                "Expected textbook",
                author="Jane Doe",
                subject="Second edition, 2012, ISBN 9781136636622",
                page_count=7,
            ))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                return_value=wrong_chapter,
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(title="Expected chapter"),
            ):
                validation = acquire.validate_pdf(path, citation)
                doi_only = acquire.validate_pdf(
                    path, acquire.normalize_citation({**citation, "isbn": None}),
                )

        for isbn_found, result in [(True, validation), (False, doi_only)]:
            with self.subTest(isbn_found=isbn_found):
                self.assertTrue(result["valid"])
                self.assertEqual(result["evidence"]["isbn_found"], isbn_found)
                self.assertTrue(result["evidence"]["doi_found"])
                self.assertFalse(result["evidence"]["chapter_excerpt_match"])
                self.assertFalse(result["identity_match"])
                self.assertIsNone(result["identity_method"])

    def test_chapter_excerpt_rejects_wrong_equal_length_printed_page_sequence(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "pages": "8-14",
        })
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong-pages.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(101, 107),
            ):
                validation = acquire.validate_pdf(path, citation)

        self.assertTrue(validation["evidence"]["page_span_exact"])
        self.assertFalse(validation["evidence"]["printed_page_labels_match"])
        self.assertFalse(validation["identity_match"])

    def test_chapter_excerpt_rejects_explicit_competing_opening_page_label(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "pages": "8-14",
        })
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        page_texts = [
            "7 Factors affecting learning",
            *[f"{label} Factors affecting learning" for label in range(9, 15)],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong-opening-page.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=page_texts,
            ):
                validation = acquire.validate_pdf(path, citation)

        self.assertFalse(validation["evidence"]["printed_page_labels_match"])
        self.assertFalse(validation["evidence"]["opening_printed_page_label_omitted"])
        self.assertEqual(
            validation["evidence"]["opening_competing_printed_page_labels"],
            [7],
        )
        self.assertFalse(validation["identity_match"])

    def test_chapter_number_only_does_not_mask_a_competing_opening_page_label(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "pages": "8-14",
        })
        front_text = (
            "Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012.\nChapter 2"
        )
        page_texts = [
            "2\nUnrelated running header\nFactors affecting learning",
            *[f"{label} Factors affecting learning" for label in range(9, 15)],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "competing-chapter-number.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=page_texts,
            ):
                validation = acquire.validate_pdf(path, citation)

        self.assertFalse(validation["evidence"]["opening_printed_page_label_omitted"])
        self.assertEqual(
            validation["evidence"]["opening_competing_printed_page_labels"],
            [2],
        )
        self.assertFalse(validation["identity_match"])

    def test_split_chapter_number_and_title_do_not_mask_an_opening_page_label(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "pages": "8-14",
        })
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        page_texts = [
            "2\nFactors affecting learning",
            *[f"{label} Factors affecting learning" for label in range(9, 15)],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "split-opening-number.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=page_texts,
            ):
                validation = acquire.validate_pdf(path, citation)

        self.assertFalse(validation["evidence"]["opening_printed_page_label_omitted"])
        self.assertEqual(
            validation["evidence"]["opening_competing_printed_page_labels"],
            [2],
        )
        self.assertFalse(validation["identity_match"])

    def test_chapter_excerpt_rejects_ambiguous_noncontiguous_page_request(self):
        citation = acquire.normalize_citation({
            "item_type": "chapter",
            "title": "Factors affecting learning (Chapter 2)",
            "chapter_number": 2,
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "pages": "8-14, 20",
        })
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ambiguous-pages.pdf"
            path.write_bytes(pdf_bytes("someTitle", page_count=7))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(),
            ):
                validation = acquire.validate_pdf(path, citation)

        self.assertIsNone(validation["evidence"]["expected_page_span"])
        self.assertFalse(validation["evidence"]["chapter_excerpt_match"])
        self.assertFalse(validation["identity_match"])

    def test_chapter_excerpt_does_not_relax_articles_or_explicit_conflicts(self):
        base = {
            "title": "Factors affecting learning (Chapter 2)",
            "container_title": "Dyslexia, dyscalculia and mathematics: A practical guide",
            "authors": ["Henderson, A."],
            "year": 2012,
            "isbn": "1136636625",
            "edition": "2nd ed.",
            "pages": "8-14",
        }
        front_text = (
            "2 Factors affecting learning\n"
            "Henderson, Anne. Dyslexia, Dyscalculia and Mathematics: "
            "A Practical Guide, 2012."
        )
        with tempfile.TemporaryDirectory() as directory:
            article_path = Path(directory) / "article.pdf"
            conflict_path = Path(directory) / "conflict.pdf"
            article_path.write_bytes(pdf_bytes("someTitle", page_count=7))
            conflict_path.write_bytes(pdf_bytes(
                "someTitle",
                page_count=7,
                extra_metadata={
                    "/Subject": "Third edition, ISBN 9789999999991",
                },
            ))
            with mock.patch.object(
                acquire,
                "_pdf_text",
                side_effect=[front_text, front_text, front_text, front_text],
            ), mock.patch.object(
                acquire,
                "_pdf_page_texts",
                return_value=chapter_page_texts(),
            ):
                article = acquire.validate_pdf(
                    article_path,
                    acquire.normalize_citation({**base, "item_type": "article"}),
                )
                conflict = acquire.validate_pdf(
                    conflict_path,
                    acquire.normalize_citation({**base, "item_type": "chapter"}),
                )
        self.assertFalse(article["evidence"]["chapter_excerpt_match"])
        self.assertFalse(article["identity_match"])
        self.assertTrue(conflict["evidence"]["isbn_conflict"])
        self.assertTrue(conflict["evidence"]["edition_conflict"])
        self.assertFalse(conflict["identity_match"])


class ValidationLayeringTests(unittest.TestCase):
    """Public PDF-integrity diagnostics for validation failures."""


    # --- check_pdf_integrity --------------------------------------------

    def test_check_pdf_integrity_returns_subset_without_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper.pdf"
            path.write_bytes(pdf_bytes("Anything", page_count=3))
            result = acquire.check_pdf_integrity(path)
        self.assertTrue(result["valid"])
        self.assertTrue(result["signature_valid"])
        self.assertTrue(result["eof_marker_valid"])
        self.assertTrue(result["parse_valid"])
        self.assertEqual(result["page_count"], 3)
        self.assertIsNotNone(result["sha256"])
        # Identity layer is absent: integrity-only is the trusted-source stop.
        self.assertFalse(result["identity_match"])
        self.assertIsNone(result["identity_method"])
        self.assertEqual(result["evidence"], {})
        self.assertEqual(result["decision_trace"]["decision"], "ambiguous_match")
        self.assertEqual(
            result["decision_trace"]["checks"],
            {"pdf_integrity": True},
        )

    def test_check_pdf_integrity_rejects_bad_signature_without_reading(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "not-a-pdf.bin"
            path.write_bytes(b"plain text, no pdf here at all" + b"%%EOF")
            result = acquire.check_pdf_integrity(path)
        self.assertFalse(result["valid"])
        self.assertFalse(result["signature_valid"])
        self.assertEqual(result["errors"], ["missing PDF signature"])
        self.assertEqual(
            result["decision_trace"]["checks"],
            {"pdf_integrity": False},
        )

    def test_check_pdf_integrity_missing_file(self):
        result = acquire.check_pdf_integrity(Path("/nonexistent/path.pdf"))
        self.assertFalse(result["valid"])
        self.assertEqual(result["errors"], ["file not found"])


class OpenAlexOAEnhancementTests(unittest.TestCase):
    """Cover the OpenAlex OA-location enhancement: mailto polite pool and
    surfacing additional open locations beyond best_oa_location."""

    def setUp(self):
        acquire._clear_provider_credential_cache_for_tests()

    def test_mailto_is_sent_when_env_set(self):
        calls = {}

        def fake_api(url, *, params, headers, timeout):
            calls.update(params=params)
            return {"results": []}, None

        with mock.patch.object(acquire, "_api_json", side_effect=fake_api), \
             mock.patch.dict(os.environ, {"LITERATURE_ACQUISITION_OPENALEX_MAILTO": "researcher@example.org"}):
            acquire._openalex({"doi": "10.1/x"}, timeout=5)
        self.assertEqual(calls["params"].get("mailto"), "researcher@example.org")

    def test_mailto_absent_when_env_unset(self):
        calls = {}

        def fake_api(url, *, params, headers, timeout):
            calls.update(params=params)
            return {"results": []}, None

        env = {k: v for k, v in os.environ.items() if "MAILTO" not in k}
        with mock.patch.object(acquire, "_api_json", side_effect=fake_api), \
             mock.patch.dict(os.environ, env, clear=True):
            acquire._openalex({"doi": "10.1/x"}, timeout=5)
        self.assertNotIn("mailto", calls["params"])

    def test_additional_oa_locations_become_separate_candidates(self):
        # best_oa_location has no pdf_url, but locations carries a repository
        # copy. The repository copy must surface as an openalex_oa candidate so
        # the resolver can still reach an open copy.
        payload = {
            "results": [
                {
                    "title": "Open paper",
                    "doi": "10.1/open",
                    "authorships": [],
                    "publication_year": 2024,
                    "best_oa_location": {"landing_page_url": "https://pub.example/open"},
                    "primary_location": {},
                    "locations": [
                        {"is_oa": False, "pdf_url": "https://closed.example/private.pdf"},
                        {"pdf_url": "https://unknown.example/paper.pdf"},
                        {"is_oa": True, "pdf_url": None},
                        {"is_oa": True, "pdf_url": "https://repo.example/open.pdf", "landing_page_url": "https://repo.example/open", "version": "submittedVersion"},
                        {"is_oa": True, "pdf_url": "https://repo.example/open.pdf"},  # duplicate, deduped
                        {"is_oa": True, "pdf_url": "https://other.example/copy.pdf", "version": "publishedVersion"},
                    ],
                }
            ]
        }

        def fake_api(url, *, params, headers, timeout):
            return payload, None

        with mock.patch.object(acquire, "_api_json", side_effect=fake_api):
            candidates, attempt = acquire._openalex({"doi": "10.1/open"}, timeout=5)
        pdf_urls = [c.get("pdf_url") for c in candidates if c.get("pdf_url")]
        self.assertIn("https://repo.example/open.pdf", pdf_urls)
        self.assertIn("https://other.example/copy.pdf", pdf_urls)
        self.assertNotIn("https://closed.example/private.pdf", pdf_urls)
        self.assertNotIn("https://unknown.example/paper.pdf", pdf_urls)
        # No duplicate entries for the same pdf_url
        self.assertEqual(pdf_urls.count("https://repo.example/open.pdf"), 1)
        # The two OA copies are tagged openalex_oa; the primary is openalex.
        sources = {c.get("source") for c in candidates}
        self.assertIn("openalex", sources)
        self.assertIn("openalex_oa", sources)


if __name__ == "__main__":
    unittest.main()
