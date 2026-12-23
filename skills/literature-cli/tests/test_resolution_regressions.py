"""Regressions found while acquiring the E-group literature corpus."""
from contextlib import ExitStack
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts/literature"))
import acquisition as acquire


class ExactDoiResolutionTests(unittest.TestCase):
    def resolve_pair(self, secondary_doi, *, supplied_doi="10.1234/example", title="A classroom study"):
        citation = {"title": title, "authors": ["Jane Smith"],
                    "year": 2020, "doi": supplied_doi}
        first = {**citation, "source": "openalex", "doi": supplied_doi,
                 "title": title + (" Abstract" if supplied_doi else "s"),
                 "pdf_url": "https://repository.example/paper.pdf"}
        second = {**citation, "source": "crossref", "doi": secondary_doi,
                  "pdf_url": "https://publisher.example/paper.pdf"}
        with ExitStack() as stack:
            for name, candidates in [("_openalex", [first]),
                                     ("_crossref", [second]),
                                     ("_semantic_scholar", []), ("_eric", [])]:
                stack.enter_context(mock.patch.object(
                    acquire, name, return_value=(candidates, {"status": "ok"})))
            stack.enter_context(mock.patch.object(
                acquire, "_is_safe_public_https_url", return_value=True))
            stack.enter_context(mock.patch.object(acquire, "_add_landing_page_candidates"))
            return acquire.resolve_citation(citation)

    def test_same_doi_title_variant_does_not_block_pdf(self):
        result = self.resolve_pair("https://doi.org/10.1234/EXAMPLE")
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["match_method"], "doi_exact")
        self.assertIn("https://repository.example/paper.pdf", result["alternate_pdf_urls"])

    def test_secondary_missing_doi_does_not_override_exact_doi(self):
        self.assertEqual(self.resolve_pair(None)["status"], "resolved")

    def test_conflicting_doi_still_blocks_resolution(self):
        result = self.resolve_pair("10.1234/different")
        self.assertEqual(result["status"], "institutional_required")
        self.assertIsNone(result["pdf_url"])

    def test_title_only_match_does_not_gain_doi_precedence(self):
        result = self.resolve_pair(
            None, supplied_doi=None,
            title="A longitudinal study of classroom management and student achievement")
        self.assertEqual(result["status"], "ambiguous_match")


if __name__ == "__main__":
    unittest.main()
