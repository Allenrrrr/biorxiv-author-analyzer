---
name: biorxiv-author-analyzer
description: Download a bioRxiv paper, identify authors affiliated with companies (not universities/institutes), and check if their emails appear on the first page. Trigger when asked to analyze a bioRxiv paper's authors, affiliations, or industry emails.
version: 1.0.0
argument-hint: <biorxiv_url_or_doi>
allowed-tools: Bash
metadata:
  openclaw:
    requires:
      bins:
        - python3
    install:
      - kind: uv
        packages: [pdfplumber, requests]
---

# bioRxiv Author Affiliation Analyzer

This skill downloads a bioRxiv paper, parses the first page to extract author affiliations, classifies which authors are affiliated with companies (industry) vs. academic/government institutions, and reports whether emails are available for those company-affiliated authors.

## How to Use

When the user provides a bioRxiv URL or DOI, run:

```bash
python3 ~/.openclaw/workspace/skills/biorxiv-author-analyzer/scripts/analyze_authors.py "<url_or_doi>"
```

If running locally from this skill directory:

```bash
python3 scripts/analyze_authors.py "<url_or_doi>"
```

## What Counts as a Company Affiliation

**Company indicators** (these trigger company classification):
Inc., Corp., Ltd., LLC, LLP, GmbH, AG, SA, BV, NV, PLC, Pharma, Biotech,
Therapeutics, Biosciences, Technologies, Genomics, Diagnostics, Proteomics,
Solutions, Innovations, Laboratories, Labs, Capital, Ventures, Partners.

**Academic/government indicators** (these override and mark as non-company):
University, Institut(e), College, School of, Faculty, Department, Hospital,
Clinic, Medical Center, Health System, Research Center/Centre, National
Laboratory, Academy, Government, Ministry, Agency.

## Workflow Steps

1. **Resolve URL** — extract DOI from the provided URL; call the bioRxiv API for title and author metadata.
2. **Download PDF** — fetch the `.full.pdf` from bioRxiv.
3. **Extract first page** — use pdfplumber to get text from page 1 only.
4. **Parse affiliations** — find numbered affiliation lines; classify each as company or academic/government.
5. **Map authors** — link author names (with their superscript indices) to company affiliations.
6. **Find emails** — regex-scan the first page for email addresses.
7. **Report** — list company-affiliated authors, their organizations, and any emails on the first page.

## Example

**User:** "Analyze the authors of https://www.biorxiv.org/content/10.1101/2024.01.01.573000v1"

**Action:** Run the script with that URL, then present:
- Paper title and author count
- List of company-affiliated authors and their organizations
- All emails found on the first page, noting which belong to company-affiliated authors

## Notes

- If the script cannot parse individual author–affiliation mappings (unusual PDF layout), it will still report all company-type affiliations and all emails found.
- Some papers spill affiliations onto page 2; this skill covers page 1 only, per the assignment.
- pdfplumber is auto-installed via pip if absent.
- Corresponding-author emails are typically shown at the bottom of page 1 or in a footnote.
