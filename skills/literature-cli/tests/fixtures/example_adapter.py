"""Anonymous example InstitutionalAdapter plugin for Example University (example.edu).

Reference shape of the contract in scripts/literature/institutional.py: an Alma-style OpenURL
resolver, an OpenAthens-style redirector, library landing hosts, one Ebook Central reader route,
browser hints, and a login skill. It declares the institution's tenant, hosts, paths and IDs and
composes the host's public helpers, importing public names from ``institutional`` and nothing else
beyond the standard library.
"""
from __future__ import annotations

from urllib.parse import urlparse

from institutional import (InstitutionalAdapter, is_alma_provider_service_url, is_alma_resolver_url,
                           is_ebook_central_reader_url, is_openathens_redirector_url, openathens_entry_urls)

EBOOK_CENTRAL_SLUG = "example"
ALMA_RESOLVER_HOST = "example.alma.exlibrisgroup.com"
ALMA_RESOLVER_PATH = "/view/uresolver/EXAMPLE_INST/openurl"
ALMA_INSTITUTION_ID = "1001"
ALMA_CUSTOMER_ID = "1002"
LANDING_HOSTS = frozenset({
    "library.example.edu", "subjectguides.library.example.edu",
    "example-primo.hosted.exlibrisgroup.com", "example.primo.exlibrisgroup.com",
    "example-leganto.exlibrisgroup.com",
})
OPENATHENS_TENANT = "example.edu"


class ExampleEduAdapter(InstitutionalAdapter):
    id = "example-edu"
    label = "Example University"
    login_skill = "example-login"
    browser_hints = ("example-sso.", "example-proxy.", "idp.example.edu")

    def is_landing_url(self, url: str) -> bool:
        """Library landings, the Alma resolver, the OpenAthens redirector, and the Ebook Central reader."""
        host = (urlparse(url).hostname or "").casefold().rstrip(".")
        return (self.is_reader_url(url) or host in LANDING_HOSTS
                or is_openathens_redirector_url(url, tenant=OPENATHENS_TENANT)
                or is_alma_resolver_url(url, resolver_host=ALMA_RESOLVER_HOST, resolver_path=ALMA_RESOLVER_PATH))

    def is_provider_service_url(self, url: str, *, source_url: str) -> bool:
        """The one same-origin Alma full-text service handoff offered on a resolver page."""
        return is_alma_provider_service_url(url, source_url=source_url, resolver_host=ALMA_RESOLVER_HOST,
                                            resolver_path=ALMA_RESOLVER_PATH, institution_id=ALMA_INSTITUTION_ID,
                                            customer_id=ALMA_CUSTOMER_ID)

    def is_reader_url(self, url: str) -> bool:
        """The institution's stable Ebook Central reader route with a well-formed docID (and optional ppg/c)."""
        return is_ebook_central_reader_url(url, slug=EBOOK_CENTRAL_SLUG)

    def entry_urls(self, *, doi: str | None = None, isbn: str | None = None, title: str | None = None) -> dict[str, str] | None:
        """One fixed OpenAthens navigation per DOI (the host has already normalised it)."""
        return openathens_entry_urls(doi, tenant=OPENATHENS_TENANT)


ADAPTER = ExampleEduAdapter()
