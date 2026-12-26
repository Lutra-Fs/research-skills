"""Scholarly provider search: OpenAlex, Semantic Scholar, Crossref, PubMed, ERIC and Trove."""
import os
import re
import sys
import xml.etree.ElementTree as ET

import requests
from urllib.parse import urlparse

import credentials

S2_BASE_URL = "https://api.semanticscholar.org/graph/v1"
OA_BASE_URL = "https://api.openalex.org"
CR_BASE_URL = "https://api.crossref.org/works"
PM_BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
ERIC_BASE_URL = "https://api.ies.ed.gov/eric"
TROVE_BASE_URL = "https://api.trove.nla.gov.au/v3"
# Timeout for all provider requests (seconds); request_s2 accepts a per-call override.
REQUEST_TIMEOUT = 30
_PROVIDER_WARNING_CACHE = set()
# Polite-pool contact address: the first non-empty of LITERATURE_CONTACT_EMAIL and USER_EMAIL, else anonymous.
USER_EMAIL = next((value.strip() for value in (os.getenv("LITERATURE_CONTACT_EMAIL"), os.getenv("USER_EMAIL")) if value and value.strip()), "anonymous@example.org")
USER_AGENT = f"literature-cli/1.0 (mailto:{USER_EMAIL})"


def _warn_anonymous_provider(provider, status):
    if provider in _PROVIDER_WARNING_CACHE:
        return
    _PROVIDER_WARNING_CACHE.add(provider)
    label = credentials.CONFIG[provider]["label"]
    # credentials.status_hint explains a status without ever naming the value or the variable.
    print(
        f"warning: {label} API credential {credentials.status_hint(status)}; continuing anonymously",
        file=sys.stderr,
    )


def get_s2_headers():
    headers = {}
    api_key, status = _provider_api_key("semantic_scholar")
    if api_key:
        headers["x-api-key"] = api_key
    else:
        _warn_anonymous_provider("semantic_scholar", status)
    return headers


def get_oa_params(params):
    api_key, status = _provider_api_key("openalex")
    if api_key:
        params["api_key"] = api_key
    else:
        _warn_anonymous_provider("openalex", status)
    return params


def request_s2(url, params, *, timeout=REQUEST_TIMEOUT):
    """Issue one Semantic Scholar request, retrying anonymously only for a rejected key."""
    headers = get_s2_headers()
    response = requests.get(
        url,
        params=params,
        headers=headers,
        timeout=timeout,
        allow_redirects=False,
    )
    if headers.get("x-api-key") and response.status_code in {401, 403}:
        _mark_provider_credential_rejected("semantic_scholar")
        response = requests.get(
            url,
            params=params,
            headers={},
            timeout=timeout,
            allow_redirects=False,
        )
    return response


def _request_oa(url, params):
    """Issue one OpenAlex request, retrying anonymously only for a rejected key."""
    keyed_params = get_oa_params(dict(params))
    response = requests.get(
        url,
        params=keyed_params,
        headers=get_headers(),
        timeout=REQUEST_TIMEOUT,
        allow_redirects=False,
    )
    if "api_key" in keyed_params and response.status_code in {401, 403}:
        _mark_provider_credential_rejected("openalex")
        anonymous_params = dict(keyed_params)
        anonymous_params.pop("api_key", None)
        response = requests.get(
            url,
            params=anonymous_params,
            headers=get_headers(),
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
    return response


def get_headers():
    return {"User-Agent": USER_AGENT}


def _absolute_https_url(value):
    """Keep only unambiguous, credential-free absolute HTTPS URLs."""
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    if "\\" in value or any(ord(character) < 32 or ord(character) == 127 for character in value):
        return None
    try:
        parsed = urlparse(value)
        _ = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.netloc
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    return value


def safe_get_year(item, *keys):
    """Safely extract year from nested dict structures, handling None/missing fields."""
    for key in keys:
        try:
            val = item.get(key)
            if val is None:
                continue
            if isinstance(val, int):
                return val
            if isinstance(val, str):
                # Try to extract year from string like "2023" or "2023-01-15"
                year_str = val.split("-")[0].split(" ")[0]
                if year_str.isdigit() and len(year_str) == 4:
                    return int(year_str)
            if isinstance(val, dict):
                # Handle Crossref date-parts format
                date_parts = val.get("date-parts")
                if date_parts and isinstance(date_parts, list) and len(date_parts) > 0:
                    first_part = date_parts[0]
                    if isinstance(first_part, list) and len(first_part) > 0 and first_part[0]:
                        return first_part[0]
        except (TypeError, KeyError, IndexError, AttributeError):
            continue
    return None

def search_s2(query, limit=10):
    fields = "title,year,abstract,authors,citationCount,venue,externalIds,url,openAccessPdf"
    url = f"{S2_BASE_URL}/paper/search"
    params = {"query": query, "limit": limit, "fields": fields}
    try:
        response = request_s2(url, params)
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "data": []}
        data = response.json()
        # Normalize output to include doi field for deduplication
        results = []
        for paper in data.get("data", []):
            ext_ids = paper.get("externalIds") or {}
            open_pdf = paper.get("openAccessPdf") or {}
            doi = ext_ids.get("DOI")
            results.append({
                "id": paper.get("paperId"),
                "doi": doi,
                "title": paper.get("title"),
                "year": paper.get("year"),
                "abstract": paper.get("abstract"),
                "authors": [a.get("name") for a in (paper.get("authors") or [])],
                "citationCount": paper.get("citationCount"),
                "venue": paper.get("venue"),
                "landing_page_url": paper.get("url") or (f"https://doi.org/{doi}" if doi else None),
                "pdf_url": open_pdf.get("url"),
                "full_text_url": open_pdf.get("url") or paper.get("url"),
                "source": "semantic_scholar"
            })
        return {"total": data.get("total"), "data": results}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}

def search_oa(query, limit=10):
    url = f"{OA_BASE_URL}/works"
    params = {
        "search": query,
        "per_page": limit,
        "select": "id,doi,title,display_name,publication_year,cited_by_count,authorships,abstract_inverted_index,primary_location,best_oa_location,open_access"
    }
    try:
        response = _request_oa(url, params)
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "data": []}
        data = response.json()
        results = []
        for work in data.get("results", []):
            abstract = ""
            index = work.get("abstract_inverted_index")
            if index:
                words = {}
                for word, positions in index.items():
                    for pos in positions: words[pos] = word
                abstract = " ".join([words[p] for p in sorted(words.keys())])
            
            # Safe venue and full-text extraction
            venue = None
            primary_loc = work.get("primary_location") if isinstance(work.get("primary_location"), dict) else {}
            best_oa = work.get("best_oa_location") if isinstance(work.get("best_oa_location"), dict) else {}
            if primary_loc:
                source = primary_loc.get("source")
                if source and isinstance(source, dict):
                    venue = source.get("display_name")
            pdf_url = best_oa.get("pdf_url") or primary_loc.get("pdf_url")
            landing_page_url = best_oa.get("landing_page_url") or primary_loc.get("landing_page_url") or work.get("doi")
            oa = work.get("open_access") if isinstance(work.get("open_access"), dict) else {}
            
            results.append({
                "id": work.get("id"),
                "doi": work.get("doi"),
                "title": work.get("title") or work.get("display_name"),
                "year": work.get("publication_year"),
                "citationCount": work.get("cited_by_count"),
                "authors": [a.get("author", {}).get("display_name") for a in work.get("authorships", [])],
                "abstract": abstract,
                "venue": venue,
                "landing_page_url": landing_page_url,
                "pdf_url": pdf_url,
                "full_text_url": pdf_url or landing_page_url,
                "oa_status": oa.get("oa_status"),
                "source": "openalex"
            })
        return {"total": data.get("meta", {}).get("count"), "data": results}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}

def search_cr(query, limit=10):
    params = {"query": query, "rows": limit}
    try:
        response = requests.get(CR_BASE_URL, params=params, headers=get_headers(), timeout=REQUEST_TIMEOUT)
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "data": []}
        data = response.json()
        items = data.get("message", {}).get("items", [])
        results = []
        for item in items:
            # Safe year extraction using helper
            year = safe_get_year(item, "published-print", "published-online", "created")
            
            doi = item.get("DOI")
            pdf_url = None
            for link in item.get("link", []) or []:
                content_type = (link.get("content-type") or "").lower()
                url = link.get("URL")
                if url and ("pdf" in content_type or url.lower().endswith(".pdf")):
                    pdf_url = url
                    break
            landing_page_url = f"https://doi.org/{doi}" if doi else item.get("URL")
            results.append({
                "id": doi,
                "doi": doi,
                "title": " ".join(item.get("title", [])) if item.get("title") else None,
                "year": year,
                "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get("author", [])],
                "venue": " ".join(item.get("container-title", [])) if item.get("container-title") else None,
                "landing_page_url": landing_page_url,
                "pdf_url": pdf_url,
                "full_text_url": pdf_url or landing_page_url,
                "source": "crossref"
            })
        return {"total": data.get("message", {}).get("total-results"), "data": results}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}

def search_pm(query, limit=10):
    """Search PubMed using esearch + efetch for full abstracts and DOIs."""
    try:
        # Step 1: esearch to get PMIDs
        search_url = f"{PM_BASE_URL}/esearch.fcgi"
        search_params = {"db": "pubmed", "term": query, "retmax": limit, "retmode": "json"}
        search_res = requests.get(search_url, params=search_params, timeout=REQUEST_TIMEOUT)
        if search_res.status_code != 200:
            return {"error": f"esearch HTTP {search_res.status_code}", "data": []}
        ids = search_res.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return {"total": 0, "data": []}
        
        # Step 2: efetch to get full records with abstracts
        fetch_url = f"{PM_BASE_URL}/efetch.fcgi"
        fetch_params = {
            "db": "pubmed",
            "id": ",".join(ids),
            "retmode": "xml",
            "rettype": "abstract"
        }
        fetch_res = requests.get(fetch_url, params=fetch_params, timeout=REQUEST_TIMEOUT)
        if fetch_res.status_code != 200:
            return {"error": f"efetch HTTP {fetch_res.status_code}", "data": []}
        
        # Parse XML
        results = []
        root = ET.fromstring(fetch_res.content)
        
        for article in root.findall(".//PubmedArticle"):
            pmid = None
            pmid_elem = article.find(".//PMID")
            if pmid_elem is not None:
                pmid = pmid_elem.text
            
            # Title
            title = None
            title_elem = article.find(".//ArticleTitle")
            if title_elem is not None:
                title = "".join(title_elem.itertext())
            
            # Abstract - combine all AbstractText elements
            abstract_parts = []
            for abs_elem in article.findall(".//AbstractText"):
                label = abs_elem.get("Label", "")
                text = "".join(abs_elem.itertext())
                if label:
                    abstract_parts.append(f"{label}: {text}")
                else:
                    abstract_parts.append(text)
            abstract = " ".join(abstract_parts) if abstract_parts else None
            
            # Year
            year = None
            pub_date = article.find(".//PubDate/Year")
            if pub_date is not None and pub_date.text:
                try:
                    year = int(pub_date.text)
                except ValueError:
                    pass
            if not year:
                # Try MedlineDate
                medline_date = article.find(".//PubDate/MedlineDate")
                if medline_date is not None and medline_date.text:
                    parts = medline_date.text.split()
                    if parts and parts[0].isdigit():
                        year = int(parts[0])
            
            # Authors
            authors = []
            for author in article.findall(".//Author"):
                last = author.find("LastName")
                first = author.find("ForeName")
                if last is not None:
                    name = last.text or ""
                    if first is not None and first.text:
                        name = f"{first.text} {name}"
                    authors.append(name.strip())
            
            # Journal
            venue = None
            journal = article.find(".//Journal/Title")
            if journal is not None:
                venue = journal.text
            
            # DOI / PMC identifiers
            doi = None
            pmc_id = None
            for aid in article.findall(".//ArticleId"):
                if aid.get("IdType") == "doi" and not doi:
                    doi = aid.text
                if aid.get("IdType") == "pmc" and not pmc_id:
                    pmc_id = aid.text
            # Also check ELocationID
            if not doi:
                for eloc in article.findall(".//ELocationID"):
                    if eloc.get("EIdType") == "doi":
                        doi = eloc.text
                        break
            landing_page_url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else (f"https://doi.org/{doi}" if doi else None)
            pmc_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc_id}/" if pmc_id else None
            
            results.append({
                "id": pmid,
                "pmid": pmid,
                "pmc_id": pmc_id,
                "doi": doi,
                "title": title,
                "year": year,
                "authors": authors,
                "abstract": abstract,
                "venue": venue,
                "landing_page_url": landing_page_url,
                "full_text_url": pmc_url or landing_page_url,
                "pmc_url": pmc_url,
                "source": "pubmed"
            })
        
        return {"total": len(results), "data": results}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except ET.ParseError as e:
        return {"error": f"XML parse error: {e}", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}

def search_eric(query, limit=10):
    """Search ERIC (Education Resources Information Center) database.
    
    ERIC is the authoritative database for education research, including:
    - Journal articles (EJ)
    - ERIC Documents (ED) - reports, guides, conference papers
    """
    url = ERIC_BASE_URL
    params = {
        "search": query,
        "rows": limit,
        "format": "json",
        "fields": "id,title,author,description,publicationdateyear,journalname,publisher,publicationtype,peerreviewed,doi,url,e_fulltextauth"
    }
    try:
        response = requests.get(url, params=params, headers=get_headers(), timeout=REQUEST_TIMEOUT)
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "data": []}
        data = response.json()
        
        results = []
        response_data = data.get("response", {})
        for doc in response_data.get("docs", []):
            # Year is directly available as publicationdateyear
            year = doc.get("publicationdateyear")
            
            # Build author list - ERIC returns author as list
            authors = []
            author_data = doc.get("author", [])
            if isinstance(author_data, str):
                # Handle legacy "Smith, John; Doe, Jane" format
                for auth in author_data.split(";"):
                    authors.append(auth.strip())
            elif isinstance(author_data, list):
                authors = author_data
            
            # Determine venue/journal
            venue = doc.get("journalname") or doc.get("publisher") or "ERIC Document"
            
            # Get abstract/description
            abstract = doc.get("description", "")
            
            # ERIC documents have EJ (journal) or ED (document) identifiers
            eric_id = doc.get("id", "")
            
            # Extract publication type (list to string)
            pub_type = doc.get("publicationtype", [])
            pub_type_str = "; ".join(pub_type) if isinstance(pub_type, list) else str(pub_type)
            
            eric_url = f"https://eric.ed.gov/?id={eric_id}" if eric_id else None
            fulltext_auth = str(doc.get("e_fulltextauth", "")).strip().lower() in {"1", "true", "t", "yes"}
            # Same rule as acquisition._eric: ERIC serves full text for both ED documents and EJ journal articles.
            pdf_url = f"https://files.eric.ed.gov/fulltext/{eric_id}.pdf" if fulltext_auth and str(eric_id).startswith(("ED", "EJ")) else None
            landing_page_url = eric_url or doc.get("url")
            results.append({
                "id": eric_id,
                "eric_id": eric_id,
                "doi": doc.get("doi"),  # ERIC sometimes includes DOI
                "title": doc.get("title", ""),
                "year": year,
                "authors": authors,
                "abstract": abstract,
                "venue": venue,
                "publication_type": pub_type_str,
                "peer_reviewed": doc.get("peerreviewed", ""),
                "eric_url": eric_url,
                "landing_page_url": landing_page_url,
                "pdf_url": pdf_url,
                "full_text_url": pdf_url or doc.get("url") or eric_url,
                "source": "eric"
            })
        
        total = response_data.get("numFound", 0)
        return {"total": total, "data": results}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}


def search_trove(query, limit=10):
    """Search Trove (National Library of Australia) for books, research reports, and academic works.
    
    Trove aggregates Australian library holdings, including books, journals, theses,
    research reports, and government publications. Particularly strong for:
    - Australian academic publications
    - Historical and archival material
    - Government reports and grey literature
    - Theses and dissertations from Australian universities
    """
    api_key, credential_status = _provider_api_key("trove")
    if not api_key:
        return {"error": credential_status, "data": []}

    url = f"{TROVE_BASE_URL}/result"
    params = {
        "q": query,
        "category": ["book", "research"],
        "l-limit": limit,
        "include": "workVersions",
        "key": api_key,
    }
    headers = {"Accept": "application/json"}
    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}", "data": []}
        data = response.json()
        
        results = []
        for category in data.get("category", []):
            items = category.get("items", {}).get("item", [])
            for item in items:
                # Extract DOI from identifiers if present
                doi = None
                url_val = None
                for ident in item.get("identifier", []):
                    if ident.get("type") == "doi":
                        doi = ident.get("value", "").replace("https://doi.org/", "").replace("http://doi.org/", "")
                    if ident.get("linktype") in ("fulltext", "openaccess") and not url_val:
                        url_val = _absolute_https_url(ident.get("value"))
                
                # Parse year
                issued = item.get("issued", "")
                year = issued[:4] if issued else None
                
                # Build contributor list
                contributors = item.get("contributor", [])
                authors = contributors if isinstance(contributors, list) else [contributors]
                
                # Parse snippet (remove HTML tags)
                snippets = item.get("snippet", [])
                abstract = " ".join(snippets) if snippets else ""
                # Strip HTML bold tags
                abstract = re.sub(r"</?b>", "", abstract)
                
                trove_url = _absolute_https_url(item.get("troveUrl"))
                results.append({
                    "id": item.get("id"),
                    "doi": doi,
                    "title": item.get("title", ""),
                    "year": year,
                    "authors": authors,
                    "abstract": abstract,
                    "venue": None,  # Trove doesn't always provide journal info at search level
                    "trove_url": trove_url,
                    "url": url_val,
                    "landing_page_url": trove_url or url_val,
                    "pdf_url": url_val if url_val and url_val.lower().split("?")[0].endswith(".pdf") else None,
                    "full_text_url": url_val or trove_url,
                    "type": item.get("type"),
                    "source": "trove"
                })
        
        # Deduplicate by Trove ID (same work can appear in book + research categories)
        seen_ids = set()
        unique = []
        for r in results:
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                unique.append(r)
        
        total = sum(c.get("items", {}).get("total", 0) for c in data.get("category", []))
        return {"total": total, "data": unique}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out", "data": []}
    except Exception as exc:
        return {"error": f"request failed ({type(exc).__name__})", "data": []}




def _provider_api_key(provider):
    return credentials.provider_key(provider)


def _mark_provider_credential_rejected(provider):
    credentials.reject(provider)
