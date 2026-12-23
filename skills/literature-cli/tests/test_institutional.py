"""Tests for the WSU institutional URL-safety and provider-identity layer.

Migrated from blackboard-downloader's pure-compute tests for the same
functions. These cover the deterministic gates the agent-driven authenticated
retrieval protocol invokes.
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).parents[1] / "scripts/literature"
# institutional.py imports sibling script modules (acquire, publisher_discovery)
# via plain `import`, so the scripts directory must be on sys.path when it loads.
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
SPEC_INST = importlib.util.spec_from_file_location(
    "institutional", SCRIPT_DIR / "institutional.py"
)
institutional = importlib.util.module_from_spec(SPEC_INST)
assert SPEC_INST.loader
# Register in sys.modules before exec so the @dataclass decorator (which looks
# up the module by name) can resolve the class's module namespace.
sys.modules["institutional"] = institutional
SPEC_INST.loader.exec_module(institutional)


class AuthenticatedLandingAllowlistTests(unittest.TestCase):
    def test_authenticated_landing_allowlist_is_institution_scoped(self) -> None:
        accepted = (
            "https://library.westernsydney.edu.au/find/full-text",
            "https://subjectguides.library.westernsydney.edu.au/education",
            "https://uws.leganto.exlibrisgroup.com/leganto/nui/citation/123",
            "https://west-sydney-primo.hosted.exlibrisgroup.com/primo-explore/fulldisplay",
            "https://ap02.alma.exlibrisgroup.com/view/uresolver/61UWSTSYD_INST/openurl",
            "https://ap02.alma.exlibrisgroup.com:443/view/uresolver/61UWSTSYD_INST/openurl",
            "https://go.openathens.net/redirector/westernsydney.edu.au",
            (
                "https://go.openathens.net/redirector/westernsydney.edu.au?"
                "url=https%3A%2F%2Fpublisher.example%2Farticle%3Fid%3D42"
            ),
        )
        rejected = (
            "https://library.westernsydney.edu.au.attacker.example/full-text",
            "https://ap02.alma.exlibrisgroup.com/view/uresolver/OTHER_INST/openurl",
            "https://ap02.alma.exlibrisgroup.com/unrelated?note=61UWSTSYD_INST",
            "https://ap01.alma.exlibrisgroup.com/view/uresolver/61UWSTSYD_INST/openurl",
            "https://ap02.alma.exlibrisgroup.com:8443/view/uresolver/61UWSTSYD_INST/openurl",
            "https://library.westernsydney.edu.au:8443/find/full-text",
            "https://publisher.example/article",
            "https://openathens.net/redirector/westernsydney.edu.au",
            "https://tenant.openathens.net/redirector/westernsydney.edu.au",
            "https://connect.openathens.net/saml/2/sso/westernsydney.edu.au",
            "https://connect.openathens.net/oidc/callback?code=secret&state=secret",
            "https://go.openathens.net/saml/2/sso/westernsydney.edu.au",
            "https://go.openathens.net/redirector/attacker.example",
            "https://go.openathens.net/redirector/westernsydney.edu.au.attacker.example",
            (
                "https://go.openathens.net/redirector/westernsydney.edu.au"
                "?state=temporary"
            ),
            (
                "https://go.openathens.net/redirector/westernsydney.edu.au?"
                "url=https%3A%2F%2Fpublisher.example%2Farticle%3Ftoken%3Dtemporary"
            ),
            "https://library.westernsydney.edu.au/find/full-text?nonce=temporary",
            (
                "https://uws.leganto.exlibrisgroup.com/leganto/nui/citation/123"
                "?state=temporary"
            ),
            (
                "https://ap02.alma.exlibrisgroup.com/view/uresolver/"
                "61UWSTSYD_INST/openurl?token=temporary"
            ),
        )
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            for url in accepted:
                with self.subTest(url=url):
                    self.assertTrue(institutional.is_authenticated_landing_url(url))
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_authenticated_landing_url(url))

    def test_openathens_redirect_target_requires_canonical_public_https(self) -> None:
        base = "https://go.openathens.net/redirector/westernsydney.edu.au?url="

        def redirect(target: str, *, encoding_rounds: int = 1) -> str:
            encoded = target
            for _ in range(encoding_rounds):
                encoded = quote(encoded, safe="")
            return base + encoded

        accepted = (
            redirect("https://publisher.example/article?id=42"),
            redirect(
                "https://library.westernsydney.edu.au/find/full-text?id=42",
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

        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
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
            "https://go.openathens.net/redirector/westernsydney.edu.au?url="
            + quote(
                "https://go.openathens.net/redirector/westernsydney.edu.au?url=https://publisher.example/article",
                safe="",
            )
        )
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertFalse(institutional.is_authenticated_landing_url(nested))


class WsuAlmaProviderServiceTests(unittest.TestCase):
    def test_requires_exact_resolver_contract(self) -> None:
        source = (
            "https://ap02.alma.exlibrisgroup.com/view/uresolver/"
            "61UWSTSYD_INST/openurl?rft_id=info:doi/10.1007/example"
        )
        accepted = (
            "https://ap02.alma.exlibrisgroup.com/view/action/uresolver.do?"
            "operation=resolveService&institutionId=1571&customerId=1560"
            "&package_service_id=9912"
        )
        rejected = (
            accepted.replace("ap02.alma.exlibrisgroup.com", "ap01.alma.exlibrisgroup.com"),
            accepted.replace("ap02.alma.exlibrisgroup.com", "ap02.alma.exlibrisgroup.com:8443"),
            accepted.replace("/view/action/uresolver.do", "/view/action/other.do"),
            accepted.replace("operation=resolveService", "operation=redirect"),
            accepted.replace("institutionId=1571", "institutionId=9999"),
            accepted.replace("customerId=1560", "customerId=9999"),
            accepted.replace("&package_service_id=9912", ""),
            accepted.replace("package_service_id=9912", "package_service_id=not-numeric"),
            accepted + "&package_service_id=9913",
            accepted + "&url=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&redirect=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&qurl=https%3A%2F%2Fattacker.example%2Fpath",
            accepted + "&token=runtime-secret",
            accepted + "#runtime",
        )
        fake_library_source = "https://library.westernsydney.edu.au/find/full-text"
        fake_library_service = (
            "https://library.westernsydney.edu.au/view/action/uresolver.do?"
            "operation=resolveService&institutionId=1571&customerId=1560"
            "&package_service_id=9912"
        )
        other_institution_source = source.replace("61UWSTSYD_INST", "OTHER_INST")

        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertTrue(
                institutional.is_wsu_alma_provider_service_url(
                    accepted,
                    source_url=source,
                )
            )
            self.assertTrue(
                institutional.is_wsu_alma_provider_service_url(
                    accepted.replace(
                        "ap02.alma.exlibrisgroup.com",
                        "ap02.alma.exlibrisgroup.com:443",
                    ),
                    source_url=source.replace(
                        "ap02.alma.exlibrisgroup.com",
                        "ap02.alma.exlibrisgroup.com:443",
                    ),
                )
            )
            for url in rejected:
                with self.subTest(url=url):
                    self.assertFalse(
                        institutional.is_wsu_alma_provider_service_url(
                            url,
                            source_url=source,
                        )
                    )
            self.assertFalse(
                institutional.is_wsu_alma_provider_service_url(
                    fake_library_service,
                    source_url=fake_library_source,
                )
            )
            self.assertFalse(
                institutional.is_wsu_alma_provider_service_url(
                    accepted,
                    source_url=other_institution_source,
                )
            )


class EbookCentralReaderTests(unittest.TestCase):
    def test_recognizes_stable_wsu_reader_route(self) -> None:
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertTrue(
                institutional.is_ebook_central_reader_url(
                    "https://ebookcentral.proquest.com/lib/uwsau/reader.action?docID=1234567"
                )
            )

    def test_rejects_non_wsu_or_unstable_routes(self) -> None:
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            for url in (
                "https://ebookcentral.proquest.com/lib/other/reader.action?docID=1234567",
                "https://ebookcentral.proquest.com/lib/uwsau/reader.action?docID=abc",
                "https://ebookcentral.proquest.com/lib/uwsau/detail.action?docID=1234567",
                "https://other.example/reader.action?docID=1234567",
                "https://ebookcentral.proquest.com/lib/uwsau/reader.action?token=secret",
            ):
                with self.subTest(url=url):
                    self.assertFalse(institutional.is_ebook_central_reader_url(url))


class OpenathensAutoproxyTests(unittest.TestCase):
    def test_builds_one_fixed_navigation_from_doi(self) -> None:
        for supplied, normalized in (
            ("10.1234/test", "10.1234/test"),
            ("doi: 10.1234/AbC", "10.1234/abc"),
            ("https://doi.org/10.1234/test", "10.1234/test"),
            ("https://dx.doi.org/10.5555/x.y", "10.5555/x.y"),
        ):
            with self.subTest(doi=supplied), patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
                result = institutional.openathens_autoproxy_urls({"doi": supplied})
                self.assertIsNotNone(result)
                target, runtime = result
                self.assertEqual(target, "https://doi.org/" + normalized)
                self.assertIn("go.openathens.net/redirector/westernsydney.edu.au", runtime)

    def test_returns_none_without_doi(self) -> None:
        self.assertIsNone(institutional.openathens_autoproxy_urls({}))
        for doi in ("invalid", "not a doi", "10.1/short", "10.1234/%252Fencoded"):
            with self.subTest(doi=doi):
                self.assertIsNone(institutional.openathens_autoproxy_urls({"doi": doi}))


class AuthenticatedProviderPdfTests(unittest.TestCase):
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
                self.assertFalse(
                    institutional.is_supported_authenticated_provider_pdf(control)
                )

    def test_translator_rejects_loopback_and_private_hosts(self) -> None:
        for href in (
            "https://127.0.0.1/x.pdf",
            "https://localhost/x.pdf",
            "https://10.0.0.5/x.pdf",
        ):
            with self.subTest(href=href):
                control = self._control(adapter_id="translator:X", href=href)
                self.assertFalse(
                    institutional.is_supported_authenticated_provider_pdf(control)
                )


    def test_translator_rejects_secret_bearing_query(self) -> None:
        control = self._control(
            adapter_id="translator:X",
            href=self._control().href + "?token=secret",
        )
        with patch.object(institutional, "_is_resolved_public_https_url", return_value=True):
            self.assertFalse(
                institutional.is_supported_authenticated_provider_pdf(control)
            )

    def test_zotero_generic_metadata_is_not_automated(self) -> None:
        control = self._control(adapter_id="zotero-generic-metadata")
        self.assertFalse(
            institutional.is_supported_authenticated_provider_pdf(control)
        )

    def test_non_pdf_kind_rejected(self) -> None:
        control = self._control(kind="provider_service")
        self.assertFalse(
            institutional.is_supported_authenticated_provider_pdf(control)
        )


if __name__ == "__main__":
    unittest.main()
