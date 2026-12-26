"""Tests for net.py: the stdlib-only single source of truth shared by every literature-cli module."""

import ast
import hashlib
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts/literature"))
import net  # noqa: E402
import acquisition  # noqa: E402
import institutional  # noqa: E402
import publisher_discovery  # noqa: E402

SCRIPTS = Path(__file__).parents[1] / "scripts/literature"


def no_dns(*args, **kwargs):
    raise AssertionError("getaddrinfo must not be called by a syntactic check")


class ModuleBoundaryTests(unittest.TestCase):
    def test_net_imports_no_sibling_module(self):
        tree = ast.parse((SCRIPTS / "net.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        siblings = {"acquisition", "institutional", "publisher_discovery", "store", "search", "workflows", "cli", "credentials", "requests", "pypdf"}
        self.assertEqual(imported & siblings, set(), sorted(imported))
        self.assertEqual(imported - siblings - set(sys.stdlib_module_names), set(), sorted(imported))

    def test_every_sibling_uses_the_one_doi_normaliser(self):
        self.assertIs(acquisition.normalize_doi, net.normalize_doi)
        self.assertEqual(publisher_discovery.normalize_doi("https://doi.org/10.1234/AbC"), "10.1234/abc")
        self.assertIsNone(publisher_discovery.normalize_doi("see 10.1234/AbC here"))
        self.assertEqual(
            institutional.openathens_entry_urls("doi: 10.1234/AbC", tenant="example.edu")["recorded_url"],
            "https://doi.org/10.1234/abc",
        )

    def test_secret_sets_are_the_superset_of_every_previous_gate(self):
        for key in ("googleaccessid", "awsaccesskeyid", "keypairid", "sigalg", "samlart", "oauthverifier", "passwd", "subscriptionkey"):
            self.assertIn(key, net.ALWAYS_SECRET_QUERY_KEYS)
            self.assertTrue(net.is_secret_compact_key(key))
        for marker in ("cookie", "devicecode", "usercode", "sessid", "csrf", "xsrf", "privatekey"):
            self.assertIn(marker, net.COMPOUND_SECRET_MARKERS)
        for segment in ("authorize", "logout", "sso", "sign-in", "oidc", "signin-oidc", "authenticate"):
            self.assertIn(segment, net.AUTH_PATH_SEGMENTS)
        for key in ("callback", "redirect_uri", "returnurl"):
            self.assertIn(key, net.AUTH_QUERY_KEYS)
        self.assertTrue(net.is_secret_compact_key("session_token"))
        self.assertTrue(net.is_secret_compact_key("x_amz_signature"))
        self.assertTrue(net.is_secret_compact_key(net.compact_query_key("X-Goog-Credential")))
        self.assertFalse(net.is_secret_compact_key("article"))


class NormalizeDoiTests(unittest.TestCase):
    def test_lenient_mode_finds_the_first_doi_in_any_text(self):
        cases = {
            "https://doi.org/10.1000/test": "10.1000/test",
            "doi: 10.1000/Test.": "10.1000/test",
            "See 10.1234/abc, p. 3": "10.1234/abc",
            "HTTPS://DX.DOI.ORG/10.5555/x.y": "10.5555/x.y",
            "10.1234/abc)": "10.1234/abc",
        }
        for supplied, expected in cases.items():
            with self.subTest(doi=supplied):
                self.assertEqual(net.normalize_doi(supplied), expected)
        for supplied in (None, "", 0, "https://repository.example/article/123", "invalid"):
            with self.subTest(doi=supplied):
                self.assertIsNone(net.normalize_doi(supplied))

    def test_strict_mode_requires_one_whole_doi(self):
        cases = {
            "10.1234/AbC": "10.1234/abc",
            "doi: 10.1234/AbC": "10.1234/abc",
            "https://doi.org/10.1234/test": "10.1234/test",
            "https://dx.doi.org/10.5555/x.y": "10.5555/x.y",
            "10.1000%2Ftest": "10.1000/test",
            "10.1234/test.": "10.1234/test",
        }
        for supplied, expected in cases.items():
            with self.subTest(doi=supplied):
                self.assertEqual(net.normalize_doi(supplied, strict=True), expected)
                self.assertEqual(net.normalize_doi(supplied, strict=True, reject_double_encoded=True), expected)
        for supplied in (None, "", "invalid", "not a doi", "10.1/short", "10.1234/test extra", "see 10.1234/x", "10.1234/test?page=1", "x" * 600):
            with self.subTest(doi=supplied):
                self.assertIsNone(net.normalize_doi(supplied, strict=True))
                self.assertIsNone(net.normalize_doi(supplied, strict=True, reject_double_encoded=True))

    def test_reject_double_encoded_refuses_values_that_still_decode(self):
        # A value that still decodes after one pass never passes the strict charset either; the flag
        # states the intent explicitly and keeps holding if the charset ever widens.
        self.assertIsNone(net.normalize_doi("10.1234/%252Fencoded", strict=True, reject_double_encoded=True))
        self.assertIsNone(net.normalize_doi("10.1234/%252Fencoded", strict=True))
        self.assertEqual(net.normalize_doi("10.1234/%252Fencoded"), "10.1234/%252fencoded")


class PublicHttpsUrlTests(unittest.TestCase):
    PUBLIC = [
        "https://publisher.example/article?id=42",
        "https://example.alma.exlibrisgroup.com:443/view/uresolver/INST/openurl",
        "https://8.8.8.8/file.pdf",
        "https://[2606:4700:4700::1111]/file.pdf",
    ]
    PRIVATE = [
        "http://publisher.example/article",
        "https://localhost/article",
        "https://api.local/x",
        "https://db.internal/x",
        "https://printer.home/x",
        "https://nas.lan/x",
        "https://127.0.0.1/x",
        "https://10.0.0.1/x",
        "https://169.254.169.254/latest/meta-data",
        "https://192.168.1.1/",
        "https://[::1]/x",
        "https://[fe80::1]/x",
        "https://[fc00::1]/x",
        "https://user:pw@publisher.example/article",
        "https://intranet/",
        "https://-bad-.example/",
        "https://under_score.example/",
        "https://publisher.example:notaport/x",
        None,
        42,
        "publisher.example/article",
        "https:///article",
    ]

    def test_syntactic_check_never_resolves_dns(self):
        with mock.patch.object(net.socket, "getaddrinfo", side_effect=no_dns):
            for url in self.PUBLIC:
                with self.subTest(url=url):
                    self.assertTrue(net.is_syntactically_public_https_url(url))
            for url in self.PRIVATE:
                with self.subTest(url=url):
                    self.assertFalse(net.is_syntactically_public_https_url(url))

    def test_syntactic_check_options(self):
        self.assertTrue(net.is_syntactically_public_https_url("https://publisher.example:8443/x"))
        self.assertFalse(net.is_syntactically_public_https_url("https://publisher.example:8443/x", require_default_port=True))
        self.assertTrue(net.is_syntactically_public_https_url("https://publisher.example:443/x", require_default_port=True))
        self.assertFalse(net.is_syntactically_public_https_url("https://8.8.8.8/x", allow_public_ip_literals=False))

    def test_resolved_check_requires_global_answers(self):
        def answers(*addresses):
            return lambda *a, **k: [(None, None, None, None, (address, 0)) for address in addresses]

        with mock.patch.object(net.socket, "getaddrinfo", side_effect=answers("93.184.216.34")):
            self.assertTrue(net.is_resolved_public_https_url("https://publisher.example/article"))
        with mock.patch.object(net.socket, "getaddrinfo", side_effect=answers("93.184.216.34", "10.0.0.5")):
            self.assertFalse(net.is_resolved_public_https_url("https://publisher.example/article"))
        with mock.patch.object(net.socket, "getaddrinfo", side_effect=socket.gaierror("unresolved")):
            self.assertFalse(net.is_resolved_public_https_url("https://publisher.example/article"))
        with mock.patch.object(net.socket, "getaddrinfo", return_value=[]):
            self.assertFalse(net.is_resolved_public_https_url("https://publisher.example/article"))

    def test_resolved_check_skips_dns_for_syntactically_private_hosts(self):
        with mock.patch.object(net.socket, "getaddrinfo", side_effect=no_dns):
            for url in ("https://localhost/x", "https://user:pw@publisher.example/", "https://intranet/", "http://publisher.example/"):
                with self.subTest(url=url):
                    self.assertFalse(net.is_resolved_public_https_url(url))
            self.assertTrue(net.is_resolved_public_https_url("https://8.8.8.8/x"))
            self.assertFalse(net.is_resolved_public_https_url("https://8.8.8.8/x", allow_public_ip_literals=False))

    def test_institutional_primitives_and_acquisition_seam_delegate_to_net(self):
        public_answer = [(None, None, None, None, ("93.184.216.34", 0))]
        with mock.patch.object(net.socket, "getaddrinfo", side_effect=no_dns):
            self.assertTrue(institutional.is_public_https_url("https://publisher.example/article?id=42"))
            self.assertFalse(institutional.is_public_https_url("https://publisher.example:8443/article"))
            self.assertFalse(acquisition._is_safe_public_https_url("https://localhost/article"))
        # The acquisition seam keeps its historical contract: any port, IP literals allowed, DNS required.
        with mock.patch.object(net.socket, "getaddrinfo", return_value=public_answer):
            self.assertTrue(acquisition._is_safe_public_https_url("https://publisher.example:8443/article"))
            self.assertTrue(acquisition._is_safe_public_https_url("https://8.8.8.8/x"))
        with mock.patch.object(net.socket, "getaddrinfo", return_value=[(None, None, None, None, ("10.0.0.5", 0))]):
            self.assertFalse(acquisition._is_safe_public_https_url("https://publisher.example/article"))


class SecretQueryTests(unittest.TestCase):
    def test_contains_secret_query(self):
        secret = [
            "https://publisher.example/article?token=temporary",
            "https://publisher.example/article?next=https%3A%2F%2Fpublisher.example%2F%3Ftoken%3Dtemporary",
            "https://publisher.example/openurl;PHPSESSID=PATH_SECRET?article=3469",
            "https://publisher.example/article?redirect=token%3DNESTED_SECRET",
            "https://publisher.example/article?redirect=token = SPACED_SECRET",
            "https://publisher.example/article#token=FRAGMENT_SECRET",
            "https://publisher.example/article?%2574oken=DOUBLE_SECRET",
            "https://publisher.example/article?session_token=x",
            "https://publisher.example/article?GoogleAccessId=GKEY&Signature=SIG",
            None,
        ]
        public = [
            "https://publisher.example/article?id=42",
            "https://repository.example.org/cgi/viewcontent.cgi?article=3469&context=ajte",
            "https://publisher.example/article?per-page=5&section=2",
        ]
        for url in secret:
            with self.subTest(url=url):
                self.assertTrue(net.contains_secret_query(url))
        for url in public:
            with self.subTest(url=url):
                self.assertFalse(net.contains_secret_query(url))

    def test_decoding_helpers(self):
        self.assertEqual(net.normalized_query_key("Session.Token"), ("sessiontoken", True))
        self.assertEqual(net.normalized_query_key("SESSION-TOKEN"), ("sessiontoken", True))
        self.assertEqual(net.normalized_query_key("ｔｏｋｅｎ"), ("token", True))
        self.assertEqual(net.normalized_query_key("%2574oken"), ("token", True))
        self.assertFalse(net.normalized_query_key("%" + "25" * 8 + "41")[1])  # 9 rounds needed, 6 allowed
        self.assertFalse(net.bounded_component_decode("%" + "25" * 8 + "41")[1])
        self.assertEqual(net.bounded_component_decode("%" + "25" * 5 + "41"), ("A", True))
        self.assertEqual(net.decode_nested_url("https%3A%2F%2Fpublisher.example%2Farticle%3Fid%3D42"), ("https://publisher.example/article?id=42", True))
        self.assertEqual(net.decode_nested_url("plain"), (None, True))
        self.assertEqual(net.bounded_component_decode("a%2520b"), ("a b", True))
        self.assertTrue(net.value_contains_secret_assignment("token=abc"))
        self.assertTrue(net.value_contains_secret_assignment("token = abc"))
        self.assertFalse(net.value_contains_secret_assignment("id=42"))


class RedactionTests(unittest.TestCase):
    def test_spaced_assignments_are_redacted_like_compact_ones(self):
        cases = {
            "code = abc": "abc",
            "token = xyz": "xyz",
            "the code=abc now": "abc",
            "refresh_token = r4t0k": "r4t0k",
            "session token = s3cr3t": "s3cr3t",
            "session id=S3SSION": "S3SSION",
        }
        for text, secret in cases.items():
            with self.subTest(text=text):
                redacted = net.redact_for_output({"detail": text})
                self.assertNotIn(secret, str(redacted))
        self.assertEqual(net.redact_for_output("code = abc"), "code=<redacted>")
        self.assertEqual(net.redact_for_output("token = xyz"), "token=<redacted>")
        self.assertEqual(net.redact_for_output("n = 5"), "n = 5")
        self.assertEqual(net.redact_for_output("x >= 10"), "x >= 10")
        self.assertEqual(net.redact_for_output("the code=abc now"), "the code=<redacted> now")

    def test_non_secret_assignments_and_prose_survive(self):
        text = "limit = 10 and per-page=5 keep going"
        self.assertEqual(net.redact_for_output(text), text)

    def test_dict_keys_urls_and_nested_values(self):
        payload = {
            "api_key": "RELATIVE_SECRET",
            "title": "A title",
            "candidate_urls": ["https://user:pw@example.org/paper.pdf?article=3469&token=TOPSECRET"],
            "nested": "redirect=token%3DNESTED_SECRET",
        }
        redacted = net.redact_for_output(payload)
        self.assertEqual(redacted["api_key"], "[REDACTED]")
        self.assertEqual(redacted["title"], "A title")
        self.assertEqual(redacted["candidate_urls"], ["https://example.org/paper.pdf?article=3469"])
        serialized = str(redacted)
        for secret in ("RELATIVE_SECRET", "TOPSECRET", "NESTED_SECRET", "user:pw"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(net.redact_url("ftp://example.org/file?token=x"), "ftp://example.org/file?token=x")
        self.assertEqual(net.redact_url(None), "<redacted-url>")


class FileHashTests(unittest.TestCase):
    def test_file_sha256_matches_hashlib(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bin"
            path.write_bytes(b"%PDF-1.4" + bytes(2_000_000))
            self.assertEqual(net.file_sha256(path), hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertIs(acquisition.file_sha256, net.file_sha256)


if __name__ == "__main__":
    unittest.main()
