#!/usr/bin/env python3
"""Optional PDF ingestion: extract real text with the preinstalled tools.

The runtime may supply candidate papers as PDFs. This module finds PDFs under
the input directory, extracts text with `pdftotext` and (for scanned pages)
`pdftoppm` + `tesseract`, derives conservative metadata, and writes a
JSON records file that the screening engine can treat like any other export.
It never invents text: every record carries the actual file/page locator, and
extraction failures are reported as warnings.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def run_command(command, timeout=60):
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout)
        return result.returncode, result.stdout, result.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def extract_text(pdf_path, max_pages=8):
    pdf_path = str(pdf_path)
    methods = []
    text = ""
    if shutil.which("pdftotext"):
        code, out, err = run_command(
            ["pdftotext", "-layout", "-f", "1", "-l", str(max_pages),
             pdf_path, "-"], timeout=90)
        if code == 0 and out.strip():
            text = out
            methods.append("pdftotext")
    if len(text.strip()) < 200 and shutil.which("pdftoppm") and \
            shutil.which("tesseract"):
        with tempfile.TemporaryDirectory(prefix="pdf-ocr-") as tmp:
            prefix = Path(tmp) / "page"
            code, out, err = run_command(
                ["pdftoppm", "-r", "150", "-png", "-f", "1", "-l", "3",
                 pdf_path, str(prefix)], timeout=120)
            if code == 0:
                ocr_parts = []
                for image in sorted(Path(tmp).glob("page-*.png")):
                    code, out, err = run_command(
                        ["tesseract", str(image), "stdout"], timeout=120)
                    if code == 0 and out.strip():
                        ocr_parts.append(out)
                if ocr_parts:
                    text = "\n\n".join(ocr_parts)
                    methods.append("tesseract-ocr")
    return text, methods


def parse_metadata(text, filename):
    text = text or ""
    head = text[:5000]
    lines = [line.strip() for line in head.splitlines() if line.strip()]
    title = ""
    for line in lines[:20]:
        lowered = line.casefold()
        if lowered in ("abstract", "keywords", "doi", "introduction"):
            continue
        if len(line) >= 15 and not re.match(
                r"^(abstract|keywords|doi|received|accepted|published|copyright|"
                r"www\.|https?://)", lowered):
            title = re.sub(r"^title\s*[:：]\s*", "", line, flags=re.I).strip()
            break
    if not title:
        title = Path(filename).stem
    abstract = ""
    match = re.search(r"abstract\s*[:：]?\s*(.{80,4000}?)(?:\n\s*(?:keywords|"
                      r"introduction|1\.\s*introduction|background)\b)",
                      text, re.I | re.S)
    if match:
        abstract = re.sub(r"\s+", " ", match.group(1)).strip()
    if not abstract:
        body = re.sub(r"\s+", " ", text[:2500]).strip()
        abstract = body
    year = None
    year_matches = re.findall(r"(?:19|20|21)\d{2}", head)
    if year_matches:
        year = int(year_matches[0])
    doi_match = re.search(r"10\.\d{4,9}/[^\s\"<>]+", text)
    doi = doi_match.group(0).rstrip(".,;") if doi_match else ""
    authors = []
    if len(lines) >= 2:
        candidate = lines[1]
        if "@" not in candidate and len(candidate) < 300 and \
                not re.search(r"abstract|journal|doi", candidate, re.I):
            authors = [part.strip() for part in re.split(r"[,;]", candidate)
                       if part.strip()][:20]
    venue = ""
    venue_match = re.search(r"(?:journal|proceedings|conference)\s+of\s+[^\n]{3,120}",
                            head, re.I)
    if venue_match:
        venue = venue_match.group(0).strip()
    return {
        "title": re.sub(r"\s+", " ", title)[:500],
        "abstract": abstract[:3000],
        "authors": authors,
        "year": year,
        "venue": venue,
        "doi": doi,
    }


def ingest_pdfs(input_dir, workdir, max_pdfs=50):
    input_path = Path(input_dir)
    work_path = Path(workdir)
    work_path.mkdir(parents=True, exist_ok=True)
    pdfs = []
    if input_path.is_dir():
        for path in sorted(input_path.rglob("*.pdf")):
            if work_path.resolve() in path.resolve().parents:
                continue
            pdfs.append(path)
    pdfs = pdfs[:max_pdfs]
    records = []
    warnings = []
    for index, pdf in enumerate(pdfs, 1):
        text, methods = extract_text(pdf)
        if len(text.strip()) < 50:
            warnings.append("PDF text extraction produced little/no text: %s"
                            % pdf)
            continue
        meta = parse_metadata(text, pdf.name)
        record_id = "pdf:" + hashlib.sha1(str(pdf.resolve()).encode("utf-8")
                                          ).hexdigest()[:12]
        records.append({
            "record_id": record_id,
            "title": meta["title"],
            "abstract": meta["abstract"],
            "full_text": text[:20000],
            "authors": meta["authors"],
            "year": meta["year"],
            "venue": meta["venue"],
            "doi": meta["doi"],
            "source": "PDF",
            "publication_type": "pdf",
            "locator": {
                "file": str(pdf),
                "page_start": 1,
                "extraction": "+".join(methods) or "unknown",
            },
        })
    output = work_path / "pdf_records.json"
    import json
    output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    if not pdfs:
        warnings.append("no PDF files found under %s" % input_dir)
    return {
        "path": str(output),
        "pdf_count": len(pdfs),
        "record_count": len(records),
        "warnings": warnings,
    }
