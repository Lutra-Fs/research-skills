"""Workflow tests: acquire's download→validate→publish→finish path over mocked HTTP, ``access --page``
evidence (generic metadata probe plus provider controls), and the public ``search.request_s2``."""

import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts/literature"))
import acquisition as acq  # noqa: E402
import cli  # noqa: E402
import institutional  # noqa: E402
import publisher_discovery as publisher  # noqa: E402
import search  # noqa: E402
import workflows as w  # noqa: E402
from store import Project  # noqa: E402
from pypdf import PdfWriter  # noqa: E402

DOI = "10.1000/test"
PDF_URL = "https://repository.example.org/downloads/paper.pdf"
_HOME = None
_ENV = None


def setUpModule():
    # Keep the institutional adapter loader away from the host's ~/.config and env.
    global _HOME, _ENV
    _HOME = tempfile.TemporaryDirectory()
    _ENV = mock.patch.dict(os.environ, {"HOME": _HOME.name})
    _ENV.start()
    os.environ.pop(institutional.PLUGIN_ENV_VAR, None)
    institutional.reset_institution_adapter()


def tearDownModule():
    institutional.reset_institution_adapter()
    _ENV.stop()
    _HOME.cleanup()


class FakeResponse:
    def __init__(self, body=b"", status=200, content_type="application/pdf", url=PDF_URL):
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


def pdf_bytes(title="An education paper", doi=DOI):
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.add_metadata({"/Title": title, "/Author": "Jane Doe", "/Subject": "doi: " + doi})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class AcquirePathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = Project(self.root, create=True, writable=True)
        self.row = {"id": "r1", "title": "An education paper", "authors": ["Jane Doe"], "doi": DOI, "year": 2024}
        w.import_records(self.project, [self.row])

    def tearDown(self):
        self.project.close()
        self.tmp.cleanup()

    def resolved(self):
        return {**self.project.get("r1"), "status": "resolved", "match_method": "doi_exact", "confidence": 1.0,
                "source": "openalex", "landing_url": f"https://doi.org/{DOI}", "pdf_url": PDF_URL,
                "alternate_pdf_urls": [], "attempts": []}

    def acquire_with_http(self, response):
        with mock.patch.object(acq, "resolve_citation", return_value=self.resolved()), \
             mock.patch.object(acq, "_is_safe_public_https_url", return_value=True), \
             mock.patch.object(acq.requests, "get", return_value=response) as get:
            results, code = w.acquire(self.project, ["r1"], timeout=5)
        return results, code, get

    def test_download_validate_publish_finish(self):
        results, code, get = self.acquire_with_http(FakeResponse(pdf_bytes()))
        self.assertEqual(code, 0)
        result = results[0]
        self.assertEqual(result["status"], "downloaded_valid")
        self.assertEqual(result["record_id"], "r1")
        target = Path(result["file_path"])
        self.assertEqual(target.parent, self.project.root / "papers")
        self.assertTrue(target.is_file())
        self.assertEqual(result["validation"]["identity_method"], "doi")
        self.assertEqual(result["validation"]["accepted_by"], "document_identity")
        self.assertEqual(result["validation"]["identity_status"], "matched")
        self.assertTrue(result["validation"]["accepted"])
        self.assertEqual(result["validation"]["source_url"], PDF_URL)
        self.assertEqual(result["resolution"]["pdf_url"], PDF_URL)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["timeout"], 5)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        # The attempt row is finished with full provenance: lookup, selected candidate and validation.
        attempts = self.project.rows("SELECT status, ended_at, details FROM attempts")
        self.assertEqual([(a["status"], a["ended_at"] is not None) for a in attempts], [("downloaded_valid", True)])
        details = json.loads(attempts[0]["details"])
        self.assertEqual(details["download_attempts"][0]["url"], PDF_URL)
        self.assertEqual(details["download_attempts"][0]["status"], "downloaded")
        self.assertEqual(details["download_attempts"][0]["validation"]["sha256"], result["validation"]["sha256"])
        self.assertEqual(details["resolution"]["match_method"], "doi_exact")
        # The file is registered and reusable; staging is empty; the summary reads truth from disk.
        self.assertEqual(len(self.project.available("r1")), 1)
        self.assertEqual(list((self.root / ".literature-staging").iterdir()), [])
        self.assertEqual(self.project.view("r1")["full_text_status"], "available")
        summary = w.summarize_acquire(self.project, results)
        self.assertEqual((summary["total"], summary["available"], summary["missing"], summary["missing_ids"]), (1, 1, 0, []))
        self.assertEqual(summary["records"][0]["full_text"], "available")
        self.assertEqual(summary["records"][0]["file_path"], str(target))
        # A later acquire skips the verified file without touching the resolver.
        with mock.patch.object(acq, "resolve_citation", side_effect=AssertionError("no second lookup")):
            again, code = w.acquire(self.project, ["r1"])
        self.assertEqual((again[0]["status"], code), ("existing", 0))
        self.assertEqual(len(self.project.rows("SELECT id FROM attempts")), 1)

    def test_html_login_response_finishes_as_authentication_required(self):
        login = FakeResponse(b"<html>Please sign in with OpenAthens</html>", content_type="text/html; charset=utf-8")
        results, code, _ = self.acquire_with_http(login)
        self.assertEqual(code, 4)
        self.assertEqual(results[0]["status"], "authentication_required")
        self.assertEqual(results[0]["download_attempts"][0]["error"], "authentication required")
        self.assertEqual([a["status"] for a in self.project.rows("SELECT status FROM attempts")], ["authentication_required"])
        self.assertEqual(self.project.file_rows(), [])
        self.assertEqual(list((self.root / ".literature-staging").iterdir()), [])

    def test_wrong_identity_is_validated_rejected_and_never_published(self):
        results, code, _ = self.acquire_with_http(FakeResponse(pdf_bytes("Another paper", doi="10.1000/other")))
        self.assertEqual(code, 1)
        self.assertEqual(results[0]["status"], "failed")
        outcome = results[0]["download_attempts"][0]
        self.assertEqual(outcome["status"], "downloaded")
        self.assertTrue(outcome["validation"]["valid"])
        self.assertFalse(outcome["validation"]["accepted"])
        self.assertEqual([a["status"] for a in self.project.rows("SELECT status FROM attempts")], ["failed"])
        self.assertEqual(self.project.file_rows(), [])
        self.assertEqual(list((self.root / "papers").glob("*.pdf")) if (self.root / "papers").exists() else [], [])
        self.assertEqual(list((self.root / ".literature-staging").iterdir()), [])

    def test_unresolved_record_records_the_lookup_outcome_without_downloading(self):
        unresolved = {**self.project.get("r1"), "status": "institutional_required", "match_method": "doi_unresolved",
                      "pdf_url": None, "attempts": [], "error": "no exact public PDF match found for supplied DOI"}
        with mock.patch.object(acq, "resolve_citation", return_value=unresolved), \
             mock.patch.object(acq.requests, "get") as get:
            results, code = w.acquire(self.project, ["r1"])
        self.assertEqual((results[0]["status"], code), ("institutional_required", 4))
        get.assert_not_called()
        self.assertEqual([a["status"] for a in self.project.rows("SELECT status FROM attempts")], ["institutional_required"])


PAGE_URL = "https://www.tandfonline.com/doi/full/10.1234/test"
PDF = "https://www.tandfonline.com/doi/pdf/10.1234/test?download=true"


class AccessPageEvidenceTests(unittest.TestCase):
    def citation(self):
        return {"id": "r1", "doi": "10.1234/test", "title": "A classroom study", "candidate_urls": []}

    def page(self, **extra):
        return {"page_url": PAGE_URL, "metadata_dois": ["10.1234/test"], "citation_pdf_urls": [PDF],
                "application_pdf_links": ["/doi/epdf/10.1234/test"], "embed_urls": [], **extra}

    def test_access_merges_generic_metadata_candidates_and_exact_provider_controls(self):
        with mock.patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            result = w.access(self.citation(), self.page(controls=[{"href": PDF, "label": "Download PDF"}]))
        self.assertEqual(result["status"], "needs_action")
        self.assertIsNone(result["entry_url"])
        self.assertEqual(result["institutional_adapter"], {"configured": False})
        self.assertIn("LITERATURE_INSTITUTION_PLUGIN", result["next_action"])
        self.assertEqual(result["page_url"], PAGE_URL)
        urls = [c["url"] for c in result["candidates"]]
        self.assertEqual(urls, [PDF, "https://www.tandfonline.com/doi/epdf/10.1234/test", PDF])
        generic, link, control = result["candidates"]
        self.assertEqual(generic["adapter_id"], "zotero-generic-metadata")
        self.assertEqual(generic["source_signal"], "citation_pdf_url")
        self.assertEqual(generic["provider_profile"], "atypon-journals")
        self.assertEqual(generic["page_identity"], "doi:10.1234/test")
        self.assertTrue(generic["runtime_only"])
        self.assertEqual(link["source_signal"], "application_pdf_link")
        controls = [c for c in result["candidates"] if c["source_signal"] == "supported_provider_control"]
        self.assertEqual(controls, [{"url": PDF, "source_signal": "supported_provider_control"}])
        # Every candidate is JSON-serialisable and the manifest never carries a second copy of the URL.
        self.assertNotIn("retrieval_url", json.dumps(result))

    def test_provider_control_with_mismatched_identity_is_dropped(self):
        page = self.page(citation_pdf_urls=[], application_pdf_links=[],
                         controls=[{"href": "https://www.tandfonline.com/doi/pdf/10.9999/other?download=true", "label": "Download PDF"}])
        with mock.patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            result = w.access(self.citation(), page)
        self.assertEqual(result["candidates"], [])

    def test_cli_access_page_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = Project(root, create=True, writable=True)
            w.import_records(project, [self.citation()])
            evidence = root / "evidence.json"
            evidence.write_text(json.dumps(self.page()))
            out = io.StringIO()
            try:
                with mock.patch.object(institutional, "_is_resolved_public_https_url", return_value=True), redirect_stdout(out):
                    code = cli.main(["access", "r1", "--page", str(evidence), "--project", str(root)])
            finally:
                project.close()
            self.assertEqual(code, 0)
            envelope = json.loads(out.getvalue())
            self.assertEqual(envelope["command"], "access")
            self.assertEqual(envelope["data"]["page_url"], PAGE_URL)
            self.assertIn(PDF, [c["url"] for c in envelope["data"]["candidates"]])


class GenericMetadataProbeTests(unittest.TestCase):
    def evidence(self, **overrides):
        payload = {"page_url": PAGE_URL, "metadata_dois": ["10.1234/test"], "citation_pdf_urls": [PDF],
                   "application_pdf_links": [], "embed_urls": [], **overrides}
        return publisher.PageEvidence.from_mapping(payload, citation_doi="https://doi.org/10.1234/TEST")

    def test_requires_one_metadata_doi_matching_the_citation(self):
        self.assertEqual(len(publisher.discover_generic_pdf_candidates(self.evidence())), 1)
        for payload in ({"metadata_dois": ["10.9999/other"]}, {"metadata_dois": ["10.1234/test", "10.9999/other"]},
                        {"metadata_dois": []}, {"metadata_dois": ["not a doi"]}):
            with self.subTest(payload=payload):
                self.assertEqual(publisher.discover_generic_pdf_candidates(self.evidence(**payload)), ())

    def test_refuses_pages_that_need_interaction_or_are_unsafe(self):
        for payload in ({"candidate_requires_post": True}, {"candidate_requires_form_submission": True},
                        {"candidate_drm_restricted": True}, {"page_url": "http://www.tandfonline.com/doi/full/10.1234/test"},
                        {"page_url": PAGE_URL + "?token=x"}, {"page_url": "https://www.tandfonline.com/login/10.1234/test"},
                        {"page_url": "https://localhost/doi/full/10.1234/test"}, {"page_url": "https://8.8.8.8/doi/full/10.1234/test"},
                        {"page_url": "https://www.tandfonline.com:8443/doi/full/10.1234/test"}):
            with self.subTest(payload=payload):
                self.assertEqual(publisher.discover_generic_pdf_candidates(self.evidence(**payload)), ())

    def test_resolves_relative_candidates_same_origin_only_and_deduplicates(self):
        evidence = self.evidence(citation_pdf_urls=[PDF, "/doi/pdf/10.1234/test?download=true"],
                                 application_pdf_links=["https://cdn.example.org/other.pdf", "javascript:alert(1)",
                                                        "https://www.tandfonline.com/doi/pdf/10.1234/test?download=true&token=x",
                                                        "https://www.tandfonline.com.evil.example/doi/pdf/10.1234/test"],
                                 embed_urls=["https://www.tandfonline.com/doi/epdf/10.1234/test#page=1",
                                             "https://www.tandfonline.com/doi/epdf/10.1234/test"])
        candidates = publisher.discover_generic_pdf_candidates(evidence)
        self.assertEqual([(c.source_signal, c.runtime_url) for c in candidates], [
            ("citation_pdf_url", PDF),
            ("embed", "https://www.tandfonline.com/doi/epdf/10.1234/test"),
        ])
        self.assertEqual(candidates[0].provider_profile, "atypon-journals")
        self.assertNotIn("url", candidates[0].to_manifest())
        self.assertEqual(candidates[0].to_manifest()["source_signal"], "citation_pdf_url")

    def test_caps_candidates_per_page(self):
        evidence = self.evidence(citation_pdf_urls=[f"/doi/pdf/10.1234/test?n={n}" for n in range(10)])
        self.assertEqual(len(publisher.discover_generic_pdf_candidates(evidence)), publisher.MAX_GENERIC_CANDIDATES)

    def test_strict_provider_identities(self):
        self.assertEqual(publisher.provider_page_identity(PAGE_URL), ("tandfonline", "10.1234/test"))
        self.assertEqual(publisher.provider_pdf_identity(PDF), ("tandfonline", "10.1234/test"))
        self.assertEqual(publisher.provider_pdf_identity("https://www.tandfonline.com/doi/pdf/10.1234/test?token=x"), None)
        self.assertEqual(publisher.provider_pdf_identity("https://www.sciencedirect.com/science/article/pii/S0098135923001234/pdfft?md5=0123456789abcdef&pid=1-s2.0-S0098135923001234-main.pdf"),
                         ("sciencedirect", "S0098135923001234"))
        self.assertEqual(publisher.provider_pdf_identity("https://www.sciencedirect.com/science/article/pii/S0098135923001234/pdfft?md5=0123456789abcdef"), None)
        self.assertEqual(publisher.provider_page_identity("https://search.informit.org/doi/abs/10.3316/informit.1234567890"), ("informit", "10.3316/informit.1234567890"))
        self.assertEqual(publisher.provider_page_identity("https://onlinelibrary.wiley.com/doi/10.1000/test"), ("wiley", "10.1000/test"))


class RequestS2Tests(unittest.TestCase):
    def test_request_s2_takes_a_per_call_timeout_without_mutating_the_module_default(self):
        self.assertEqual(search.REQUEST_TIMEOUT, 30)
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"title": "T"}
        with mock.patch.object(search.requests, "get", return_value=ok) as get:
            response = search.request_s2("https://api.semanticscholar.org/graph/v1/paper/X", {"fields": "title"}, timeout=7)
        self.assertIs(response, ok)
        self.assertEqual(get.call_args.kwargs["timeout"], 7)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(search.REQUEST_TIMEOUT, 30)

    def test_cli_details_passes_timeout_through_without_touching_the_global(self):
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"title": "T"}
        out = io.StringIO()
        with mock.patch.object(search.requests, "get", return_value=ok) as get, redirect_stdout(out):
            code = cli.main(["details", "DOI:10.1000/test", "--timeout", "7"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["data"], {"title": "T"})
        self.assertEqual(get.call_args.kwargs["timeout"], 7)
        self.assertEqual(search.REQUEST_TIMEOUT, 30)

    def test_user_agent_and_contact_email_are_neutral(self):
        # USER_AGENT is fixed at import time, so reload the module under each environment and restore it.
        try:
            with mock.patch.dict(os.environ, {"LITERATURE_CONTACT_EMAIL": "lib@example.org", "USER_EMAIL": "other@example.org"}):
                importlib.reload(search)
                self.assertEqual(search.get_headers(), {"User-Agent": "literature-cli/1.0 (mailto:lib@example.org)"})
            with mock.patch.dict(os.environ, {"USER_EMAIL": "other@example.org"}):
                os.environ.pop("LITERATURE_CONTACT_EMAIL", None)
                importlib.reload(search)
                self.assertEqual(search.get_headers(), {"User-Agent": "literature-cli/1.0 (mailto:other@example.org)"})
            with mock.patch.dict(os.environ, {"USER_EMAIL": ""}):
                os.environ.pop("LITERATURE_CONTACT_EMAIL", None)
                importlib.reload(search)
                self.assertEqual(search.get_headers(), {"User-Agent": "literature-cli/1.0 (mailto:anonymous@example.org)"})
        finally:
            importlib.reload(search)

    def test_eric_exposes_full_text_for_both_ed_and_ej_records(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {"response": {"docs": [
            {"id": "EJ123456", "title": "Journal article", "e_fulltextauth": "1"},
            {"id": "ED789012", "title": "Report", "e_fulltextauth": "true"},
            {"id": "EJ999999", "title": "No full text", "e_fulltextauth": "0"},
        ], "numFound": 3}}
        with mock.patch.object(search.requests, "get", return_value=response):
            result = search.search_eric("teacher workload")
        pdfs = {row["id"]: row["pdf_url"] for row in result["data"]}
        self.assertEqual(pdfs, {"EJ123456": "https://files.eric.ed.gov/fulltext/EJ123456.pdf",
                                "ED789012": "https://files.eric.ed.gov/fulltext/ED789012.pdf",
                                "EJ999999": None})


if __name__ == "__main__":
    unittest.main()
