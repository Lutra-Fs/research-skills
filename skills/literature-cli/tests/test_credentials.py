import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
import sys
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).parents[1] / "scripts/literature/search.py"
sys.path.insert(0,str(SCRIPT.resolve().parent))
import search as lit_search
import acquisition as acq
import credentials
import cli


class FakePassAccessError(Exception):
    def __init__(self, code, unsafe_message=""):
        super().__init__(unsafe_message)
        self.code = code


class FakePassRuntime:
    PassAccessError = FakePassAccessError

    def __init__(self, values=None, error=None):
        self.values = values or {}
        self.error = error
        self.config_calls = []
        self.read_calls = []

    def read_env_value(self, name):
        self.config_calls.append(name)
        return self.values.get(name)

    def read_pass_secret(self, uri, reason, timeout=None):
        self.read_calls.append(
            {"uri": uri, "reason": reason, "timeout": timeout}
        )
        if self.error is not None:
            raise self.error
        return f"resolved-{len(self.read_calls)}"


class ProtonPassCredentialTests(unittest.TestCase):
    def setUp(self):
        credentials.CACHE.clear()
        lit_search._PROVIDER_WARNING_CACHE.clear()
        credentials._RUNTIME = None
        credentials._LOADED = False

    def _install_runtime(self, runtime):
        credentials._RUNTIME = runtime
        credentials._LOADED = True

    def test_import_performs_no_pass_read_or_subprocess(self):
        with mock.patch("subprocess.run") as run:
            spec = importlib.util.spec_from_file_location(
                "lit_search_import_probe",
                SCRIPT,
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

        run.assert_not_called()
        self.assertFalse(credentials._LOADED)
        self.assertEqual(credentials.CACHE, {})

    def test_provider_credentials_are_lazy_and_cached_independently(self):
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
                "OPENALEX_API_KEY_PASS_URI":
                    "pass://openalex/share/item/credential",
                "TROVE_API_KEY_PASS_URI":
                    "pass://trove/share/item/credential",
            }
        )
        self._install_runtime(runtime)

        self.assertEqual(lit_search.get_s2_headers(), {"x-api-key": "resolved-1"})
        self.assertEqual(lit_search.get_s2_headers(), {"x-api-key": "resolved-1"})
        self.assertEqual(
            lit_search.get_oa_params({"search": "education"}),
            {"search": "education", "api_key": "resolved-2"},
        )
        self.assertEqual(
            lit_search.get_oa_params({"search": "mathematics"}),
            {"search": "mathematics", "api_key": "resolved-2"},
        )

        self.assertEqual(
            runtime.config_calls,
            [
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI",
                "OPENALEX_API_KEY_PASS_URI",
            ],
        )
        self.assertEqual(len(runtime.read_calls), 2)
        self.assertIn("Semantic Scholar", runtime.read_calls[0]["reason"])
        self.assertIn("OpenAlex", runtime.read_calls[1]["reason"])
        self.assertNotIn("TROVE_API_KEY_PASS_URI", runtime.config_calls)

    def test_optional_provider_denial_warns_once_and_continues_anonymously(self):
        unsafe = (
            "pass://private-share/private-item/credential "
            "contained RAW-SECRET"
        )
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
            },
            error=FakePassAccessError("permission_denied", unsafe),
        )
        self._install_runtime(runtime)
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            self.assertEqual(lit_search.get_s2_headers(), {})
            self.assertEqual(lit_search.get_s2_headers(), {})

        warning = stderr.getvalue()
        self.assertEqual(len(runtime.read_calls), 1)
        self.assertEqual(warning.count("continuing anonymously"), 1)
        self.assertIn("Semantic Scholar", warning)
        self.assertNotIn("RAW-SECRET", warning)
        self.assertNotIn("pass://", warning)

    def test_openalex_denial_warns_once_and_continues_anonymously(self):
        runtime = FakePassRuntime(
            {
                "OPENALEX_API_KEY_PASS_URI":
                    "pass://openalex/share/item/credential",
            },
            error=FakePassAccessError(
                "permission_denied",
                "RAW-SECRET pass://private/share/item/credential",
            ),
        )
        self._install_runtime(runtime)
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            self.assertEqual(
                lit_search.get_oa_params({"search": "assessment"}),
                {"search": "assessment"},
            )
            self.assertEqual(
                lit_search.get_oa_params({"search": "pedagogy"}),
                {"search": "pedagogy"},
            )

        warning = stderr.getvalue()
        self.assertEqual(len(runtime.read_calls), 1)
        self.assertEqual(warning.count("continuing anonymously"), 1)
        self.assertIn("OpenAlex", warning)
        self.assertNotIn("RAW-SECRET", warning)
        self.assertNotIn("pass://", warning)

    def test_trove_missing_configuration_returns_without_http(self):
        runtime = FakePassRuntime({})
        self._install_runtime(runtime)

        with mock.patch.object(lit_search.requests, "get") as request:
            result = lit_search.search_trove("teacher education")

        request.assert_not_called()
        self.assertEqual(
            result,
            {"error": "credential_not_configured", "data": []},
        )
        self.assertEqual(runtime.read_calls, [])

    def test_trove_unavailable_returns_without_http_or_sensitive_error(self):
        unsafe = (
            "pass://private-share/private-item/credential "
            "returned RAW-RESPONSE-BODY and RAW-SECRET"
        )
        runtime = FakePassRuntime(
            {
                "TROVE_API_KEY_PASS_URI":
                    "pass://trove/share/item/credential",
            },
            error=FakePassAccessError("agent_denied", unsafe),
        )
        self._install_runtime(runtime)

        with mock.patch.object(lit_search.requests, "get") as request:
            result = lit_search.search_trove("Australian schools")

        request.assert_not_called()
        self.assertEqual(
            result,
            {"error": "credential_unavailable", "data": []},
        )
        serialized = json.dumps(result)
        self.assertNotIn("RAW-RESPONSE-BODY", serialized)
        self.assertNotIn("RAW-SECRET", serialized)
        self.assertNotIn("pass://", serialized)

    def test_provider_http_error_does_not_include_raw_response_body(self):
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        response = mock.Mock(
            status_code=302,
            text="RAW-SECRET pass://private/share/item/credential",
        )

        with mock.patch.object(
            lit_search.requests,
            "get",
            return_value=response,
        ) as request:
            result = lit_search.search_s2("assessment")

        self.assertEqual(result, {"error": "HTTP 302", "data": []})
        self.assertEqual(request.call_count, 1)
        self.assertFalse(request.call_args.kwargs["allow_redirects"])
        serialized = json.dumps(result)
        self.assertNotIn("RAW-SECRET", serialized)
        self.assertNotIn("pass://", serialized)


    def test_s2_rejected_key_is_not_reused_by_later_queries(self):
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        rejected = mock.Mock(status_code=403)
        first_anonymous = mock.Mock(status_code=200)
        first_anonymous.json.return_value = {"total": 0, "data": []}
        second_anonymous = mock.Mock(status_code=200)
        second_anonymous.json.return_value = {"total": 0, "data": []}

        with mock.patch.object(
            lit_search.requests,
            "get",
            side_effect=[rejected, first_anonymous, second_anonymous],
        ) as request, contextlib.redirect_stderr(io.StringIO()):
            first_result = lit_search.search_s2("assessment")
            second_result = lit_search.search_s2("pedagogy")

        self.assertEqual(first_result, {"total": 0, "data": []})
        self.assertEqual(second_result, {"total": 0, "data": []})
        self.assertEqual(request.call_count, 3)
        first, retry, later = request.call_args_list
        self.assertEqual(first.kwargs["headers"], {"x-api-key": "resolved-1"})
        self.assertEqual(retry.kwargs["headers"], {})
        self.assertEqual(later.kwargs["headers"], {})
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertFalse(retry.kwargs["allow_redirects"])
        self.assertFalse(later.kwargs["allow_redirects"])
        self.assertEqual(
            credentials.CACHE["SEMANTIC_SCHOLAR_API_KEY_PASS_URI"],
            (None, "credential_rejected"),
        )
        self.assertEqual(len(runtime.read_calls), 1)

    def test_s2_429_never_retries(self):
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        response = mock.Mock(status_code=429)

        with mock.patch.object(
            lit_search.requests,
            "get",
            return_value=response,
        ) as request:
            result = lit_search.search_s2("assessment")

        self.assertEqual(result, {"error": "HTTP 429", "data": []})
        self.assertEqual(request.call_count, 1)
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_openalex_retries_once_without_key_only_for_401_or_403(self):
        runtime = FakePassRuntime(
            {
                "OPENALEX_API_KEY_PASS_URI":
                    "pass://openalex/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        rejected = mock.Mock(status_code=401)
        anonymous = mock.Mock(status_code=200)
        anonymous.json.return_value = {
            "meta": {"count": 0},
            "results": [],
        }

        with mock.patch.object(
            lit_search.requests,
            "get",
            side_effect=[rejected, anonymous],
        ) as request:
            result = lit_search.search_oa("assessment")

        self.assertEqual(result, {"total": 0, "data": []})
        self.assertEqual(request.call_count, 2)
        first, second = request.call_args_list
        self.assertEqual(first.kwargs["params"]["api_key"], "resolved-1")
        self.assertNotIn("api_key", second.kwargs["params"])
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertFalse(second.kwargs["allow_redirects"])

    def test_openalex_429_never_retries(self):
        runtime = FakePassRuntime(
            {
                "OPENALEX_API_KEY_PASS_URI":
                    "pass://openalex/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        response = mock.Mock(status_code=429)

        with mock.patch.object(
            lit_search.requests,
            "get",
            return_value=response,
        ) as request:
            result = lit_search.search_oa("assessment")

        self.assertEqual(result, {"error": "HTTP 429", "data": []})
        self.assertEqual(request.call_count, 1)
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_s2_details_uses_the_same_safe_anonymous_retry(self):
        runtime = FakePassRuntime(
            {
                "SEMANTIC_SCHOLAR_API_KEY_PASS_URI":
                    "pass://semantic/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        rejected = mock.Mock(status_code=401)
        anonymous = mock.Mock(status_code=200)
        anonymous.json.return_value = {
            "title": "Retried detail",
            "year": 2024,
        }
        stdout = io.StringIO()

        with mock.patch.object(
            lit_search.requests,
            "get",
            side_effect=[rejected, anonymous],
        ) as request:
            with mock.patch.object(
                lit_search.sys,
                "argv",
                ["cli.py", "details", "paper-id"],
            ):
                with contextlib.redirect_stdout(stdout):
                    cli.main()

        self.assertIn("Retried detail", stdout.getvalue())
        self.assertEqual(request.call_count, 2)
        first, second = request.call_args_list
        self.assertEqual(
            first.kwargs["headers"],
            {"x-api-key": "resolved-1"},
        )
        self.assertEqual(second.kwargs["headers"], {})
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertFalse(second.kwargs["allow_redirects"])

    def test_trove_rejects_redirects_without_following(self):
        runtime = FakePassRuntime(
            {
                "TROVE_API_KEY_PASS_URI":
                    "pass://trove/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        response = mock.Mock(status_code=302)

        with mock.patch.object(
            lit_search.requests,
            "get",
            return_value=response,
        ) as request:
            result = lit_search.search_trove("Australian schools")

        self.assertEqual(result, {"error": "HTTP 302", "data": []})
        self.assertEqual(request.call_count, 1)
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_trove_keeps_only_absolute_safe_https_result_urls(self):
        runtime = FakePassRuntime(
            {
                "TROVE_API_KEY_PASS_URI":
                    "pass://trove/share/item/credential",
            }
        )
        self._install_runtime(runtime)
        response = mock.Mock(status_code=200)
        response.json.return_value = {
            "category": [
                {
                    "items": {
                        "total": 3,
                        "item": [
                            {
                                "id": "safe",
                                "title": "Safe",
                                "troveUrl": "https://trove.nla.gov.au/work/1",
                                "identifier": [
                                    {
                                        "linktype": "openaccess",
                                        "value": "https://repository.example.test/file.pdf",
                                    }
                                ],
                            },
                            {
                                "id": "unsafe",
                                "title": "Unsafe",
                                "troveUrl": "javascript:alert(1)",
                                "identifier": [
                                    {
                                        "linktype": "fulltext",
                                        "value": "http://example.test/file.pdf",
                                    },
                                    {
                                        "linktype": "openaccess",
                                        "value": "/relative/file.pdf",
                                    },
                                ],
                            },
                            {
                                "id": "mixed",
                                "title": "Mixed",
                                "troveUrl": "https://user:secret@example.test/work",
                                "identifier": [
                                    {
                                        "linktype": "fulltext",
                                        "value": "data:application/pdf;base64,AAAA",
                                    },
                                    {
                                        "linktype": "openaccess",
                                        "value": "https://repository.example.test/mixed",
                                    },
                                ],
                            },
                        ],
                    }
                }
            ]
        }

        with mock.patch.object(
            lit_search.requests,
            "get",
            return_value=response,
        ) as request:
            result = lit_search.search_trove("Australian schools")

        self.assertEqual(result["total"], 3)
        rows = {row["id"]: row for row in result["data"]}
        self.assertEqual(
            rows["safe"]["trove_url"],
            "https://trove.nla.gov.au/work/1",
        )
        self.assertEqual(
            rows["safe"]["pdf_url"],
            "https://repository.example.test/file.pdf",
        )
        self.assertIsNone(rows["unsafe"]["trove_url"])
        self.assertIsNone(rows["unsafe"]["url"])
        self.assertIsNone(rows["unsafe"]["landing_page_url"])
        self.assertIsNone(rows["unsafe"]["full_text_url"])
        self.assertIsNone(rows["mixed"]["trove_url"])
        self.assertEqual(
            rows["mixed"]["url"],
            "https://repository.example.test/mixed",
        )
        self.assertEqual(
            rows["mixed"]["landing_page_url"],
            "https://repository.example.test/mixed",
        )
        self.assertFalse(request.call_args.kwargs["allow_redirects"])


class InjectedEnvironmentCredentialTests(unittest.TestCase):
    """The real environment adapter: the specific reason a key is missing is preserved, never the value."""

    def setUp(self):
        credentials.CACHE.clear()
        lit_search._PROVIDER_WARNING_CACHE.clear()
        # Force credentials.runtime() to build the real _InjectedEnvironment on first use.
        credentials._RUNTIME = None
        credentials._LOADED = False

    def test_unresolved_secret_uri_is_credential_not_injected(self):
        with mock.patch.dict(os.environ, {"OPENALEX_API_KEY_PASS_URI": "pass://private-share/private-item/credential"}):
            key, status = credentials.provider_key("openalex")
        self.assertIsNone(key)
        self.assertEqual(status, "credential_not_injected")
        # The status is cached, so the environment is not re-read.
        with mock.patch.dict(os.environ, {"OPENALEX_API_KEY_PASS_URI": "resolved-key"}):
            self.assertEqual(credentials.provider_key("openalex"), (None, "credential_not_injected"))

    def test_control_character_in_injected_value_is_credential_invalid(self):
        with mock.patch.dict(os.environ, {"TROVE_API_KEY_PASS_URI": "abc\x01def"}):
            key, status = credentials.provider_key("trove")
        self.assertIsNone(key)
        self.assertEqual(status, "credential_invalid")

    def test_oversized_injected_value_is_credential_invalid(self):
        with mock.patch.dict(os.environ, {"TROVE_API_KEY_PASS_URI": "k" * 8193}):
            self.assertEqual(credentials.provider_key("trove"), (None, "credential_invalid"))

    def test_plain_injected_value_is_configured(self):
        with mock.patch.dict(os.environ, {"SEMANTIC_SCHOLAR_API_KEY_PASS_URI": "  plain-key  "}):
            self.assertEqual(credentials.provider_key("semantic_scholar"), ("plain-key", "configured"))

    def test_status_hints_name_the_problem_and_never_a_secret(self):
        hint = credentials.status_hint("credential_not_injected")
        self.assertIn("unresolved secret URI", hint)
        self.assertTrue(credentials.status_hint("credential_invalid").startswith("is invalid"))
        self.assertEqual(credentials.status_hint("credential_not_configured"), "is not configured")
        self.assertEqual(credentials.status_hint("something-else"), "is unavailable")
        for status in credentials.STATUS_HINTS:
            serialized = json.dumps(credentials.status_hint(status))
            self.assertNotIn("pass://", serialized)
            self.assertNotIn("private-share", serialized)

    def test_search_warning_for_not_injected_explains_the_unresolved_uri(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            lit_search._warn_anonymous_provider("openalex", "credential_not_injected")
            lit_search._warn_anonymous_provider("openalex", "credential_not_injected")  # warned once
        warning = stderr.getvalue()
        self.assertEqual(warning.count("continuing anonymously"), 1)
        self.assertIn("OpenAlex", warning)
        self.assertIn("unresolved secret URI", warning)
        self.assertNotIn("pass://", warning)

    def test_acquisition_attempt_warning_carries_the_specific_code(self):
        warning = acq._credential_warning("OpenAlex", "credential_not_injected")
        self.assertIn("credential_not_injected", warning)
        self.assertIn("unresolved secret URI", warning)
        self.assertIn("anonymous access attempted", warning)
        # Unknown codes are sanitized before they can echo anything.
        self.assertTrue(acq._credential_warning("OpenAlex", "RAW-SECRET pass://x").startswith("OpenAlex API credential"))
        self.assertNotIn("RAW-SECRET", acq._credential_warning("OpenAlex", "RAW-SECRET pass://x"))


if __name__ == "__main__":
    unittest.main()
