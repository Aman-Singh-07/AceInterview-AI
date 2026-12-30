"""
utils/pdf_parser.py

Structured PDF extraction with diagnostics, conservative duplicate header/footer
removal, multi-column/CID/encoding detection, table extraction, and
section-prioritized content budgeting (replacing the legacy 4,000-char slice).

Does NOT perform OCR or call external services. Logs metadata only (never raw
PDF text, paths, candidate names, or raw exception strings).
"""

from collections import Counter
import logging
import re
from typing import Dict, List, Optional, Tuple
import pdfplumber

MAX_EXTRACTED_PAGES = 10
MAX_PAGE_EXTRACTED_CHARS = 20000
MAX_TOTAL_EXTRACTED_CHARS = 100000
# Approximate safe input budget (~3,000 estimated input tokens at ~4 chars/token).
# Distinct from the model's output max_tokens=2000 limit.
MAX_PROMPT_RESUME_CHARS = 12000
MIN_USABLE_TEXT_CHARS = 50

_CID_RE = re.compile(r"\(cid:\d+\)")

_SECTION_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("education", re.compile(r"^(?:education|academic background|academics|qualifications)\s*:?$", re.I)),
    ("internships", re.compile(r"^(?:internships?|internship experience|industrial training)\s*:?$", re.I)),
    ("experience", re.compile(r"^(?:experience|work experience|professional experience|employment(?: history)?)\s*:?$", re.I)),
    ("projects", re.compile(r"^(?:projects?|academic projects?|personal projects?|key projects?|technical projects?)\s*:?$", re.I)),
    ("skills", re.compile(r"^(?:skills?|technical skills|core competencies|tech stack|technologies|tools & technologies)\s*:?$", re.I)),
    ("certifications", re.compile(r"^(?:certifications?|licenses?(?: & certifications?)?|certificates?)\s*:?$", re.I)),
    ("competitive_programming", re.compile(r"^(?:competitive programming|coding profiles?|problem solving|hackathons?)\s*:?$", re.I)),
    ("achievements", re.compile(r"^(?:achievements?|awards?|honors?|accomplishments?|publications?)\s*:?$", re.I)),
    ("leadership", re.compile(r"^(?:leadership|extracurricular(?: activities)?|positions? of responsibility|volunteering|activities)\s*:?$", re.I)),
    ("summary", re.compile(r"^(?:summary|professional summary|objective|career objective|profile|about me)\s*:?$", re.I)),
]

# Higher number = kept preferentially when compacting above MAX_PROMPT_RESUME_CHARS.
_SECTION_PRIORITY = {
    "experience": 1,
    "internships": 1,
    "projects": 1,
    "skills": 1,
    "education": 1,
    "competitive_programming": 1,
    "achievements": 1,
    "certifications": 1,
    "leadership": 1,
    "summary": 2,
    "general": 3,
}

_COMMON_TECH_SHORT_RE = re.compile(r"(?i)\b(?:python|java|sql|aws|docker|git|c\+\+|c#|javascript|react|node\.js)\b")


def is_password_error(exc: Exception) -> bool:
    """Detects encrypted/password-protected PDF errors without exposing exception text."""
    cls_name = type(exc).__name__.lower()
    if "password" in cls_name or "encrypted" in cls_name:
        return True
    inner = getattr(exc, "args", ())
    for arg in inner:
        if "PDFPasswordIncorrect" in type(arg).__name__:
            return True
    return False


def _detect_section(line: str) -> Optional[str]:
    cleaned = re.sub(r"^[#*\-\u2022\s]+", "", line.strip())
    cleaned = re.sub(r"\s*[:\-–—]+\s*$", "", cleaned).strip()
    if not cleaned or len(cleaned) > 48:
        return None
    for name, rx in _SECTION_PATTERNS:
        if rx.match(cleaned):
            return name
    return None


def _detect_multicolumn(page) -> bool:
    """
    Lightweight x-coordinate word-bbox heuristic flagging likely two-column layouts.
    Does not claim full multi-column reconstruction.
    """
    try:
        words = page.extract_words(keep_blank_chars=False, use_text_flow=False) or []
    except Exception:
        return False
    width = float(getattr(page, "width", 0) or 0)
    if width <= 0 or len(words) < 30:
        return False
    mid = width * 0.5
    gap_left = width * 0.44
    gap_right = width * 0.56
    # Count rows (binned by ~6pt vertical buckets) having words cleanly on both sides of the mid gutter.
    rows: Dict[int, Tuple[int, int, int]] = {}
    for w in words:
        x0 = float(w.get("x0", 0))
        x1 = float(w.get("x1", 0))
        top_bin = int(float(w.get("top", 0)) // 8)
        left, cross, right = rows.get(top_bin, (0, 0, 0))
        if x1 <= gap_left:
            left += 1
        elif x0 >= gap_right:
            right += 1
        elif x0 < mid < x1:
            cross += 1
        rows[top_bin] = (left, cross, right)
    split_rows = sum(1 for l, c, r in rows.values() if l >= 1 and r >= 1 and c == 0)
    return split_rows >= 5


def _extract_table_rows(page) -> Tuple[int, List[str]]:
    """Extracts readable non-empty table rows without dropping technical symbols."""
    try:
        tables = page.extract_tables() or []
    except Exception:
        return 0, []
    rows_text: List[str] = []
    for table in tables:
        for row in (table or []):
            if not row:
                continue
            cells = [re.sub(r"\s+", " ", str(c)).strip() for c in row if c and str(c).strip()]
            if cells:
                rows_text.append(" | ".join(cells))
    return len(tables), rows_text


def _count_hyperlinks(page) -> int:
    try:
        links = getattr(page, "hyperlinks", None)
        return len(links) if isinstance(links, list) else 0
    except Exception:
        return 0


def _clean_line_preserve_tokens(line: str) -> str:
    """Normalizes internal horizontal runs while preserving C++, C#, .NET, Node.js, CI/CD, 9.86/10, 2024–2028."""
    cleaned = line.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    # Collapse repeated spaces/tabs only; keep punctuation and unicode dashes/symbols intact.
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned


def _remove_repeated_headers_footers(pages_lines: List[List[str]]) -> Tuple[List[List[str]], int]:
    """
    Conservatively removes exact duplicate top/bottom edge lines repeating across
    >= 2 pages. Never removes section headings or lines containing common tech tokens.
    """
    if len(pages_lines) < 2:
        return pages_lines, 0

    top_counts: Counter = Counter()
    bot_counts: Counter = Counter()
    for lines in pages_lines:
        if lines:
            top_counts[lines[0]] += 1
            if len(lines) > 1:
                bot_counts[lines[-1]] += 1

    def _removable(line: str, count: int) -> bool:
        if count < 2:
            return False
        if not line or len(line) > 90:
            return False
        if _detect_section(line) is not None:
            return False
        if _COMMON_TECH_SHORT_RE.search(line):
            return False
        # Safe for page numbers ("Page 1 of 2", "1/2") or exact short repeated banner lines.
        if re.fullmatch(r"(?i)(?:page\s+\d+(?:\s*(?:of|/)\s*\d+)?|\d+\s*/\s*\d+)", line.strip()):
            return True
        return count == len(pages_lines)

    removed = 0
    out: List[List[str]] = []
    for lines in pages_lines:
        cur = list(lines)
        if cur and _removable(cur[0], top_counts[cur[0]]):
            cur.pop(0)
            removed += 1
        if cur and _removable(cur[-1], bot_counts[cur[-1]]):
            cur.pop()
            removed += 1
        out.append(cur)
    return out, removed


def _compact_lines_section_aware(
    source_lines: List[Tuple[str, str, str]],
    max_budget_chars: int,
) -> Tuple[List[Tuple[str, str, str]], bool, int, List[str]]:
    """
    Preserves high-value sections across ALL pages (never slicing off the final
    page blindly) when total text exceeds max_budget_chars.
    Returns `(kept_lines, content_omitted, omitted_char_count, omitted_sections)`.
    """
    total_chars = sum(len(t) + 1 for _, _, t in source_lines)
    if total_chars <= max_budget_chars:
        return source_lines, False, 0, []

    # First pass: keep all Priority 1 lines (Education, Internships, Experience, Projects,
    # Skills, CP, Achievements, Certifications, Leadership); drop Tier 3 then Tier 2 first.
    kept_indices = set(range(len(source_lines)))
    omitted_sections_set = set()
    omitted_chars = 0

    for target_priority in (3, 2):
        for idx, (_, section, text) in enumerate(source_lines):
            if total_chars - omitted_chars <= max_budget_chars:
                break
            if idx in kept_indices and _SECTION_PRIORITY.get(section, 3) == target_priority:
                if _detect_section(text) is None:
                    kept_indices.remove(idx)
                    omitted_chars += len(text) + 1
                    omitted_sections_set.add(section)

    # If still over budget, trim proportionally from the longest Tier 1 sections while
    # preserving every section heading and balanced coverage across all pages.
    if total_chars - omitted_chars > max_budget_chars:
        by_section: Dict[str, List[int]] = {}
        for idx in sorted(kept_indices):
            _, sec, text = source_lines[idx]
            if _detect_section(text) is None:
                by_section.setdefault(sec, []).append(idx)
        while total_chars - omitted_chars > max_budget_chars and any(by_section.values()):
            # Drop tail line from whichever section currently holds the most characters.
            heaviest_sec = max(
                (s for s, idxs in by_section.items() if idxs),
                key=lambda s: sum(len(source_lines[i][2]) for i in by_section[s]),
                default=None,
            )
            if heaviest_sec is None or len(by_section[heaviest_sec]) <= 1:
                break
            drop_idx = by_section[heaviest_sec].pop()
            if drop_idx in kept_indices:
                kept_indices.remove(drop_idx)
                omitted_chars += len(source_lines[drop_idx][2]) + 1
                omitted_sections_set.add(heaviest_sec)

    kept_lines = [source_lines[i] for i in sorted(kept_indices)]
    return kept_lines, (omitted_chars > 0), omitted_chars, sorted(omitted_sections_set)


def extract_resume_from_pdf(
    pdf_path: str,
    max_pages: int = MAX_EXTRACTED_PAGES,
    max_budget_chars: int = MAX_PROMPT_RESUME_CHARS,
    max_page_chars: int = MAX_PAGE_EXTRACTED_CHARS,
    max_total_chars: int = MAX_TOTAL_EXTRACTED_CHARS,
) -> dict:
    """
    Extracts structured text, numbered lines, and ExtractionQuality metadata
    from a PDF without OCR, external services, or PII-bearing logs.

    Enforces per-page and total extracted character caps in addition to the
    page-count cap. Application-level bounds reduce exposure but do not replace
    process-level resource isolation against adversarial PDF parser payloads.
    """
    warnings: List[str] = []
    safe_page_cap = max(500, int(max_page_chars))
    safe_total_cap = max(1000, int(max_total_chars))
    page_text_truncated = False
    total_text_truncated = False
    try:
        pages_lines: List[List[str]] = []
        empty_pages: List[int] = []
        chars_per_page: List[int] = []
        table_count = 0
        hyperlinks_count = 0
        suspected_multicolumn = False
        raw_total_chars = 0
        accumulated_extracted_chars = 0

        with pdfplumber.open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                return {
                    "text": None,
                    "lines": [],
                    "error": "Unable to read resume. The PDF contains no pages.",
                    "error_category": "empty_or_scanned",
                    "metadata": {"page_count": 0, "extraction_quality": "low", "warnings": ["No pages found."]},
                }

            pages_to_read = min(page_count, max_pages)
            partial_extraction = page_count > max_pages
            if partial_extraction:
                warnings.append(f"Only the first {max_pages} of {page_count} pages were processed.")

            for p_idx in range(pages_to_read):
                if accumulated_extracted_chars >= safe_total_cap:
                    total_text_truncated = True
                    partial_extraction = True
                    break

                page = pdf.pages[p_idx]
                hyperlinks_count += _count_hyperlinks(page)
                if _detect_multicolumn(page):
                    suspected_multicolumn = True

                raw_text = page.extract_text() or ""
                if len(raw_text) > safe_page_cap:
                    raw_text = raw_text[:safe_page_cap]
                    page_text_truncated = True
                    partial_extraction = True
                raw_total_chars += len(raw_text)
                cleaned_lines = [
                    _clean_line_preserve_tokens(ln)
                    for ln in raw_text.splitlines()
                    if _clean_line_preserve_tokens(ln)
                ]

                p_tables, table_rows = _extract_table_rows(page)
                table_count += p_tables
                existing_norm = {ln.lower() for ln in cleaned_lines}
                for row_str in table_rows:
                    if row_str.lower() not in existing_norm and not any(row_str.split(" | ")[0].lower() in x for x in existing_norm):
                        cleaned_lines.append(row_str)

                # Bound each page's combined text + table output and total accumulated text
                page_kept: List[str] = []
                page_chars = 0
                for ln in cleaned_lines:
                    if page_chars + len(ln) > safe_page_cap:
                        page_text_truncated = True
                        partial_extraction = True
                        remaining_page = safe_page_cap - page_chars
                        if remaining_page > 0:
                            page_kept.append(ln[:remaining_page])
                            page_chars += remaining_page
                        break
                    if accumulated_extracted_chars + page_chars + len(ln) > safe_total_cap:
                        total_text_truncated = True
                        partial_extraction = True
                        remaining_total = safe_total_cap - (accumulated_extracted_chars + page_chars)
                        if remaining_total > 0:
                            page_kept.append(ln[:remaining_total])
                            page_chars += remaining_total
                        break
                    page_kept.append(ln)
                    page_chars += len(ln)

                accumulated_extracted_chars += page_chars
                chars_per_page.append(page_chars)
                if page_chars == 0:
                    empty_pages.append(p_idx + 1)
                pages_lines.append(page_kept)

        if page_text_truncated:
            warnings.append(f"One or more pages exceeded the per-page extraction limit ({safe_page_cap} chars) and were truncated.")
        if total_text_truncated:
            warnings.append(f"Document exceeded the total extraction limit ({safe_total_cap} chars); remaining content was omitted.")

        pages_lines, duplicate_headers_removed = _remove_repeated_headers_footers(pages_lines)

        # Build stable numbered lines tagged with canonical section names
        all_lines: List[Tuple[str, str, str]] = []
        sections_found: List[str] = []
        current_section = "general"
        line_num = 0
        for p_lines in pages_lines:
            for ln in p_lines:
                detected = _detect_section(ln)
                if detected is not None:
                    current_section = detected
                    if detected not in sections_found:
                        sections_found.append(detected)
                line_num += 1
                all_lines.append((f"L{line_num}", current_section, ln))

        full_text = "\n".join(t for _, _, t in all_lines)
        if not full_text.strip():
            return {
                "text": None,
                "lines": [],
                "error": "Unable to read resume. No selectable text was found (this may be a scanned or image-only PDF).",
                "error_category": "empty_or_scanned",
                "metadata": {
                    "page_count": page_count,
                    "pages_processed": pages_to_read,
                    "empty_pages": empty_pages,
                    "extraction_quality": "low",
                    "warnings": ["No selectable text found."],
                },
            }

        if len(full_text.strip()) < MIN_USABLE_TEXT_CHARS:
            return {
                "text": None,
                "lines": [],
                "error": "Resume text is too short for a reliable evaluation. Please upload a complete text-readable PDF.",
                "error_category": "insufficient_text",
                "metadata": {
                    "page_count": page_count,
                    "pages_processed": pages_to_read,
                    "original_char_count": raw_total_chars,
                    "processed_char_count": len(full_text),
                    "extraction_quality": "low",
                    "warnings": ["Insufficient extracted text."],
                },
            }

        cid_count = len(_CID_RE.findall(full_text))
        cid_ratio = round(min(1.0, (cid_count * 7) / max(1, len(full_text))), 4)
        non_printable = sum(1 for ch in full_text if ch != "\n" and ch != "\t" and (ord(ch) < 32 or ch == "\ufffd"))
        non_printable_ratio = round(non_printable / max(1, len(full_text)), 4)
        suspected_encoding_issues = (cid_count >= 3 or cid_ratio >= 0.02 or non_printable_ratio >= 0.02)

        if suspected_encoding_issues:
            warnings.append("Some characters could not be decoded cleanly (possible custom or embedded font encoding issue).")
        if suspected_multicolumn:
            warnings.append("Possible multi-column layout detected; reading order may require manual verification.")
        if empty_pages:
            warnings.append(f"Empty or image-only page(s) detected: {', '.join(str(p) for p in empty_pages)}.")

        kept_lines, content_omitted, omitted_chars, omitted_sections = _compact_lines_section_aware(
            all_lines,
            max_budget_chars=max_budget_chars,
        )
        if content_omitted:
            partial_extraction = True
            sec_label = ", ".join(omitted_sections) if omitted_sections else "lower-priority sections"
            warnings.append(
                f"Resume exceeded the single-request input budget ({omitted_chars} chars omitted from {sec_label}); analysis is partial."
            )

        processed_text = "\n".join(t for _, _, t in kept_lines)
        word_count = len(processed_text.split())

        if suspected_encoding_issues or (empty_pages and len(empty_pages) >= pages_to_read):
            quality = "low"
        elif partial_extraction or content_omitted or suspected_multicolumn or empty_pages:
            quality = "partial"
        else:
            quality = "good"

        metadata = {
            "page_count": page_count,
            "pages_processed": pages_to_read,
            "empty_pages": empty_pages,
            "original_char_count": raw_total_chars,
            "processed_char_count": len(processed_text),
            "word_count": word_count,
            "chars_per_page": chars_per_page,
            "section_headers_found": sections_found,
            "cid_artifact_count": cid_count,
            "cid_artifact_ratio": cid_ratio,
            "non_printable_ratio": non_printable_ratio,
            "suspected_encoding_issues": suspected_encoding_issues,
            "suspected_reading_order_issues": suspected_multicolumn,
            "suspected_multicolumn": suspected_multicolumn,
            "duplicate_headers_removed": duplicate_headers_removed,
            "table_count": table_count,
            "hyperlinks_count": hyperlinks_count,
            "partial_extraction": partial_extraction,
            "content_omitted": content_omitted,
            "page_text_truncated": page_text_truncated,
            "total_text_truncated": total_text_truncated,
            "omitted_char_count": omitted_chars,
            "omitted_sections": omitted_sections,
            "extraction_quality": quality,
            "warnings": warnings,
        }
        return {
            "text": processed_text,
            "lines": kept_lines,
            "error": None,
            "error_category": None,
            "metadata": metadata,
        }

    except Exception as exc:
        if is_password_error(exc):
            logging.error("pdf_parse_failed category=encrypted_pdf error_class=%s", type(exc).__name__)
            return {
                "text": None,
                "lines": [],
                "error": "This PDF is password-protected. Please unlock it and upload again.",
                "error_category": "encrypted_pdf",
                "metadata": {"extraction_quality": "low", "warnings": ["Password-protected PDF."]},
            }
        logging.error("pdf_parse_failed category=corrupted_pdf error_class=%s", type(exc).__name__)
        return {
            "text": None,
            "lines": [],
            "error": "Unable to process this PDF. Please verify the file is not corrupted and try again.",
            "error_category": "corrupted_pdf",
            "metadata": {"extraction_quality": "low", "warnings": ["PDF parsing failed."]},
        }


def extract_text_from_pdf(pdf_path):
    """
    Backward-compatible helper returning `(cleaned_text, error_message)`.
    """
    res = extract_resume_from_pdf(pdf_path)
    return res["text"], res["error"]
