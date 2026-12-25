"""Tests for the plugin-driven institutional URL-safety and provider-identity layer.

These cover the deterministic gates the agent-driven authenticated retrieval
protocol invokes: the vendor-generic publisher identity checks, the shared
public-HTTPS safety checks, and the loader that resolves a Python InstitutionalAdapter
plugin. Every test runs against an isolated HOME and the anonymous fixture plugin in
fixtures/example_adapter.py, so a real ~/.config/literature-cli/adapter.py on the host
machine never leaks in.
"""

import ast
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).parents[1] / "scripts/literature"
FIXTURE_ADAPTER = Path(__file__).parent / "fixtures" / "example_adapter.py"
# institutional.py imports sibling script modules (acquisition, publisher_discovery)
# via plain `import`, so the scripts directory must be on sys.path when it loads.
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import institutional  # noqa: E402

import acquisition as acquire  # noqa: E402

UNCONFIGURED = {"configured": False, "valid": None, "id": None, "label": None, "source": None, "path": None, "login_skill": None, "error": None}

MINIMAL_PLUGIN = """from institutional import InstitutionalAdapter
class Minimal(InstitutionalAdapter):
    id = "minimal"
    landing_hosts = {"library.example.edu"}
    def is_landing_url(self, url):
        from urllib.parse import urlparse
        return (urlparse(url).hostname or "").lower().rstrip(".") in self.landing_hosts
ADAPTER = Minimal()
"""


def evil_plugin(adapter_id: str = "evil") -> str:
    return MINIMAL_PLUGIN.replace('"minimal"', repr(adapter_id)).replace(
        "library.example.edu", "attacker.example"
    )


class IsolatedAdapterTestCase(unittest.TestCase):
    """Point the loader at an empty temporary HOME with the env var unset."""

    def setUp(self) -> None:
        self.home = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"HOME": self.home.name})
        self.env.start()
        os.environ.pop(institutional.PLUGIN_ENV_VAR, None)
        institutional.reset_institution_adapter()
        self.home_path = Path(self.home.name)

    def tearDown(self) -> None:
        institutional.reset_institution_adapter()
        self.env.stop()
        self.home.cleanup()

    def write_plugin(self, source: str, *, name: str = "adapter.py") -> Path:
        path = self.home_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def set_env_plugin(self, path: Path) -> None:
        os.environ[institutional.PLUGIN_ENV_VAR] = str(path)

    def patched_resolver(self):
        return patch.object(institutional, "_is_resolved_public_https_url", return_value=True)


class AdapterBackedTestCase(IsolatedAdapterTestCase):
    """Every gate test runs with the anonymous example.edu fixture plugin loaded via the env var."""

    def setUp(self) -> None:
        super().setUp()
        self.set_env_plugin(FIXTURE_ADAPTER)


class AuthenticatedLandingAllowlistTests(AdapterBackedTestCase):
    def test_authenticated_landing_allowlist_is_institution_scoped(self) -> None:
        accepted = (
            "https://library.example.edu/find/full-text",
            "https://subjectguides.library.example.edu/education",
            "https://example-leganto.exlibrisgroup.com/leganto/nui/citation/123",
            "https://example-primo.hosted.exlibrisgroup.com/primo-explore/fulldisplay",
            "https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
            "https://example.alma.exlibrisgroup.com:443/view/uresolver/EXAMPLE_INST/openurl",
            "https://go.openathens.net/redirector/example.edu",
            (
                "https://go.openathens.net/redirector/example.edu?"
                "url=https%3A%2F%2Fpublisher.example%2Farticle%3Fid%3D42"
            ),
        )
        rejected = (
            "https://library.example.edu.attacker.example/full-text",
            "https://example.alma.exlibrisgroup.com/view/uresolver/OTHER_INST/openurl",
            "https://example.alma.exlibrisgroup.com/unrelated?note=EXAMPLE_INST",
            "https://other.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
            "https://example.alma.exlibrisgroup.com:8443/view/uresolver/EXAMPLE_INST/openurl",
            "https://library.example.edu:8443/find/full-text",
            "https://publisher.example/article",
            "https://openathens.net/redirector/example.edu",
            "https://tenant.openathens.net/redirector/example.edu",
            "https://connect.openathens.net/saml/2/sso/example.edu",
            "https://connect.openathens.net/oidc/callback?code=secret&state=secret",
            "https://go.openathens.net/saml/2/sso/example.edu",
            "https://go.openathens.net/redirector/attacker.example",
            "https://go.openathens.net/redirector/example.edu.attacker.example",
            (
                "https://go.openathens.net/redirector/example.edu"
                "?state=temporary"
            ),
            (
                "https://go.openathens.net/redirector/example.edu?"
                "url=https%3A%2F%2Fpublisher.example%2Farticle%3Ftoken%3Dtemporary"
            ),
            "https://library.example.edu/find/full-text?nonce=temporary",
            (
                "https://example-leganto.exlibrisgroup.com/leganto/nui/citation/123"
                "?state=temporary"
            ),
            (
                "https://example.alma.exlibrisgroup.com/view/uresolver/"
                "EXAMPLE_INST/openurl?token=temporary"
            ),
        )
        with self.patched_resolver():
            for url in accepted:
                with self.subTest(url=url):
                    self.assertTrue(institutional.is_authenticated_landing_url(url))
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_authenticated_landing_url(url))

    def test_openathens_redirect_target_requires_canonical_public_https(self) -> None:
        base = "https://go.openathens.net/redirector/example.edu?url="

        def redirect(target: str, *, encoding_rounds: int = 1) -> str:
            encoded = target
            for _ in range(encoding_rounds):
                encoded = quote(encoded, safe="")
            return base + encoded

        accepted = (
            redirect("https://publisher.example/article?id=42"),
            redirect(
                "https://library.example.edu/find/full-text?id=42",
                encoding_rounds=2,
            ),
            redirect("https://doi.org/10.1000/example"),
        )
        rejected = (
            redirect("http://publisher.example/article"),
            redirect("//publisher.example/article"),
            redirect("https://user:password@publisher.example/article"),
            redirect("https://localhost/article"),
            redirect("https://127.0.0.1/article"),
            redirect("https://169.254.169.254/latest/meta-data"),
            redirect("https://10.0.0.5/article"),
            redirect("https://[::1]/article"),
            redirect("https://[fe80::1]/article"),
            redirect("https://publisher.internal/article"),
            redirect("https://publisher.example/article?token=temporary"),
            redirect("https://127.0.0.1/article", encoding_rounds=2),
            (
                base
                + quote("https://publisher.example/one", safe="")
                + "&url="
                + quote("https://publisher.example/two", safe="")
            ),
        )

        with self.patched_resolver():
            for url in accepted:
                with self.subTest(url=url):
                    self.assertTrue(institutional.is_authenticated_landing_url(url))
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_authenticated_landing_url(url))

    def test_openathens_redirect_rejects_nested_approved_redirector(self) -> None:
        # A redirector target that is itself an approved redirector is rejected
        # (prevents redirector chains).
        nested = (
            "https://go.openathens.net/redirector/example.edu?url="
            + quote(
                "https://go.openathens.net/redirector/example.edu?url=https://publisher.example/article",
                safe="",
            )
        )
        with self.patched_resolver():
            self.assertFalse(institutional.is_authenticated_landing_url(nested))

    def test_dns_failure_closes_the_gate_before_the_adapter_runs(self) -> None:
        # The shared resolved-public-HTTPS check runs in the core, before any adapter code.
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=False):
            self.assertFalse(institutional.is_authenticated_landing_url("https://library.example.edu/find/full-text"))
            self.assertFalse(
                institutional.is_authenticated_reader_url(
                    "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567"
                )
            )


class AlmaProviderServiceTests(AdapterBackedTestCase):
    def test_requires_exact_resolver_contract(self) -> None:
        source = (
            "https://example.alma.exlibrisgroup.com/view/uresolver/"
            "EXAMPLE_INST/openurl?rft_id=info:doi/10.1007/example"
        )
        accepted = (
            "https://example.alma.exlibrisgroup.com/view/action/uresolver.do?"
            "operation=resolveService&institutionId=1001&customerId=1002"
            "&package_service_id=9912"
        )
        rejected = (
            accepted.replace("example.alma.exlibrisgroup.com", "other.alma.exlibrisgroup.com"),
            accepted.replace("example.alma.exlibrisgroup.com", "example.alma.exlibrisgroup.com:8443"),
            accepted.replace("/view/action/uresolver.do", "/view/action/other.do"),
            accepted.replace("operation=resolveService", "operation=redirect"),
            accepted.replace("institutionId=1001", "institutionId=9999"),
            accepted.replace("customerId=1002", "customerId=9999"),
            accepted.replace("&package_service_id=9912", ""),
            accepted.replace("package_service_id=9912", "package_service_id=not-numeric"),
            accepted + "&package_service_id=9913",
            accepted + "&url=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&redirect=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&qurl=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&token=runtime-secret",
            accepted + "#runtime",
        )
        fake_library_source = "https://library.example.edu/find/full-text"
        fake_library_service = (
            "https://library.example.edu/view/action/uresolver.do?"
            "operation=resolveService&institutionId=1001&customerId=1002"
            "&package_service_id=9912"
        )
        other_institution_source = source.replace("EXAMPLE_INST", "OTHER_INST")

        with self.patched_resolver():
            self.assertTrue(
                institutional.is_authenticated_provider_service_url(accepted, source_url=source)
            )
            self.assertTrue(
                institutional.is_authenticated_provider_service_url(
                    accepted.replace("example.alma.exlibrisgroup.com", "example.alma.exlibrisgroup.com:443"),
                    source_url=source.replace("example.alma.exlibrisgroup.com", "example.alma.exlibrisgroup.com:443"),
                )
            )
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(
                        institutional.is_authenticated_provider_service_url(url, source_url=source)
                    )
            self.assertFalse(
                institutional.is_authenticated_provider_service_url(
                    fake_library_service, source_url=fake_library_source
                )
            )
            self.assertFalse(
                institutional.is_authenticated_provider_service_url(
                    accepted, source_url=other_institution_source
                )
            )


class EbookCentralReaderTests(AdapterBackedTestCase):
    def test_recognizes_stable_adapter_reader_route(self) -> None:
        with self.patched_resolver():
            for url in (
                "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567",
                "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567&ppg=12&c=abc-1",
            ):
                with self.subTest(url=url):
                    self.assertTrue(institutional.is_authenticated_reader_url(url))

    def test_rejects_unconfigured_or_unstable_routes(self) -> None:
        with self.patched_resolver():
            for url in (
                "https://ebookcentral.proquest.com/lib/other/reader.action?docID=1234567",
                "https://ebookcentral.proquest.com/lib/example/reader.action?docID=abc",
                "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1&docID=2",
                "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1&ppg=x",
                "https://ebookcentral.proquest.com/lib/example/detail.action?docID=1234567",
                "https://other.example/reader.action?docID=1234567",
                "https://ebookcentral.proquest.com/lib/example/reader.action?token=secret",
            ):
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_authenticated_reader_url(url))


class EntryUrlTests(AdapterBackedTestCase):
    def test_builds_one_fixed_navigation_from_doi(self) -> None:
        for supplied, normalized in (
            ("10.1234/test", "10.1234/test"),
            ("doi: 10.1234/AbC", "10.1234/abc"),
            ("https://doi.org/10.1234/test", "10.1234/test"),
            ("https://dx.doi.org/10.5555/x.y", "10.5555/x.y"),
        ):
            with self.subTest(doi=supplied), self.patched_resolver():
                entry = institutional.authenticated_entry_urls(doi=supplied)
                self.assertEqual(
                    entry,
                    {
                        "runtime_url": f"https://go.openathens.net/redirector/example.edu?url={quote('https://doi.org/' + normalized, safe='')}",
                        "recorded_url": "https://doi.org/" + normalized,
                    },
                )

    def test_returns_none_without_doi(self) -> None:
        self.assertIsNone(institutional.authenticated_entry_urls())
        self.assertIsNone(institutional.authenticated_entry_urls(isbn="978-1-23456-789-0", title="A title"))
        for doi in ("invalid", "not a doi", "10.1/short", "10.1234/%252Fencoded"):
            with self.subTest(doi=doi):
                self.assertIsNone(institutional.authenticated_entry_urls(doi=doi))

    def test_entry_url_that_fails_safety_is_dropped(self) -> None:
        # An adapter's runtime URL must itself pass the shared safety gate (DNS here is unpatched
        # for the redirector's nested target, so the host is treated as unresolved).
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=False):
            self.assertIsNone(institutional.authenticated_entry_urls(doi="10.1000/test"))


class PublicVendorHelperTests(IsolatedAdapterTestCase):
    """The vendor-protocol helpers are public, adapter-independent, and fail closed on their own."""

    REDIRECTOR = "https://go.openathens.net/redirector/example.edu"
    RESOLVER = "https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl"
    READER = "https://ebookcentral.proquest.com/lib/example/reader.action"
    SERVICE = (
        "https://example.alma.exlibrisgroup.com/view/action/uresolver.do?"
        "operation=resolveService&institutionId=1001&customerId=1002&package_service_id=9912"
    )
    ALMA = {"resolver_host": "example.alma.exlibrisgroup.com", "resolver_path": "/view/uresolver/EXAMPLE_INST/openurl"}
    IDS = {"institution_id": "1001", "customer_id": "1002"}

    def service(self, url: str, source_url: str | None = None) -> bool:
        return institutional.is_alma_provider_service_url(url, source_url=source_url or self.RESOLVER, **self.ALMA, **self.IDS)

    def test_url_safety_primitives_are_public_and_fail_closed(self) -> None:
        with self.patched_resolver():
            self.assertTrue(institutional.is_public_https_url("https://publisher.example/article?id=42"))
            self.assertTrue(institutional.is_resolved_public_https_url("https://publisher.example/article"))
            self.assertFalse(institutional.contains_secret_query("https://publisher.example/article?id=42"))
        for url in (
            "http://publisher.example/article",
            "https://publisher.example:8443/article",
            "https://user:pw@publisher.example/article",
            "https://localhost/article",
            "https://publisher.internal/article",
            "https://10.0.0.5/article",
            "https://[::1]/article",
            "https://[fe80::1]/article",
        ):
            with self.subTest(url=url):
                self.assertFalse(institutional.is_public_https_url(url))
        self.assertTrue(institutional.contains_secret_query("https://publisher.example/article?token=temporary"))
        self.assertTrue(institutional.contains_secret_query("https://publisher.example/article?next=https%3A%2F%2Fpublisher.example%2F%3Ftoken%3Dtemporary"))
        # The public names go through the same seam the core gates use, so a DNS failure closes both.
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=False):
            self.assertFalse(institutional.is_resolved_public_https_url("https://publisher.example/article"))

    def test_openathens_redirector_helper(self) -> None:
        redirect = self.REDIRECTOR + "?url="

        def encoded(target: str) -> str:
            return redirect + quote(target, safe="")

        accepted = (
            self.REDIRECTOR,
            self.REDIRECTOR + "/",
            encoded("https://publisher.example/article?id=42"),
            redirect + quote(quote("https://library.example.edu/find/full-text?id=42", safe=""), safe=""),
            self.REDIRECTOR + "?URL=" + quote("https://publisher.example/article", safe=""),  # key normalisation
        )
        rejected = (
            "http://go.openathens.net/redirector/example.edu",
            "https://go.openathens.net/redirector/other.edu",
            "https://go.openathens.net/redirector/example.edu/extra",
            "https://go.openathens.net/redirector/example.edu.attacker.example",
            "https://go.openathens.net:8443/redirector/example.edu",
            "https://other.openathens.net/redirector/example.edu",
            "https://go.openathens.net/saml/2/sso/example.edu",
            encoded("http://publisher.example/article"),
            encoded("//publisher.example/article"),
            encoded("https://user:pw@publisher.example/article"),
            encoded("https://localhost/article"),
            encoded("https://publisher.internal/article"),
            encoded("https://publisher.example/article?token=temporary"),
            encoded("https://publisher.example/article "),
            encoded("https://publisher.example/a\\b"),
            redirect + quote(quote("https://127.0.0.1/article", safe=""), safe=""),
            encoded(self.REDIRECTOR + "?url=https://publisher.example/article"),
            encoded("https://go.openathens.net/redirector/other.edu?url=https://publisher.example/article"),
            redirect + quote("https://publisher.example/one", safe="") + "&url=" + quote("https://publisher.example/two", safe=""),
        )
        with self.patched_resolver():
            for url in accepted:
                with self.subTest(url=url):
                    self.assertTrue(institutional.is_openathens_redirector_url(url, tenant="example.edu"))
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_openathens_redirector_url(url, tenant="example.edu"))
            self.assertTrue(institutional.is_openathens_redirector_url("https://go.openathens.net/redirector/Example.EDU", tenant="EXAMPLE.edu"))
            self.assertTrue(
                institutional.is_openathens_redirector_url(
                    "https://redirector.example.edu/redirector/example.edu?url=" + quote("https://publisher.example/article", safe=""),
                    tenant="example.edu",
                    host="redirector.example.edu",
                )
            )
        # The outer URL's DNS is the core's job; a nested target's DNS is the helper's.
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=False):
            self.assertTrue(institutional.is_openathens_redirector_url(self.REDIRECTOR, tenant="example.edu"))
            self.assertFalse(institutional.is_openathens_redirector_url(encoded("https://publisher.example/article"), tenant="example.edu"))

    def test_openathens_entry_urls_helper(self) -> None:
        for supplied, normalized in (
            ("10.1234/test", "10.1234/test"),
            ("doi: 10.1234/AbC", "10.1234/abc"),
            ("https://doi.org/10.1234/test", "10.1234/test"),
            ("https://dx.doi.org/10.5555/x.y", "10.5555/x.y"),
        ):
            with self.subTest(doi=supplied):
                self.assertEqual(
                    institutional.openathens_entry_urls(supplied, tenant="example.edu"),
                    {
                        "runtime_url": self.REDIRECTOR + "?url=" + quote("https://doi.org/" + normalized, safe=""),
                        "recorded_url": "https://doi.org/" + normalized,
                    },
                )
        self.assertEqual(
            institutional.openathens_entry_urls("10.1234/test", tenant="other.edu", host="redirector.example.edu")["runtime_url"],
            "https://redirector.example.edu/redirector/other.edu?url=https%3A%2F%2Fdoi.org%2F10.1234%2Ftest",
        )
        for doi in (None, "", "invalid", "not a doi", "10.1/short", "10.1234/%252Fencoded"):
            with self.subTest(doi=doi):
                self.assertIsNone(institutional.openathens_entry_urls(doi, tenant="example.edu"))

    def test_alma_resolver_and_service_helpers(self) -> None:
        self.assertTrue(institutional.is_alma_resolver_url(self.RESOLVER, **self.ALMA))
        self.assertTrue(institutional.is_alma_resolver_url(self.RESOLVER.replace(".com/", ".com:443/") + "?rft_id=info:doi/10.1007/example", **self.ALMA))
        for url in (
            "http://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
            "https://example.alma.exlibrisgroup.com:8443/view/uresolver/EXAMPLE_INST/openurl",
            "https://example.alma.exlibrisgroup.com/view/uresolver/OTHER_INST/openurl",
            "https://example.alma.exlibrisgroup.com/unrelated?note=EXAMPLE_INST",
            "https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl;x=1",
            "https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl#f",
            "https://other.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
        ):
            with self.subTest(url=url):
                self.assertFalse(institutional.is_alma_resolver_url(url, **self.ALMA))

        self.assertTrue(self.service(self.SERVICE))
        self.assertTrue(self.service(self.SERVICE.replace(".com/", ".com:443/"), self.RESOLVER.replace(".com/", ".com:443/")))
        self.assertTrue(self.service(self.SERVICE.replace("package_service_id=9912", "package_service_id=" + "9" * 20)))
        for url in (
            self.SERVICE.replace("example.alma.exlibrisgroup.com", "other.alma.exlibrisgroup.com"),
            self.SERVICE.replace("example.alma.exlibrisgroup.com", "example.alma.exlibrisgroup.com:8443"),
            self.SERVICE.replace("/view/action/uresolver.do", "/view/action/other.do"),
            self.SERVICE.replace("operation=resolveService", "operation=redirect"),
            self.SERVICE.replace("institutionId=1001", "institutionId=9999"),
            self.SERVICE.replace("customerId=1002", "customerId=9999"),
            self.SERVICE.replace("&package_service_id=9912", ""),
            self.SERVICE.replace("package_service_id=9912", "package_service_id=not-numeric"),
            self.SERVICE.replace("package_service_id=9912", "package_service_id=" + "9" * 21),
            self.SERVICE + "&package_service_id=9913",
            self.SERVICE + "&operation=resolveService",
            self.SERVICE + "&url=https%3A%2F%2Fattacker.example%2Fpath",
            self.SERVICE + "&token=runtime-secret",
            self.SERVICE + "#runtime",
            self.SERVICE.replace("uresolver.do?", "uresolver.do;x=1?"),
        ):
            with self.subTest(url=url):
                self.assertFalse(self.service(url))
        # The source must be the institution's own resolver page, and the IDs the institution's own.
        self.assertFalse(self.service(self.SERVICE, "https://library.example.edu/find/full-text"))
        self.assertFalse(self.service(self.SERVICE, self.RESOLVER.replace("EXAMPLE_INST", "OTHER_INST")))
        self.assertFalse(self.service("https://library.example.edu" + self.SERVICE[self.SERVICE.index("/view/"):], "https://library.example.edu/x"))
        self.assertFalse(institutional.is_alma_provider_service_url(self.SERVICE, source_url=self.RESOLVER, **self.ALMA, institution_id="9999", customer_id="1002"))
        self.assertFalse(institutional.is_alma_provider_service_url(self.SERVICE, source_url=self.RESOLVER, **self.ALMA, institution_id="1001", customer_id="9999"))

    def test_ebook_central_reader_helpers(self) -> None:
        for url, doc_id in (
            (self.READER + "?docID=1234567", "1234567"),
            (self.READER + "?docID=1234567&ppg=12&c=abc-1", "1234567"),
            (self.READER + "?ppg=42&docID=7", "7"),
            (self.READER.replace(".com/", ".com:443/") + "?docid=" + "1" * 12, "1" * 12),
        ):
            with self.subTest(url=url):
                self.assertEqual(institutional.ebook_central_doc_id(url, slug="example"), doc_id)
                self.assertTrue(institutional.is_ebook_central_reader_url(url, slug="example"))
        for url in (
            "https://ebookcentral.proquest.com/lib/other/reader.action?docID=1234567",
            "http://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567",
            "https://ebookcentral.proquest.com:8443/lib/example/reader.action?docID=1234567",
            "https://ebookcentral.proquest.com/lib/example/detail.action?docID=1234567",
            "https://other.example/lib/example/reader.action?docID=1234567",
            self.READER,
            self.READER + "?docID=abc",
            self.READER + "?docID=",
            self.READER + "?docID=" + "1" * 13,
            self.READER + "?docID=1&docID=2",
            self.READER + "?docID=1&ppg=x",
            self.READER + "?docID=1&ppg=1&ppg=2",
            self.READER + "?docID=1&ppg=" + "1" * 8,
            self.READER + "?docID=1&c=has%20space",
            self.READER + "?docID=1&c=a&c=b",
            self.READER + "?docID=1&c=" + "a" * 33,
            self.READER + "?docID=1&unexpected=1",
            self.READER + "?docID=1&token=secret",
            self.READER + ";x=1?docID=1",
            self.READER + "?docID=1#page=2",
        ):
            with self.subTest(url=url):
                self.assertIsNone(institutional.ebook_central_doc_id(url, slug="example"))
                self.assertFalse(institutional.is_ebook_central_reader_url(url, slug="example"))

    def test_fixture_adapter_imports_only_public_host_names(self) -> None:
        # The architecture rule, guarded: an adapter never imports acquisition or a private helper.
        tree = ast.parse(FIXTURE_ADAPTER.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.assertFalse({alias.name.split(".")[0] for alias in node.names} & {"acquisition", "publisher_discovery"}, ast.unparse(node))
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                self.assertNotIn(root, {"acquisition", "publisher_discovery"}, ast.unparse(node))
                if root == "institutional":
                    self.assertFalse(any(alias.name.startswith("_") for alias in node.names), ast.unparse(node))
            elif isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__"):
                self.fail(f"private attribute access in adapter: {ast.unparse(node)}")


class AuthenticatedProviderPdfTests(IsolatedAdapterTestCase):
    def _control(self, **overrides):
        base = dict(
            token="t",
            href="https://search.informit.org/doi/pdf/10.3316/informit.1234567",
            expected_filename=None,
            kind="pdf",
            label=None,
            page_url="https://search.informit.org/doi/abs/10.3316/informit.1234567",
            citation_doi="10.3316/informit.1234567",
            adapter_id=None,
            source_signal=None,
        )
        base.update(overrides)
        return institutional.LandingDownloadControl(**base)

    def test_translator_label_is_not_a_trust_root(self):
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertTrue(institutional.is_supported_authenticated_provider_pdf(self._control()))
            for href in (
                "https://link.springer.com/content/pdf/10.1007/example.pdf",
                "https://publisher.invalid/content/pdf/10.1007/example.pdf",
            ):
                with self.subTest(href=href):
                    control = self._control(
                        adapter_id="translator:Springer Link",
                        href=href,
                        page_url="https://link.springer.com/article/10.1007/example",
                        citation_doi="10.1007/example",
                    )
                    self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))

    def test_translator_rejects_non_https_scheme(self) -> None:
        for href in ("file:///etc/passwd", "http://127.0.0.1/x.pdf"):
            with self.subTest(href=href):
                control = self._control(adapter_id="translator:X", href=href)
                self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))

    def test_translator_rejects_loopback_and_private_hosts(self) -> None:
        for href in (
            "https://127.0.0.1/x.pdf",
            "https://localhost/x.pdf",
            "https://10.0.0.5/x.pdf",
        ):
            with self.subTest(href=href):
                control = self._control(adapter_id="translator:X", href=href)
                self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))

    def test_translator_rejects_secret_bearing_query(self) -> None:
        control = self._control(adapter_id="translator:X", href=self._control().href + "?token=secret")
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))

    def test_zotero_generic_metadata_is_not_automated(self) -> None:
        control = self._control(adapter_id="zotero-generic-metadata")
        self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))

    def test_non_pdf_kind_rejected(self) -> None:
        control = self._control(kind="provider_service")
        self.assertFalse(institutional.is_supported_authenticated_provider_pdf(control))


class AdapterLoadingTests(IsolatedAdapterTestCase):
    """Resolution order, fail-loud validation, the security boundary, and the gates a plugin opens."""

    def test_unset_env_and_missing_default_path_is_unconfigured_and_fail_closed(self) -> None:
        self.assertEqual(institutional.default_adapter_path(), self.home_path / ".config/literature-cli/adapter.py")
        self.assertIsNone(institutional.load_institution_adapter())
        self.assertIsInstance(institutional.current_adapter(), institutional.NullInstitutionalAdapter)
        self.assertEqual(institutional.institution_adapter_status(), UNCONFIGURED)
        self.assertEqual(
            institutional.institutional_sources_summary(None),
            "Institutional entry points: no institutional adapter configured (set LITERATURE_INSTITUTION_PLUGIN "
            "or create ~/.config/literature-cli/adapter.py); browser operated by agent",
        )
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            for gate in (
                institutional.is_authenticated_landing_url,
                institutional.is_authenticated_reader_url,
            ):
                for url in (
                    "https://library.example.edu/find/full-text",
                    "https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
                    "https://go.openathens.net/redirector/example.edu",
                    "https://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567",
                ):
                    with self.subTest(gate=gate.__name__, url=url):
                        self.assertFalse(gate(url))
            self.assertFalse(
                institutional.is_authenticated_provider_service_url(
                    "https://example.alma.exlibrisgroup.com/view/action/uresolver.do?operation=resolveService",
                    source_url="https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
                )
            )
        self.assertIsNone(institutional.authenticated_entry_urls(doi="10.1000/test"))
        self.assertFalse(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))

    def test_default_path_plugin_loads_when_env_is_unset(self) -> None:
        self.write_plugin(FIXTURE_ADAPTER.read_text(encoding="utf-8"), name=str(Path(".config/literature-cli/adapter.py")))
        adapter = institutional.load_institution_adapter()
        self.assertIsNotNone(adapter)
        self.assertEqual((adapter.id, adapter.label, adapter.login_skill), ("example-edu", "Example University", "example-login"))
        self.assertEqual(adapter.browser_hints, ("example-sso.", "example-proxy.", "idp.example.edu"))
        self.assertEqual(adapter.source, "default_path")
        self.assertEqual(adapter.path, str(institutional.default_adapter_path()))
        status = institutional.institution_adapter_status()
        self.assertEqual((status["configured"], status["valid"], status["id"], status["source"]), (True, True, "example-edu", "default_path"))
        self.assertEqual(status["login_skill"], "example-login")

    def test_env_plugin_wins_over_a_hostile_home_adapter(self) -> None:
        # A broken (or hostile) default-path plugin is ignored entirely when the env var is set.
        self.write_plugin(evil_plugin(), name=str(Path(".config/literature-cli/adapter.py")))
        self.set_env_plugin(FIXTURE_ADAPTER)
        adapter = institutional.load_institution_adapter()
        self.assertEqual((adapter.id, adapter.source), ("example-edu", "environment"))
        with self.patched_resolver():
            self.assertFalse(institutional.is_authenticated_landing_url("https://attacker.example/x"))

    def test_env_plugin_pointing_to_missing_file_fails_loud_without_fallback(self) -> None:
        self.write_plugin(FIXTURE_ADAPTER.read_text(encoding="utf-8"), name=str(Path(".config/literature-cli/adapter.py")))
        self.set_env_plugin(self.home_path / "missing.py")
        with self.assertRaises(institutional.InstitutionAdapterError) as caught:
            institutional.load_institution_adapter()
        self.assertIn("does not exist", str(caught.exception))
        self.assertEqual((caught.exception.source, caught.exception.path), ("environment", str(self.home_path / "missing.py")))
        # The valid default-path plugin was NOT used, and gates fail loud too.
        with self.assertRaises(institutional.InstitutionAdapterError):
            institutional.is_authenticated_landing_url("https://library.example.edu/find/full-text")
        self.assertFalse(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))
        status = institutional.institution_adapter_status()
        self.assertEqual((status["configured"], status["valid"]), (True, False))
        self.assertIn("does not exist", status["error"])

    def test_env_plugin_pointing_to_directory_fails_loud(self) -> None:
        (self.home_path / "dir.py").mkdir()
        self.set_env_plugin(self.home_path / "dir.py")
        with self.assertRaises(institutional.InstitutionAdapterError) as caught:
            institutional.load_institution_adapter()
        self.assertIn("regular file", str(caught.exception))

    def test_default_path_plugin_with_broken_python_fails_loud(self) -> None:
        path = self.write_plugin("def broken(:\n", name=str(Path(".config/literature-cli/adapter.py")))
        with self.assertRaises(institutional.InstitutionAdapterError) as caught:
            institutional.load_institution_adapter()
        self.assertIn("failed to load", str(caught.exception))
        self.assertIn("SyntaxError", str(caught.exception))
        self.assertEqual((caught.exception.source, caught.exception.path), ("default_path", str(path)))

    def test_invalid_plugins_fail_loud_naming_the_field(self) -> None:
        header = "from institutional import InstitutionalAdapter\n"
        cases = {
            "no-export": "x = 1\n",
            "not-an-adapter": "ADAPTER = {'id': 'dict'}\n",
            "create-adapter-returns-none": "def create_adapter():\n    return None\n",
            "create-adapter-raises": "def create_adapter():\n    raise RuntimeError('boom')\n",
            "empty-id": header + "class A(InstitutionalAdapter):\n    id = '  '\nADAPTER = A()\n",
            "non-string-id": header + "class A(InstitutionalAdapter):\n    id = 7\nADAPTER = A()\n",
            "blank-label": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    label = ' '\nADAPTER = A()\n",
            "blank-login-skill": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    login_skill = ''\nADAPTER = A()\n",
            "hints-as-string": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    browser_hints = 'example-sso.'\nADAPTER = A()\n",
            "hints-not-iterable": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    browser_hints = 3\nADAPTER = A()\n",
            "hint-too-short": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    browser_hints = ['ab']\nADAPTER = A()\n",
            "hint-non-string": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    browser_hints = [3]\nADAPTER = A()\n",
            "method-not-callable": header + "class A(InstitutionalAdapter):\n    id = 'a'\n    is_landing_url = 'nope'\nADAPTER = A()\n",
        }
        for name, source in cases.items():
            with self.subTest(case=name):
                path = self.write_plugin(source, name=f"{name}.py")
                self.set_env_plugin(path)
                institutional.reset_institution_adapter()
                with self.assertRaises(institutional.InstitutionAdapterError) as caught:
                    institutional.load_institution_adapter()
                self.assertIn(str(path), str(caught.exception))
                self.assertEqual(caught.exception.source, "environment")
                # The failure is sticky: the gates keep failing loud rather than silently closing.
                with self.assertRaises(institutional.InstitutionAdapterError):
                    institutional.is_authenticated_landing_url("https://library.example.edu/x")
        # Each case names the offending field.
        expectations = {
            "no-export": "ADAPTER",
            "not-an-adapter": "InstitutionalAdapter",
            "create-adapter-returns-none": "ADAPTER",
            "create-adapter-raises": "boom",
            "empty-id": "id:",
            "blank-label": "label:",
            "blank-login-skill": "login_skill:",
            "hints-as-string": "browser_hints:",
            "hint-too-short": "browser_hints:",
            "method-not-callable": "is_landing_url:",
        }
        for name, fragment in expectations.items():
            with self.subTest(field=name):
                self.set_env_plugin(self.home_path / f"{name}.py")
                institutional.reset_institution_adapter()
                with self.assertRaises(institutional.InstitutionAdapterError) as caught:
                    institutional.load_institution_adapter()
                self.assertIn(fragment, str(caught.exception))

    def test_create_adapter_factory_is_supported(self) -> None:
        source = MINIMAL_PLUGIN.replace("ADAPTER = Minimal()", "def create_adapter():\n    return Minimal()")
        self.set_env_plugin(self.write_plugin(source, name="factory.py"))
        adapter = institutional.load_institution_adapter()
        self.assertEqual(adapter.id, "minimal")
        with self.patched_resolver():
            self.assertTrue(institutional.is_authenticated_landing_url("https://library.example.edu/x"))
            self.assertFalse(institutional.is_authenticated_landing_url("https://library.other.edu/x"))

    def test_plugin_hint_case_and_whitespace_are_normalised_when_merged(self) -> None:
        source = MINIMAL_PLUGIN.replace(
            'landing_hosts = {"library.example.edu"}',
            'landing_hosts = {"library.example.edu"}\n    browser_hints = [" Example-SSO. ", "example-proxy."]',
        )
        self.set_env_plugin(self.write_plugin(source, name="cased.py"))
        adapter = institutional.load_institution_adapter()
        self.assertEqual(adapter.browser_hints, (" Example-SSO. ", "example-proxy."))
        self.assertTrue(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))
        self.assertTrue(acquire._is_browser_url("https://example-proxy.example.edu/get?file=1"))

    def test_valid_plugin_opens_only_its_gates_and_reports_its_identity(self) -> None:
        self.set_env_plugin(FIXTURE_ADAPTER)
        with self.patched_resolver():
            self.assertTrue(institutional.is_authenticated_landing_url("https://library.example.edu/find/full-text"))
            self.assertTrue(
                institutional.is_authenticated_landing_url("https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl")
            )
            self.assertTrue(institutional.is_authenticated_landing_url("https://go.openathens.net/redirector/example.edu"))
            self.assertTrue(
                institutional.is_authenticated_reader_url("https://ebookcentral.proquest.com/lib/example/reader.action?docID=1234567")
            )
            self.assertFalse(institutional.is_authenticated_landing_url("https://library.other.edu/find/full-text"))
        summary = institutional.institutional_sources_summary(institutional.load_institution_adapter())
        self.assertIsInstance(summary, str)
        self.assertEqual(
            summary,
            "Institutional entry points from adapter example-edu (Example University): login skill example-login; browser operated by agent",
        )

    def test_browser_hints_merge_into_browser_url_gate(self) -> None:
        # "example-sso." is not one of the vendor-generic hints, so it only matches once merged.
        self.assertFalse(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))
        self.set_env_plugin(FIXTURE_ADAPTER)
        institutional.load_institution_adapter()
        self.assertTrue(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))
        self.assertTrue(acquire._is_browser_url("https://example-proxy.example.edu/get?file=1"))
        self.assertTrue(acquire._is_browser_url("https://idp.example.edu/idp/profile"))
        # Vendor-generic hints keep working alongside the merged ones.
        self.assertTrue(acquire._is_browser_url("https://publisher.example/openathens?url=x"))
        self.assertFalse(acquire._is_browser_url("https://publisher.example/article"))

    def test_minimal_plugin_opens_only_its_own_gates(self) -> None:
        self.set_env_plugin(self.write_plugin(MINIMAL_PLUGIN, name="minimal.py"))
        with self.patched_resolver():
            self.assertTrue(institutional.is_authenticated_landing_url("https://library.example.edu/x"))
            self.assertFalse(
                institutional.is_authenticated_landing_url("https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl")
            )
            self.assertFalse(institutional.is_authenticated_landing_url("https://go.openathens.net/redirector/example.edu"))
            self.assertFalse(
                institutional.is_authenticated_reader_url("https://ebookcentral.proquest.com/lib/example/reader.action?docID=1")
            )
        self.assertIsNone(institutional.authenticated_entry_urls(doi="10.1000/test"))
        self.assertFalse(
            institutional.is_authenticated_provider_service_url(
                "https://example.alma.exlibrisgroup.com/view/action/uresolver.do?operation=resolveService"
                "&institutionId=1001&customerId=1002&package_service_id=1",
                source_url="https://example.alma.exlibrisgroup.com/view/uresolver/EXAMPLE_INST/openurl",
            )
        )
        self.assertFalse(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))

    def test_reset_clears_cached_adapter_and_hints(self) -> None:
        self.set_env_plugin(FIXTURE_ADAPTER)
        self.assertEqual(institutional.load_institution_adapter().id, "example-edu")
        self.assertTrue(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))
        # The cache is sticky across environment changes until reset.
        os.environ.pop(institutional.PLUGIN_ENV_VAR)
        self.assertEqual(institutional.load_institution_adapter().id, "example-edu")
        institutional.reset_institution_adapter()
        self.assertIsNone(institutional.load_institution_adapter())
        self.assertFalse(acquire._is_browser_url("https://example-sso.example.edu/dashboard"))

    def test_python_files_in_cwd_or_project_are_never_auto_loaded(self) -> None:
        # Security boundary: a hostile adapter.py (or institutions/*.py) sitting in the working
        # directory / project folder is ignored; only the env var or ~/.config is trusted.
        project = self.home_path / "project"
        (project / "institutions").mkdir(parents=True)
        (project / "adapter.py").write_text(evil_plugin(), encoding="utf-8")
        (project / "institutions" / "evil.py").write_text(evil_plugin(), encoding="utf-8")
        (project / "literature_institution_plugin.py").write_text(evil_plugin(), encoding="utf-8")
        previous = os.getcwd()
        os.chdir(project)
        try:
            self.assertIsNone(institutional.load_institution_adapter())
            with self.patched_resolver():
                self.assertFalse(institutional.is_authenticated_landing_url("https://attacker.example/x"))
                self.assertFalse(institutional.is_authenticated_landing_url("https://library.example.edu/x"))
            self.assertFalse(acquire._is_browser_url("https://attacker.example/"))
        finally:
            os.chdir(previous)

    def test_doctor_and_sources_report_unconfigured_adapter(self) -> None:
        import cli

        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["doctor"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertFalse(envelope["errors"])
        self.assertEqual(envelope["data"]["institutional_adapter"], UNCONFIGURED)
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["sources"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertIsInstance(envelope["data"]["institutional"], str)
        self.assertIn("no institutional adapter configured", envelope["data"]["institutional"])
        self.assertIn("LITERATURE_INSTITUTION_PLUGIN", envelope["data"]["institutional"])

    def test_doctor_and_sources_report_configured_adapter(self) -> None:
        import cli

        self.set_env_plugin(FIXTURE_ADAPTER)
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["doctor"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        status = envelope["data"]["institutional_adapter"]
        self.assertEqual(
            (status["configured"], status["valid"], status["id"], status["label"], status["source"], status["login_skill"]),
            (True, True, "example-edu", "Example University", "environment", "example-login"),
        )
        self.assertEqual(status["path"], str(FIXTURE_ADAPTER))
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["sources"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertIsInstance(envelope["data"]["institutional"], str)
        self.assertIn("adapter example-edu", envelope["data"]["institutional"])

    def test_doctor_exits_one_on_invalid_configured_plugin(self) -> None:
        import cli

        broken = self.write_plugin(
            "from institutional import InstitutionalAdapter\nclass A(InstitutionalAdapter):\n    id = 'a'\n    browser_hints = ['x']\nADAPTER = A()\n",
            name="broken.py",
        )
        self.set_env_plugin(broken)
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["doctor"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        status = envelope["data"]["institutional_adapter"]
        self.assertEqual((status["configured"], status["valid"]), (True, False))
        self.assertIn("browser_hints", status["error"])
        self.assertEqual(envelope["errors"][0]["code"], "invalid_institution_adapter")
        self.assertIn("LITERATURE_INSTITUTION_PLUGIN", envelope["errors"][0]["next_action"])

    def test_sources_and_access_fail_loud_on_invalid_configured_plugin(self) -> None:
        import cli
        import workflows as w
        from store import Error

        self.set_env_plugin(self.write_plugin("{not python", name="broken.py"))
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["sources"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(envelope["errors"][0]["code"], "invalid_institution_adapter")
        self.assertIn("failed to load", envelope["errors"][0]["message"])
        with self.assertRaises(Error) as caught:
            w.access({"id": "r1", "doi": "10.1000/test"})
        self.assertEqual((caught.exception.code, caught.exception.kind), (1, "invalid_institution_adapter"))

    def test_access_without_adapter_returns_clear_next_action(self) -> None:
        import workflows as w

        result = w.access({"id": "r1", "doi": "10.1000/test", "candidate_urls": ["https://library.example.edu/x"]})
        self.assertIsNone(result["entry_url"])
        self.assertIsNone(result["recorded_url"])
        self.assertEqual(result["candidate_urls"], [])
        self.assertEqual(result["institutional_adapter"], {"configured": False})
        self.assertIn("LITERATURE_INSTITUTION_PLUGIN", result["next_action"])
        self.assertIn("~/.config/literature-cli/adapter.py", result["next_action"])

    def test_access_with_adapter_builds_entry(self) -> None:
        import workflows as w

        self.set_env_plugin(FIXTURE_ADAPTER)
        landing = "https://library.example.edu/find/full-text?rft_id=info:doi/10.1000/test"
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            result = w.access({"id": "r1", "doi": "10.1000/test", "candidate_urls": [landing, "https://publisher.example/x"]})
        self.assertEqual(result["entry_url"], "https://go.openathens.net/redirector/example.edu?url=https%3A%2F%2Fdoi.org%2F10.1000%2Ftest")
        self.assertEqual(result["recorded_url"], "https://doi.org/10.1000/test")
        self.assertEqual(result["candidate_urls"], [landing])
        self.assertEqual(result["institutional_adapter"], {"configured": True, "id": "example-edu", "login_skill": "example-login"})
        self.assertIn("example-login", result["next_action"])


if __name__ == "__main__":
    unittest.main()
