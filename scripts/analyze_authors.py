#!/usr/bin/env python3
"""
bioRxiv Author Affiliation Analyzer
Usage: python3 analyze_authors.py <biorxiv_url_or_doi>

Steps:
  1. Resolve URL to DOI and fetch bioRxiv metadata
  2. Download the full PDF
  3. Extract text from page 1
  4. Parse numbered affiliations; classify company vs. academic
  5. Map author names to their affiliation indices
  6. Find emails on page 1
  7. Report company-affiliated authors and email availability
"""

import sys
import re
import os
import tempfile

import requests

try:
    import pdfplumber
except ImportError:
    print("[setup] Installing pdfplumber...", flush=True)
    os.system(f"{sys.executable} -m pip install pdfplumber -q")
    import pdfplumber


# ---------------------------------------------------------------------------
# Keywords for affiliation classification
# ---------------------------------------------------------------------------

COMPANY_PATTERNS = [
    # Legal entity suffixes
    r"\bInc\.?\b", r"\bCorp\.?\b", r"\bLtd\.?\b", r"\bLLC\b", r"\bLLP\b",
    r"\bGmbH\b", r"\b(?:AG|SE)\b", r"\bS\.?A\.?\b", r"\bB\.?V\.?\b", r"\bN\.?V\.?\b",
    r"\bPLC\b", r"\bCo\.\b",
    # Generic industry descriptors
    r"Pharma(?:ceutical)?s?", r"\bBiotech(?:nology)?\b", r"Therapeutics",
    r"Biosciences?", r"Genomics", r"Proteomics", r"Diagnostics",
    r"Technologies", r"Solutions", r"Innovations?",
    r"\bCapital\b", r"Ventures?", r"\bPartners\b",
    # Known large pharma / biotech companies (names that carry no generic suffix)
    r"\bGenentech\b", r"\bPfizer\b", r"\bNovartis\b",
    r"\bRoche\b", r"\bAstraZeneca\b",
    r"\bGSK\b", r"\bGlaxoSmithKline\b",
    r"\bMerck\b", r"\bSanofi\b",
    r"\bAmgen\b", r"\bBiogen\b", r"\bGilead\b",
    r"\bRegeneron\b", r"\bBioNTech\b", r"\bModerna\b",
    r"\bIllumina\b", r"10x Genomics",
    r"\bBayer\b", r"\bBoehringer\b",
    r"\bTakeda\b", r"\bAbbVie\b", r"\bAbbott\b",
    r"\bVertex\b", r"\bSeagen\b", r"\bBristol.Myers\b",
    r"\bJanssen\b", r"\bAllergan\b", r"\bCelgene\b",
    r"\bBiomarin\b", r"\bAlnylam\b", r"\bBluebird\b",
    r"\bCrispr\b", r"\bEditas\b", r"\bIntellect\b",
    r"\bPacBio\b", r"\bOxford Nanopore\b",
    r"\b23andMe\b", r"\bGenomics England\b",
]

# These terms RELIABLY indicate academic / public institutions.
# "Department" is intentionally excluded — private companies also have departments.
ACADEMIC_PATTERNS = [
    r"Universit",                          # University, Universidad, Università…
    r"\bCollege\b",
    r"\bSchool of\b",
    r"\bFaculty\b",
    r"\bHospital\b", r"\bClinic\b", r"Medical Cent(?:er|re)",
    r"Health System", r"Health Sciences",
    r"National Laboratory", r"National Lab\b",
    r"\bAcademy\b", r"\bAcademie\b", r"\bAcademia\b",
    r"\bGovernment\b", r"\bMinistry\b", r"\bAgency\b",
    r"CNRS\b", r"INSERM\b", r"\bNIH\b", r"\bHHMI\b",
    r"\bIRCCS\b",                          # Italian public research hospital
]


def is_company(affiliation: str) -> bool:
    for pat in COMPANY_PATTERNS:
        if re.search(pat, affiliation, re.IGNORECASE):
            for acad in ACADEMIC_PATTERNS:
                if re.search(acad, affiliation, re.IGNORECASE):
                    return False
            return True
    return False


# ---------------------------------------------------------------------------
# Step 1: Resolve DOI / URL
# ---------------------------------------------------------------------------

def extract_doi(identifier: str) -> tuple:
    """
    Pull a DOI from a bioRxiv URL or bare string.
    Returns (doi_for_api, doi_with_version_for_pdf).

    bioRxiv DOIs look like: 10.1101/2024.01.15.575666
    Versioned form (for PDF URL):          10.1101/2024.01.15.575666v1
    """
    m = re.search(r"(10\.\d{4,}/[^\s\"'?#]+)", identifier)
    if not m:
        raise ValueError(f"Cannot extract DOI from: {identifier!r}")
    full = m.group(1).rstrip("/")
    # Strip trailing version suffix (v1, v2, …) for the base DOI
    base = re.sub(r"v\d+$", "", full)
    # Keep version for the PDF URL; if absent use the base
    versioned = full if re.search(r"v\d+$", full) else base
    return base, versioned


def fetch_biorxiv_metadata(doi: str) -> dict:
    url = f"https://api.biorxiv.org/details/biorxiv/{doi}/na/json"
    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if data.get("messages", [{}])[0].get("status") == "ok":
            return data["collection"][0]
    except Exception:
        pass
    return {}


# ---------------------------------------------------------------------------
# Steps 2–3: Download PDF, extract page-1 text
# ---------------------------------------------------------------------------

_PDF_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/pdf,application/octet-stream,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.biorxiv.org/",
}


def download_pdf(doi_versioned: str) -> str:
    """Download the bioRxiv full PDF; return local temp-file path."""
    # Try versioned URL first, then un-versioned fallback
    base_doi = re.sub(r"v\d+$", "", doi_versioned)
    candidates = [
        f"https://www.biorxiv.org/content/{doi_versioned}.full.pdf",
        f"https://www.biorxiv.org/content/{base_doi}.full.pdf",
    ]
    last_err = None
    for pdf_url in candidates:
        print(f"  Trying: {pdf_url}")
        try:
            with requests.Session() as s:
                # First visit the abstract page to get a session cookie
                s.get(
                    f"https://www.biorxiv.org/content/{doi_versioned}",
                    headers=_PDF_HEADERS,
                    timeout=20,
                )
                resp = s.get(pdf_url, headers=_PDF_HEADERS, timeout=60, stream=True)
                resp.raise_for_status()
                tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                for chunk in resp.iter_content(8192):
                    tmp.write(chunk)
                tmp.close()
                return tmp.name
        except requests.HTTPError as exc:
            last_err = exc
            continue
    raise last_err


def extract_page1_text(pdf_path: str) -> str:
    with pdfplumber.open(pdf_path) as pdf:
        if not pdf.pages:
            return ""
        return pdf.pages[0].extract_text() or ""


# ---------------------------------------------------------------------------
# Steps 4–5: Parse affiliations and authors
# ---------------------------------------------------------------------------

def parse_affiliations(text: str) -> dict:
    """
    Return {index: affiliation_string} for numbered affiliation lines.

    Handles several common bioRxiv PDF layouts:
      1Department of ...          (no separator)
      1. Department of ...        (dot separator)
      ¹Department of ...          (Unicode superscript)
      12 3Department of ...       (manuscript line-number prefix)
    """
    affiliations = {}
    superscript_map = str.maketrans("¹²³⁴⁵⁶⁷⁸⁹⁰", "1234567890")
    lines = text.translate(superscript_map).split("\n")

    for line in lines:
        line = line.strip()

        # Format A: optional manuscript-line-number prefix, then affiliation number
        # immediately followed by capital letter (no separator)
        # e.g. "10 1Department of..." or "1Department of..."
        m = re.match(r"^(?:\d{1,3}\s+)?(\d{1,2})([A-Z][a-z].{4,})", line)
        if m:
            idx = int(m.group(1))
            aff = m.group(2).strip()
            affiliations[idx] = aff
            continue

        # Format B: affiliation number with separator (dot, paren, space)
        # e.g. "1. Department of..." or "1) Department..."
        m = re.match(r"^(\d{1,2})[.)]\s+([A-Z].{5,})", line)
        if m:
            idx = int(m.group(1))
            aff = m.group(2).strip()
            affiliations[idx] = aff

    return affiliations


def parse_authors(text: str) -> list:
    """
    Best-effort extraction of author names with their affiliation indices.
    Returns [{"name": str, "indices": [int, ...]}]
    """
    superscript_map = str.maketrans("¹²³⁴⁵⁶⁷⁸⁹⁰", "1234567890")
    text_norm = text.translate(superscript_map)

    # Candidate author lines: many capitalised words, short enough to be a name list.
    # Strip a leading manuscript line-number if present (e.g. "4 Phillip Thienger1...").
    candidates = []
    for line in text_norm.split("\n"):
        line = line.strip()
        # Remove leading manuscript line-number (up to 3 digits followed by space)
        line = re.sub(r"^\d{1,3}\s+(?=[A-Z])", "", line)
        stripped = re.sub(r"\d+,?", "", line)
        words = stripped.split()
        cap_words = [w for w in words if w and w[0].isupper() and w.isalpha()]
        if len(cap_words) >= 3 and len(words) <= 25:
            candidates.append(line)

    NAME_RE = re.compile(
        r"^([A-Z][a-zÀ-ÿ\-']+"           # First name
        r"(?:\s+[A-Z]\.?)?"               # Optional middle initial
        r"(?:\s+[A-Z][a-zÀ-ÿ\-']+)*)"   # Last name(s)
        r"([\d,*†‡§¶ ]*)?$"
    )

    for line in candidates[:5]:
        # Split only at commas that are followed by a capital letter (inter-author)
        tokens = re.split(r",\s*(?=[A-Z])", line)
        candidate_authors = []
        valid = True
        for tok in tokens:
            tok = tok.strip()
            if not tok:
                continue
            m = NAME_RE.match(tok)
            if m:
                name = m.group(1).strip()
                raw_idx = m.group(2) or ""
                indices = [int(x) for x in re.findall(r"\d+", raw_idx)]
                candidate_authors.append({"name": name, "indices": indices})
            else:
                valid = False
                break
        if valid and len(candidate_authors) >= 2:
            return candidate_authors

    return []


# ---------------------------------------------------------------------------
# Step 6: Extract emails
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


def extract_emails(text: str) -> list:
    return list(set(EMAIL_RE.findall(text)))


# ---------------------------------------------------------------------------
# Step 7: Main report
# ---------------------------------------------------------------------------

def analyze(identifier: str):
    print(f"\n{'='*62}")
    print("  bioRxiv Author Affiliation Analyzer")
    print(f"{'='*62}")
    print(f"  Input : {identifier}\n")

    # --- Step 1 ---
    print("[1/6] Resolving DOI and fetching metadata...")
    try:
        doi_base, doi_versioned = extract_doi(identifier)
    except ValueError as exc:
        print(f"  ERROR: {exc}")
        sys.exit(1)
    print(f"  DOI (base)     : {doi_base}")
    print(f"  DOI (versioned): {doi_versioned}")

    meta = fetch_biorxiv_metadata(doi_base)
    if meta:
        print(f"  Title  : {meta.get('title', 'N/A')}")
        print(f"  Authors: {meta.get('authors', 'N/A')}")
    else:
        print("  (Could not fetch metadata from bioRxiv API)")

    # --- Step 2 ---
    print("\n[2/6] Downloading PDF...")
    try:
        pdf_path = download_pdf(doi_versioned)
        print(f"  Saved : {pdf_path}")
    except Exception as exc:
        print(f"  ERROR: {exc}")
        sys.exit(1)

    # --- Step 3 ---
    print("\n[3/6] Extracting first-page text...")
    try:
        page1 = extract_page1_text(pdf_path)
        print(f"  Characters extracted: {len(page1)}")
    except Exception as exc:
        print(f"  ERROR: {exc}")
        sys.exit(1)
    finally:
        os.unlink(pdf_path)

    if not page1.strip():
        print("  WARNING: First page text is empty (possibly a scanned PDF).")
        sys.exit(1)

    # --- Step 4 ---
    print("\n[4/6] Parsing affiliations...")
    affiliations = parse_affiliations(page1)
    if affiliations:
        for idx in sorted(affiliations):
            label = "[COMPANY]" if is_company(affiliations[idx]) else "[academic/gov]"
            print(f"  {idx:>2}. {affiliations[idx][:80]}  {label}")
    else:
        print("  (No numbered affiliations found on page 1)")

    # --- Step 5 ---
    print("\n[5/6] Mapping authors to affiliations...")
    authors = parse_authors(page1)
    if authors:
        for a in authors:
            print(f"  {a['name']}  →  indices {a['indices']}")
    else:
        print("  (Could not parse individual author–affiliation mappings)")

    # --- Step 6 ---
    print("\n[6/6] Extracting emails from page 1...")
    emails = extract_emails(page1)
    if emails:
        for e in sorted(emails):
            print(f"  {e}")
    else:
        print("  (No emails found on page 1)")

    # --- Report ---
    company_idx_set = {idx for idx, aff in affiliations.items() if is_company(aff)}

    print(f"\n{'='*62}")
    print("  RESULTS")
    print(f"{'='*62}")

    company_authors = [
        a for a in authors
        if any(i in company_idx_set for i in a["indices"])
    ]

    if company_authors:
        print("\n  Authors with company affiliations:")
        for a in company_authors:
            company_affs = [
                affiliations[i] for i in a["indices"] if i in company_idx_set
            ]
            print(f"\n    Name        : {a['name']}")
            for aff in company_affs:
                print(f"    Affiliation : {aff}")
    elif company_idx_set:
        print("\n  Company-type affiliations found (author mapping unavailable):")
        for idx in sorted(company_idx_set):
            print(f"    [{idx}] {affiliations[idx]}")
    else:
        print("\n  No company-affiliated authors detected.")

    print("\n  Email availability on page 1:")
    if emails:
        print(f"    {', '.join(sorted(emails))}")
        if company_authors and emails:
            # Heuristic: check if any email domain hints at the company name
            for a in company_authors:
                for e in emails:
                    domain = e.split("@")[-1].lower()
                    name_parts = a["name"].lower().split()
                    if any(part in domain for part in name_parts if len(part) > 3):
                        print(f"    Possible match: {e}  ←→  {a['name']}")
    else:
        print("    None found on page 1.")

    print(f"\n{'='*62}\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 analyze_authors.py <biorxiv_url_or_doi>")
        print()
        print("Examples:")
        print("  python3 analyze_authors.py https://www.biorxiv.org/content/10.1101/2021.01.01.425207v1")
        print("  python3 analyze_authors.py 10.1101/2021.01.01.425207")
        sys.exit(1)

    analyze(sys.argv[1])
