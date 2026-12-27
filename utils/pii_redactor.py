"""
utils/pii_redactor.py

Heuristic pre-inference contact-information redaction layer for resume text.
Minimizes unnecessary personal identifiers sent to external AI services without
modifying the original PDF or maintaining any reversible PII mapping.

Limitations:
Heuristic redaction is NOT guaranteed complete anonymization. Unusual layouts,
non-Latin names, embedded graphics, or personal names embedded inside project
descriptions may remain unredacted.
"""

import re
from typing import Dict, List, Tuple

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

# International & Indian phone numbers carefully bounded so years (2024-2028),
# GPAs (9.86/10), percentages (95%), CP ratings (1850), and hex hashes are preserved.
_INTL_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9/.])"
    r"(?:"
    r"(?:\+?91[\s.\-]?)?[6-9]\d{4}[\s.\-]?\d{5}"                  # Indian mobile (+91 / 10-digit)
    r"|0[6-9]\d{9}"                                                # Indian mobile with leading 0
    r"|\+\d{1,3}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){2,4}"     # General +CC international
    r"|\(\d{3}\)[\s.\-]?\d{3}[\s.\-]?\d{4}"                        # (415) 555-0199
    r"|\b\d{3}[\s.\-]\d{3}[\s.\-]\d{4}\b"                          # 415-555-0199
    r")"
    r"(?![A-Za-z0-9/%]|\.\d)"
)
_LABELED_PHONE_RE = re.compile(
    r"(?i)\b(?:phone|tel|telephone|mob|mobile|contact|cell|whatsapp)\s*[:\-]?\s*([+\d][\d\s().\-]{6,18}\d)"
)

# Personal profile / contact URLs only; never strips standalone technology mentions like "GitHub Actions".
_CONTACT_URL_RE = re.compile(
    r"(?i)(?:mailto:[^\s,;<>]+|"
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com/(?:in|pub)/[^\s,;)>]+|github\.com/[A-Za-z0-9_.\-]+/?|wa\.me/\d+|t\.me/[A-Za-z0-9_]+))"
)
_GENERIC_URL_RE = re.compile(r"(?i)https?://[^\s,;)>]+")

_EXPLICIT_ADDRESS_RE = re.compile(
    r"(?i)\b(?:address|location|residence|permanent address|current address)\s*[:\-]\s*.+"
)
_STREET_LINE_RE = re.compile(
    r"(?i)(?:"
    r"\b\d{1,5}\s+[A-Za-z0-9.\s]{2,35}\s(?:street|st\.?|avenue|ave\.?|road|rd\.?|lane|ln\.?|boulevard|blvd\.?|drive|dr\.?|sector|block|colony|nagar|marg|apartment|apt\.?)\b"
    r"|\b(?:pin|pincode|zip|postal)\s*(?:code)?\s*[:\-]?\s*\d{5,6}\b"
    r"|\bapt\.?\s*\d+[A-Za-z]?\b"
    r")"
)

_SECTION_HINT_RE = re.compile(
    r"(?i)^(?:education|experience|work experience|internships?|projects?|skills?|technical skills|"
    r"certifications?|achievements?|awards?|competitive programming|leadership|summary|objective|profile|coursework)\b"
)
_TECH_OR_DEGREE_GUARD_RE = re.compile(
    r"(?i)\b(?:resume|curriculum vitae|cv|b\.?tech|m\.?tech|b\.?s\.?|m\.?s\.?|ph\.?d|bachelor|master|"
    r"engineer|developer|scientist|analyst|intern|student|university|college|institute|school|"
    r"python|java|javascript|typescript|react|node|django|flask|aws|docker|kubernetes|sql|linux|git|"
    r"c\+\+|c#|\.net)\b"
)
_NAME_LINE_RE = re.compile(r"^[A-Z][a-z]+(?:[\s\-'][A-Z][a-z]+){1,3}$")


def _looks_like_date_or_metric_only(snippet: str) -> bool:
    s = snippet.strip()
    if re.fullmatch(r"(?:19|20)\d{2}\s*[\-\u2013\u2014]\s*(?:(?:19|20)\d{2}|present|current)", s, re.IGNORECASE):
        return True
    # Only treat as a metric when it carries a metric marker (decimal, slash, %, or +),
    # never skipping bare 10-15 digit phone numbers like 9876543210 or 09876543211.
    if re.fullmatch(r"\d+\.\d+(?:/\d+(?:\.\d+)?|%|\+)?|\d+(?:/\d+(?:\.\d+)?|%|\+)", s):
        return True
    return False


def _redact_single_line(line: str, is_header_zone: bool) -> Tuple[str, Dict[str, int]]:
    stats = {"emails": 0, "phones": 0, "urls": 0, "addresses": 0, "names": 0}
    if not line or not line.strip():
        return line, stats

    out = line

    # 1. Conservative candidate name heuristic (first few non-empty lines before any section header)
    stripped = out.strip()
    if (
        is_header_zone
        and _NAME_LINE_RE.match(stripped)
        and not _SECTION_HINT_RE.match(stripped)
        and not _TECH_OR_DEGREE_GUARD_RE.search(stripped)
    ):
        stats["names"] += 1
        return "[REDACTED_NAME]", stats

    # 2. Explicit labeled addresses & street/postal lines (restricted carefully so metrics aren't touched)
    if _EXPLICIT_ADDRESS_RE.search(out):
        out = _EXPLICIT_ADDRESS_RE.sub("Address: [REDACTED_ADDRESS]", out)
        stats["addresses"] += 1
    elif is_header_zone and _STREET_LINE_RE.search(out) and not _TECH_OR_DEGREE_GUARD_RE.search(out):
        stats["addresses"] += 1
        return "[REDACTED_ADDRESS]", stats
    elif re.search(r"(?i)\b(?:pin|pincode|zip|postal)\s*(?:code)?\s*[:\-]?\s*\d{5,6}\b", out):
        out = re.sub(
            r"(?i)\b(?:pin|pincode|zip|postal)\s*(?:code)?\s*[:\-]?\s*\d{5,6}\b",
            "[REDACTED_ADDRESS]",
            out,
        )
        stats["addresses"] += 1

    # 3. Emails
    out, n_email = _EMAIL_RE.subn("[REDACTED_EMAIL]", out)
    stats["emails"] += n_email

    # 4. Personal contact URLs (and generic portfolio URLs in contact header zone only)
    out, n_url = _CONTACT_URL_RE.subn("[REDACTED_URL]", out)
    stats["urls"] += n_url
    if is_header_zone and not re.search(r"(?i)\bproject\b", out):
        out, n_gen_url = _GENERIC_URL_RE.subn("[REDACTED_URL]", out)
        stats["urls"] += n_gen_url

    # 5. Labeled phone numbers first, then standalone Indian/international formats
    def _sub_labeled(match):
        raw_num = match.group(1)
        digits = re.sub(r"\D", "", raw_num)
        if len(digits) < 8 or _looks_like_date_or_metric_only(raw_num):
            return match.group(0)
        stats["phones"] += 1
        return match.group(0).replace(raw_num, "[REDACTED_PHONE]")

    out = _LABELED_PHONE_RE.sub(_sub_labeled, out)

    def _sub_phone(match):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        # Indian mobile = 10 digits (or 11 w/ 0, 12 w/ +91); international = 10..15 digits
        if not (10 <= len(digits) <= 15) or _looks_like_date_or_metric_only(raw):
            return raw
        # Guard against matching standalone 10-digit year-pair like 2024-2028
        if re.fullmatch(r"(?:19|20)\d{2}[\s.\-](?:19|20)\d{2}", raw.strip()):
            return raw
        stats["phones"] += 1
        return "[REDACTED_PHONE]"

    out = _INTL_PHONE_RE.sub(_sub_phone, out)
    return out, stats


def redact_resume_text(text: str) -> Tuple[str, Dict[str, int]]:
    """Redacts contact PII line-by-line while preserving line boundaries and technical tokens."""
    totals = {"emails": 0, "phones": 0, "urls": 0, "addresses": 0, "names": 0}
    if not text:
        return text, totals

    lines = text.splitlines()
    out_lines: List[str] = []
    non_empty_seen = 0
    left_header = False

    for line in lines:
        stripped = line.strip()
        if stripped:
            non_empty_seen += 1
            if _SECTION_HINT_RE.match(stripped):
                left_header = True
        in_header = (not left_header) and (non_empty_seen <= 5)
        redacted, st = _redact_single_line(line, is_header_zone=in_header)
        for k, v in st.items():
            totals[k] += v
        out_lines.append(redacted)

    return "\n".join(out_lines), totals


def redact_source_lines(
    source_lines: List[Tuple[str, str, str]],
) -> Tuple[List[Tuple[str, str, str]], Dict[str, int]]:
    """
    Redacts numbered `(ref, section, text)` tuples in lockstep so L1..Ln IDs
    remain 1:1 aligned with the redacted prompt text.
    """
    totals = {"emails": 0, "phones": 0, "urls": 0, "addresses": 0, "names": 0}
    redacted_lines: List[Tuple[str, str, str]] = []
    non_empty_seen = 0
    left_header = False

    for ref, section, text in source_lines:
        stripped = (text or "").strip()
        if stripped:
            non_empty_seen += 1
            if section != "general" or _SECTION_HINT_RE.match(stripped):
                left_header = True
        in_header = (not left_header) and (non_empty_seen <= 5)
        red_text, st = _redact_single_line(text, is_header_zone=in_header)
        for k, v in st.items():
            totals[k] += v
        redacted_lines.append((ref, section, red_text))

    return redacted_lines, totals


def redact_contact_pii(text: str) -> Tuple[str, Dict[str, int]]:
    """
    Heuristic contact-PII redaction for interview prose and code answers.

    Reuses the repository's existing email, phone, and personal-profile URL
    patterns WITHOUT enabling resume-header name/URL/street stripping, so
    technical openings (e.g., "Binary Search", "Event Loop"), documentation
    URLs, and memory addresses (e.g., "address: 0x7fff") are preserved.

    Limitations:
    Heuristic redaction is NOT guaranteed complete anonymization. Free-form
    names, street addresses without labeled contact context, or unusual numeric
    literals (e.g., 10-digit repeated digits starting with 6-9) may be missed
    or conservatively masked.
    """
    totals = {"emails": 0, "phones": 0, "urls": 0, "addresses": 0, "names": 0}
    if not text:
        return text, totals

    def _sub_labeled(match):
        raw_num = match.group(1)
        digits = re.sub(r"\D", "", raw_num)
        if len(digits) < 8 or _looks_like_date_or_metric_only(raw_num):
            return match.group(0)
        totals["phones"] += 1
        return match.group(0).replace(raw_num, "[REDACTED_PHONE]")

    def _sub_phone(match):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if not (10 <= len(digits) <= 15) or _looks_like_date_or_metric_only(raw):
            return raw
        if re.fullmatch(r"(?:19|20)\d{2}[\s.\-](?:19|20)\d{2}", raw.strip()):
            return raw
        totals["phones"] += 1
        return "[REDACTED_PHONE]"

    out_lines: List[str] = []
    for line in text.splitlines(keepends=True):
        out, n_email = _EMAIL_RE.subn("[REDACTED_EMAIL]", line)
        totals["emails"] += n_email
        out, n_url = _CONTACT_URL_RE.subn("[REDACTED_URL]", out)
        totals["urls"] += n_url
        out = _LABELED_PHONE_RE.sub(_sub_labeled, out)
        out = _INTL_PHONE_RE.sub(_sub_phone, out)
        out_lines.append(out)

    return "".join(out_lines), totals


_DISALLOWED_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_COACH_LABELED_ADDRESS_RE = re.compile(
    r"(?i)(?<!ip\s)(?<!mac\s)(?<!memory\s)(?<!base\s)(?<!return\s)(?<!server\s)(?<!host\s)(?<!email\s)(?<!wallet\s)"
    r"\b((?:(?:home|mailing|permanent|current|residential|street)\s+)?address|residence)\s*([:\-])\s*"
    r"(?!0x[0-9a-fA-F]+\b|\d{1,3}(?:\.\d{1,3}){3}\b)([^\r\n;]{4,140}?)(?=\.\s+(?:(?-i:[A-Z])|student|roll|ssn|pan|aadhaar|my\b|i\b|email|phone)|[;\r\n]|$)"
)
_COACH_STREET_RE = re.compile(
    r"(?i)\b\d{1,5}\s+[A-Za-z0-9.\s]{2,35}\s"
    r"(?:street|st\.?|avenue|ave\.?|road|rd\.?|lane|ln\.?|boulevard|blvd\.?|drive|dr\.?|"
    r"sector|block|colony|nagar|marg|apartment|apt\.?)\b"
)
_COACH_POSTAL_RE = re.compile(r"(?i)\b(?:pin|pincode|zip|postal)\s*(?:code)?\s*[:\-]?\s*\d{5,6}\b")

_COACH_LABELED_ID_RE = re.compile(
    r"(?i)\b((?:student|college|university|employee|national|gov(?:ernment)?|govt\.?|tax|voter|"
    r"citizenship|roll|enrollment|enrolment|registration|passport|driver'?s?\s*licen[cs]e|"
    r"licen[cs]e|aadhaar|aadhar|ssn|pan)\s*(?:id|no\.?|num(?:ber)?|#)?)\s*([:\-])\s*"
    r"([A-Za-z0-9][A-Za-z0-9\-/ ]{2,22}[A-Za-z0-9])"
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_GROUPED_12_DIGIT_ID_RE = re.compile(r"(?<![\d.\-/])\d{4}\s\d{4}\s\d{4}(?![\d.\-/])")


def escape_xml_data(text: str) -> str:
    """
    Escapes XML delimiter characters (`&`, `<`, `>`) and removes disallowed
    ASCII control characters so untrusted user/document text cannot break out
    of XML-style prompt boundaries.
    """
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    cleaned = _DISALLOWED_CONTROL_CHAR_RE.sub("", text)
    return cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def redact_coach_pii(text: str) -> Tuple[str, Dict[str, int]]:
    """
    Conservative heuristic PII minimization for Career Coach and roadmap prompts.

    Extends `redact_contact_pii()` with:
    - Labeled personal street addresses and postal/PIN codes (guarding technical
      terms such as `IP address`, `memory address`, and `address: 0x7fff`).
    - Common labeled student/government IDs (requiring at least one digit so
      ordinary prose like `license: MIT` is preserved), SSN, PAN, and grouped
      12-digit numeric identifiers.

    Limitations:
    Pattern-based redaction is NOT complete anonymization. Free-form names,
    unusual identifier formats, obfuscated contact info, or non-standard address
    phrasings may remain unredacted, and rare numeric literals matching a 10- or
    12-digit pattern may be masked conservatively.
    """
    totals = {"emails": 0, "phones": 0, "urls": 0, "addresses": 0, "names": 0, "ids": 0}
    if not text:
        return text, totals

    base_text, base_stats = redact_contact_pii(text)
    for k, v in base_stats.items():
        totals[k] += v

    def _sub_labeled_id(match):
        label, sep, val = match.group(1), match.group(2), match.group(3)
        if not re.search(r"\d", val):
            return match.group(0)
        totals["ids"] += 1
        return f"{label}{sep} [REDACTED_ID]"

    def _sub_labeled_addr(match):
        label, sep, _ = match.group(1), match.group(2), match.group(3)
        totals["addresses"] += 1
        return f"{label}{sep} [REDACTED_ADDRESS]"

    out_lines: List[str] = []
    for line in base_text.splitlines(keepends=True):
        out = _COACH_LABELED_ID_RE.sub(_sub_labeled_id, line)
        out, n_ssn = _SSN_RE.subn("[REDACTED_ID]", out)
        totals["ids"] += n_ssn
        out, n_pan = _PAN_RE.subn("[REDACTED_ID]", out)
        totals["ids"] += n_pan
        out, n_12 = _GROUPED_12_DIGIT_ID_RE.subn("[REDACTED_ID]", out)
        totals["ids"] += n_12

        out = _COACH_LABELED_ADDRESS_RE.sub(_sub_labeled_addr, out)
        out, n_post = _COACH_POSTAL_RE.subn("[REDACTED_ADDRESS]", out)
        totals["addresses"] += n_post
        if not re.search(r"(?i)\b(?:ip|mac|memory|0x[0-9a-f]+)\b", out):
            out, n_street = _COACH_STREET_RE.subn("[REDACTED_ADDRESS]", out)
            totals["addresses"] += n_street
        out_lines.append(out)

    return "".join(out_lines), totals
