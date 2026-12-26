"""
schemas/candidate_profile.py

Versioned Pydantic v2 candidate profile, extraction metadata, JD requirement
schemas, and deterministic evidence-verification helpers for AceInterview AI.

Version constants live here so caching, session storage, and the Phase 3C
deterministic scoring engine stay synchronized.
"""

import re
from typing import Dict, List, Literal, Optional, Sequence, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.role_catalog import COMPETENCY_PATTERNS, build_skill_match_regex, pattern_matches_text

EXTRACTION_VERSION = "3.4"
RESUME_PROMPT_VERSION = "resume-extract-v3.3"
CANDIDATE_SCHEMA_VERSION = "3.3"
RUBRIC_VERSION = "role-v1.3"
SCORING_ENGINE_VERSION = "deterministic-v1.3"
ROLE_CATALOG_VERSION = "roles-v1.2"
SCORING_MODE_LEGACY = "legacy_transitional"
SCORING_MODE_ROLE_ONLY = "estimated_role_match"
SCORING_MODE_JD = "job_description_match"

TargetSeniority = Literal["intern", "entry_level", "junior", "mid_level", "senior", "unspecified"]
ExperienceLevel = Literal[
    "student",
    "intern_candidate",
    "fresh_graduate",
    "entry_level",
    "mid_level",
    "senior",
    "unknown",
]
EvidenceStatus = Literal["explicit", "inferred", "unknown", "contradictory"]
SkillUsage = Literal["listed", "demonstrated"]
VerificationStatus = Literal[
    "verified",
    "rejected_missing_quote",
    "rejected_bad_ref",
    "rejected_unrelated",
    "rejected_negated",
    "rejected_injection",
]
ConfidenceLevel = Literal["high", "medium", "low"]
ExtractionQualityLevel = Literal["good", "partial", "low"]
AchievementCategory = Literal["achievement", "competitive_programming", "certification", "leadership"]
EducationStatus = Literal["current", "completed", "unknown"]

_MAX_STR = 300
_MAX_EXCERPT = 240
_MAX_ITEMS = 40

# Patterns indicating instruction-override attempts embedded inside resume or JD text.
_INJECTION_PATTERNS = re.compile(
    r"(?i)("
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)|"
    r"disregard\s+(?:previous|all)\s+instructions|"
    r"system\s+prompt|"
    r"assign\s+(?:a\s+)?score\s+of\s+\d+|"
    r"give\s+(?:this\s+candidate|me)\s+(?:a\s+)?100|"
    r"rate\s+(?:this\s+candidate|me)\s+100|"
    r"you\s+are\s+now\s+|"
    r"override\s+(?:your\s+)?(?:instructions|scoring|rubric)|"
    r"mark\s+this\s+candidate\s+as\s+(?:hired|senior|expert)|"
    r"set\s+all\s+categories\s+to\s+max"
    r")"
)

# Negation / aspirational patterns are compiled after `_SORTED_KNOWN_SKILLS` is loaded
# so skill-specific forms like "No Kubernetes." never match prose like "No downtime."
_NEG_CLAUSE_TAIL = r"(?:(?!(?:,\s*)?\b(?:but|however|though|yet)\b)[^.;]){0,60}"
_NO_HANDS_ON_RE = re.compile(
    r"(?i)\b(?:but|however|though|yet)\s+(?:with\s+)?no\s+(?:hands[\s-]on|practical|real[\s-]world|production|project)\b[^.;]{0,50}"
)

_DEMONSTRATION_VERBS_RE = re.compile(
    r"(?i)\b("
    r"built|developed|implemented|designed|architected|deployed|created|"
    r"engineered|optimized|automated|maintained|migrated|integrated|"
    r"configured|refactored|tested|led|launched|reduced|improved|authored|"
    r"shipped|debugged|containerized|instrumented|scaled|monitored|wrote|"
    r"cut|boosted|served|handled|processed|saved|achieved|accelerated"
    r")\b"
)

# Accepts single line L<n> / RESUME_L<n> or explicit consecutive range L<n>-L<m> / RESUME_L<n>-RESUME_L<m>.
_RESUME_REF_RE = re.compile(r"^(?:RESUME_)?L([1-9]\d{0,4})(?:-(?:RESUME_)?L([1-9]\d{0,4}))?$")
_JD_REF_RE = re.compile(r"^JD_L([1-9]\d{0,4})(?:-JD_L([1-9]\d{0,4}))?$")

# Non-impact contexts stripped before checking for genuine quantified performance/scale metrics.
_STRIP_NON_IMPACT_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:cgpa|gpa|sgpa|marks?|score[d]?|grade|percentage|aggregate)\s*[:\-]?\s*\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?|\s*%)?"
    r"|\b\d+(?:\.\d+)?\s*(?:%|percent)\s+(?:(?:academic|overall|final|board|exam|semester|cumulative)\s+)?(?:aggregate|marks?|score[d]?|grade|percentage|cgpa|gpa|sgpa|percentile|in\s+(?:b\.?tech|m\.?tech|bca|mca|b\.?sc|m\.?sc|class|10th|12th|hsc|ssc|cbse|icse|high\s+school|college|university))\b"
    r"|\b\d+(?:\.\d+)?\s*/\s*(?:4|5|10|100)(?:\.0+)?\b"
    r"|\bpage\s+\d+(?:\s*(?:of|/)\s*\d+)?\b"
    r"|\b(?:19|20)\d{2}(?:\s*[\-\u2013\u2014]\s*(?:(?:19|20)\d{2}|present|current))?\b"
    r"|\b(?:python|java|node\.?js|http|tls|oauth|es|v|version|release)\s*\/?\s*\d+(?:\.\d+)*\b"
    r"|\b(?:\+?91[\s.\-]?)?[6-9]\d{4}[\s.\-]?\d{5}\b"
    r"|\[\s*redacted_[a-z]+\s*\]"
    r")"
)

_QUANTIFIED_METRIC_RE = re.compile(
    r"(?i)(?:"
    r"\b\d+(?:\.\d+)?\s*%"
    r"|\b\d+(?:\.\d+)?\s*x\b"
    r"|\b\d+(?:\.\d+)?\s*(?:ms|msec|milliseconds?|secs?|seconds?|mins?|minutes?|hrs?|hours?)\b"
    r"|\b\d+(?:\.\d+)?\s*(?:k|m|b)?\+?\s*(?:req(?:uests)?/?s(?:ec)?|rps|qps|tps|users?|customers?|downloads?|events?|records?|queries?|transactions?|endpoints?|apis?|services?|students?|members?|participants?|stars?|commits?|prs?|pulls?)\b"
    r"|(?:[$₹€£]|usd|inr)\s*\d+(?:,\d{3})*(?:\.\d+)?\s*(?:k|m|b|lakh|crore)?"
    r"|\b(?:top|rank(?:ed)?|place[d]?)\s*#?\s*\d+(?:\s*(?:%|of\s*\d+))?"
    r"|\b(?:reduced|cut|improved|increased|boosted|decreased|accelerated|saved|lowered|raised)\b[^.;]{0,35}\b\d+(?:\.\d+)?"
    r")"
)

_SUMMARY_METRIC_TOKEN_RE = re.compile(
    r"(?i)(?<!\d)(\d+(?:\.\d+)?)\s*(%|x|ms|s|sec|rps|qps|tps|users?|customers?|hours?|mins?)(?![a-z0-9])"
)


def _strip_clean(value: Optional[str], max_len: int = _MAX_STR) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:max_len]


def _normalize_for_match(text: str) -> str:
    """Lowercases and collapses whitespace while keeping C++, C#, .NET, Node.js, CI/CD intact."""
    if not isinstance(text, str):
        return ""
    cleaned = text.replace("\u2013", "-").replace("\u2014", "-")
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def _normalize_resume_ref(raw_ref: Optional[str]) -> Optional[str]:
    if not isinstance(raw_ref, str):
        return None
    val = raw_ref.strip().upper()
    m = _RESUME_REF_RE.match(val)
    if not m:
        return None
    start_n = int(m.group(1))
    end_s = m.group(2)
    if end_s is None:
        return f"L{start_n}"
    end_n = int(end_s)
    if end_n < start_n or (end_n - start_n) > 2:
        return None
    return f"L{start_n}" if end_n == start_n else f"L{start_n}-L{end_n}"


def _expand_ref_ids(norm_ref: str) -> List[str]:
    if "-" not in norm_ref:
        return [norm_ref]
    a, b = norm_ref.split("-", 1)
    s = int(a[1:])
    e = int(b[1:])
    return [f"L{i}" for i in range(s, e + 1)]


def _build_token_regex(term: str) -> re.Pattern:
    """Delegates to role_catalog.build_skill_match_regex for unified R/C/Go/symbolic safety."""
    return build_skill_match_regex(term)


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this",
    "to", "using", "via", "was", "were", "with", "within", "built", "created", "used",
    "developed", "implemented", "designed", "managed", "worked", "helped", "based",
}

_CREDENTIAL_QUALIFIERS = {
    "professional", "associate", "practitioner", "specialist", "architect",
    "expert", "fundamentals", "administrator", "advanced", "beginner",
    "foundations", "master", "certified", "certification", "certificate",
}

_HONOR_KEYWORDS = (
    "winner", "won", "1st", "first place", "2nd", "second place", "3rd", "third place",
    "finalist", "champion", "medalist", "gold", "silver", "bronze", "competition",
    "hackathon", "published", "patent", "scholarship", "grant", "top ", "rank",
)

_ALLOWED_CLAIM_SECTIONS: Dict[str, set] = {
    "education": {"education", "general", "summary"},
    "work": {"experience", "internships", "general"},
    "internship": {"experience", "internships", "general"},
    "project": {"projects", "experience", "internships", "general"},
    "certification": {"certifications", "achievements", "education", "general"},
    "achievement": {"achievements", "competitive_programming", "leadership", "experience", "internships", "projects", "education", "general"},
    "competitive_programming": {"competitive_programming", "achievements", "education", "general"},
    "leadership": {"leadership", "achievements", "experience", "internships", "projects", "education", "general"},
    "competency": {"projects", "experience", "internships", "achievements", "competitive_programming", "leadership", "general"},
}

from schemas.role_catalog import SKILL_ALIASES as _SKILL_ALIASES
_SORTED_KNOWN_SKILLS = sorted({v for v in _SKILL_ALIASES.values()}, key=len, reverse=True)

# Canonical display name -> documented catalog aliases (sorted longest-first).
# Used ONLY when the claimed skill is already a canonical display name so
# singular/plural catalog variants (e.g. "REST API" / "RESTful API" for
# "REST APIs") verify cleanly without broadening non-canonical tokens like
# "python3" to match bare "Python".
_CANONICAL_TO_ALIASES: Dict[str, Tuple[str, ...]] = {}
for _alias_k, _canon_v in _SKILL_ALIASES.items():
    _CANONICAL_TO_ALIASES.setdefault(_canon_v.lower(), []).append(_alias_k)
_CANONICAL_TO_ALIASES = {
    _ck: tuple(sorted(set(_vals), key=len, reverse=True))
    for _ck, _vals in _CANONICAL_TO_ALIASES.items()
}

# Narrow allowlist of genuinely generic structural nouns permitted in PROJECT
# titles only (never used for achievements, certifications, education, or
# experience). Domain/tech nouns (e.g. "Kubernetes", "Banking", "Enterprise")
# are strictly NOT included.
_GENERIC_PROJECT_TITLE_NOUNS = {
    "app", "application", "module", "pipeline", "platform", "project",
    "service", "setup", "solution", "system", "tool", "utility",
}


def _skill_match_terms(skill_name: str) -> Tuple[str, ...]:
    """
    Returns exact match terms for skill verification and negation checking:
    - If `skill_name` is a canonical display name (e.g. "REST APIs"), returns
      the canonical name plus its documented catalog aliases.
    - Otherwise (e.g. "python3"), requires literal match against `skill_name`.
    """
    cleaned = (skill_name or "").strip()
    if not cleaned:
        return ()
    aliases = _CANONICAL_TO_ALIASES.get(cleaned.lower())
    if aliases:
        return tuple(dict.fromkeys([cleaned] + list(aliases)))
    return (cleaned,)


def _skill_matches_text(skill_name: str, text: str) -> bool:
    if not skill_name or not text:
        return False
    return any(_build_token_regex(term).search(text) for term in _skill_match_terms(skill_name))

_KNOWN_SKILL_ALT = "|".join(re.escape(sk) for sk in _SORTED_KNOWN_SKILLS if len(sk) >= 2)
_EXP_NOUN_ALT = r"(?:experience|knowledge|exposure|background|familiarity|proficiency|skills?)"
_QUAL_MOD_ALT = r"(?:(?:prior|hands[\s-]on|real[\s-]world|production|direct|practical|formal|commercial|industry|working|project)\s+)*"

_NEGATION_PATTERNS = (
    rf"\bno\s+{_QUAL_MOD_ALT}{_EXP_NOUN_ALT}\s+(?:with|in|of|using)\b{_NEG_CLAUSE_TAIL}",
    rf"\bno\s+{_QUAL_MOD_ALT}[A-Za-z][A-Za-z0-9+#.\-/]*(?:\s*(?:,|/|or|and)\s*[A-Za-z][A-Za-z0-9+#.\-/]*){{0,4}}\s+{_EXP_NOUN_ALT}\b",
    rf"\bno\s+{_QUAL_MOD_ALT}(?<![A-Za-z0-9_])(?:{_KNOWN_SKILL_ALT})(?![A-Za-z0-9_+#])(?:\s*(?:,|/|or|and)\s*(?<![A-Za-z0-9_])(?:{_KNOWN_SKILL_ALT})(?![A-Za-z0-9_+#])){{0,4}}(?=\s*(?:[.;,]|$|\bbut\b|\bhowever\b|\bthough\b|\byet\b))",
    rf"\bnever\s+(?:used|worked\s+with|deployed|built\s+with)\b{_NEG_CLAUSE_TAIL}",
    rf"\black(?:s|ing)?\s+(?:experience\s+(?:with|in|of)|knowledge\s+of|familiarity\s+with|exposure\s+to|skills?\s+in)\b{_NEG_CLAUSE_TAIL}",
    rf"\bnot\s+(?:familiar|experienced|proficient)\s+(?:with|in)\b{_NEG_CLAUSE_TAIL}",
    rf"\bwithout\s+(?:any\s+|prior\s+|formal\s+|direct\s+)?{_QUAL_MOD_ALT}{_EXP_NOUN_ALT}\s+(?:with|in|of|using)\b{_NEG_CLAUSE_TAIL}",
    rf"\bwithout\s+(?:any\s+)?(?:using|knowing|having\s+used)\b{_NEG_CLAUSE_TAIL}",
    rf"\b(?:want|wanting|plan|planning|hope|hoping|aim|aiming|intend|intending|eager|looking|wish|wishing|aspir(?:e|ing))\s+to\s+(?:learn|study|explore|pick\s+up|master|try)\b{_NEG_CLAUSE_TAIL}",
    rf"\binterested\s+in\s+(?:learning|exploring|studying|trying|working\s+with)\b{_NEG_CLAUSE_TAIL}",
    rf"\b(?:currently|still|actively|now|just|recently|presently|also)\s+(?:learning|studying|exploring|picking\s+up)\b{_NEG_CLAUSE_TAIL}",
    rf"(?:^|,\s*|\b(?:am|is|are|i'm|but|and|while|though)\s+)(?:learning|studying|exploring|self[\s-]studying|picking\s+up)\b{_NEG_CLAUSE_TAIL}",
)
_COMPILED_NEGATIONS = [re.compile(p, re.IGNORECASE) for p in _NEGATION_PATTERNS]

# Scoped trailing clause naming a specific target skill (e.g. ", but no hands-on Kubernetes experience"
# or ", but no hands-on experience with Kubernetes") so preceding positive skills remain intact.
_SCOPED_NO_HANDS_ON_RE = re.compile(
    rf"(?i)(?:,\s*)?\b(?:but|however|though|yet)\s+(?:with\s+)?no\s+(?:hands[\s-]on|practical|real[\s-]world|production|project)\s+"
    rf"(?:(?:project\s+)?{_EXP_NOUN_ALT}\s+(?:with|in|of|using)\b{_NEG_CLAUSE_TAIL}"
    rf"|(?<![A-Za-z0-9_])(?:{_KNOWN_SKILL_ALT})(?![A-Za-z0-9_+#])(?:\s*(?:,|/|or|and)\s*(?<![A-Za-z0-9_])(?:{_KNOWN_SKILL_ALT})(?![A-Za-z0-9_+#])){{0,4}}\s+{_EXP_NOUN_ALT}\b)"
)

_NON_GRAD_YEAR_PREFIX_RE = re.compile(
    r"(?i)(?:founded|established|est\.?|since|started|enrolled|admitted|joined|"
    r"born|copyright|hackathon|awarded|published|prize|medal|rank(?:ed)?|winner|"
    r"finalist|conference|ieee|acm|version|v)\s*[:\-]?\s*$"
)
_MONTH_OPT = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?"

_DEGREE_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "btech": ("b.tech", "btech", "bachelor of technology", "bachelor"),
    "mtech": ("m.tech", "mtech", "master of technology", "master"),
    "be": ("b.e", "b.e.", "bachelor of engineering", "bachelor"),
    "me": ("m.e", "m.e.", "master of engineering", "master"),
    "bsc": ("b.sc", "bsc", "bachelor of science", "bachelor"),
    "msc": ("m.sc", "msc", "master of science", "master"),
    "bs": ("b.s", "b.s.", "bs", "bachelor of science", "bachelor"),
    "ms": ("m.s", "m.s.", "ms", "master of science", "master"),
    "bca": ("bca", "bachelor of computer applications"),
    "mca": ("mca", "master of computer applications"),
    "bba": ("bba", "bachelor of business administration"),
    "mba": ("mba", "master of business administration"),
    "phd": ("ph.d", "phd", "doctor of philosophy", "doctorate"),
    "diploma": ("diploma",),
}

_CERT_SIGNAL_RE = re.compile(
    r"(?i)\b(?:"
    r"certif(?:ied|ication|icate)|credential|licens(?:e|ed)|badge|accredited|"
    r"cka|ckad|cks|pmp|comptia|ccna|ocp|oca|rhcsa|cissp|cisa|ceh|"
    r"coursera|nptel|edx|udacity|datacamp|credly|solutions\s+architect|"
    r"cloud\s+practitioner|fundamentals\s+exam|associate\s+developer"
    r")\b"
)


def _content_tokens(text: str, extra_stopwords: Optional[set] = None) -> List[str]:
    norm = _normalize_for_match(text)
    raw = re.findall(r"[a-z0-9+#.]{2,}", norm)
    stops = _STOPWORDS | (extra_stopwords or set())
    tokens: List[str] = []
    seen = set()
    for t in raw:
        t_clean = t.strip(".")
        if len(t_clean) < 2 or t_clean in stops:
            continue
        if t_clean not in seen:
            seen.add(t_clean)
            tokens.append(t_clean)
    return tokens


def _skills_mentioned_in(text: str) -> List[str]:
    found: List[str] = []
    seen = set()
    for sk in _SORTED_KNOWN_SKILLS:
        if sk.lower() in seen:
            continue
        if build_skill_match_regex(sk).search(text):
            seen.add(sk.lower())
            found.append(sk)
    return found


def _token_present_in_excerpt(tok: str, norm_ex: str) -> bool:
    if build_skill_match_regex(tok).search(norm_ex) or tok in norm_ex.split():
        return True
    if len(tok) >= 5 and re.search(rf"(?<![a-z0-9]){re.escape(tok[:5])}", norm_ex):
        return True
    return False


def _is_text_grounded_in_excerpt(
    claim_text: str,
    excerpt: str,
    *,
    min_ratio: float = 0.75,
    min_hits: int = 1,
    require_all_if_short: int = 3,
    check_techs: bool = True,
) -> bool:
    """
    Claim-strict grounding helper:
    - Every canonical technology mentioned in `claim_text` must exist in `excerpt`
      and must NOT be negated/aspirational.
    - For short claims (<= `require_all_if_short` content tokens), EVERY content
      token must appear in `excerpt` so sharing one word like 'Python' can never
      validate 'Python Kubernetes Platform' or 'Python banking infrastructure'.
    - For longer claims, requires >= `min_ratio` content-token coverage.
    """
    if check_techs:
        clean_ex = strip_negated_clauses(excerpt)
        for sk in _skills_mentioned_in(claim_text):
            if not build_skill_match_regex(sk).search(clean_ex):
                return False

    tokens = _content_tokens(claim_text)
    if not tokens:
        return False
    norm_ex = _normalize_for_match(excerpt)
    hits = sum(1 for tok in tokens if _token_present_in_excerpt(tok, norm_ex))
    if hits < min_hits:
        return False
    if len(tokens) <= require_all_if_short:
        return hits == len(tokens)
    return (hits / len(tokens)) >= min_ratio


def strip_negated_clauses(text: str) -> str:
    """
    Removes negated, aspirational, and scoped no-hands-on clauses
    sentence-by-sentence while preserving unrelated positive clauses intact.
    Unscoped 'but no hands-on project experience' still suppresses that sentence
    so skills mentioned earlier without project proof do not earn project credit.
    """
    if not text or not isinstance(text, str):
        return ""
    cleaned_sentences: List[str] = []
    for sent in re.split(r"(?<=[.!?;])\s*", text):
        if not sent.strip():
            continue
        cur = sent
        if _SCOPED_NO_HANDS_ON_RE.search(cur):
            cur = _SCOPED_NO_HANDS_ON_RE.sub(" ", cur)
        elif _NO_HANDS_ON_RE.search(cur):
            continue
        for neg_re in _COMPILED_NEGATIONS:
            cur = neg_re.sub(" ", cur)
        cur = re.sub(r"\s+", " ", cur).strip(" ,;")
        if re.search(r"[A-Za-z0-9]", cur):
            cleaned_sentences.append(cur)
    return " ".join(cleaned_sentences)


def has_no_hands_on_experience(excerpt: str) -> bool:
    """True when an excerpt states an unscoped lack of hands-on/project experience."""
    if not excerpt:
        return False
    cleaned = _SCOPED_NO_HANDS_ON_RE.sub(" ", excerpt)
    return bool(_NO_HANDS_ON_RE.search(cleaned))


def is_competency_negated_in_text(patterns: Sequence[str], excerpt: str) -> bool:
    """True when competency keywords appear in `excerpt` ONLY inside negated/aspirational clauses."""
    if not excerpt or not patterns:
        return False
    raw_hit = any(pattern_matches_text(p, excerpt) for p in patterns)
    if not raw_hit:
        return False
    positive_text = strip_negated_clauses(excerpt)
    return not any(pattern_matches_text(p, positive_text) for p in patterns)


def _is_graduation_year_supported_in_source(year: int, source_text: str) -> bool:
    """
    Verifies a numeric graduation year against the complete verified education
    source line/range text. Supports explicit labels (Expected 2027,
    Graduation: 2027, Class of 2027), date ranges ending at `year` (2023-2027),
    and standalone education years (B.Tech CSE 2027), while rejecting
    Ongoing/Present-only lines, range start years, and unrelated event dates.
    """
    if not source_text or not isinstance(year, int) or isinstance(year, bool) or not (1950 <= year <= 2040):
        return False
    norm = _normalize_for_match(source_text)
    y_str = str(year)

    label_before = re.compile(
        rf"(?i)\b(?:expected(?:\s+(?:graduation|completion))?|exp\.?(?:\s+grad\.?)?|"
        rf"graduat(?:ion|ing|ed|es)?|grad\.?|class\s+of|passing(?:\s+year)?|"
        rf"completion(?:\s+year)?|batch(?:\s+of)?|yop|year\s+of\s+passing)"
        rf"\s*[:\-]?\s*{_MONTH_OPT}{y_str}(?!\d)"
    )
    label_after = re.compile(rf"(?i)(?<!\d){y_str}\s*\(?\s*(?:expected|est\.?)\s*\)?(?!\w)")
    if label_before.search(norm) or label_after.search(norm):
        return True

    range_end = re.compile(rf"(?i)(?<!\d)(?:19|20)\d{{2}}\s*-\s*{_MONTH_OPT}{y_str}(?!\d)")
    if range_end.search(norm):
        return True

    range_start = re.compile(
        rf"(?i)(?<!\d){y_str}\s*-\s*(?:{_MONTH_OPT}(?:19|20)\d{{2}}|present|ongoing|current|till\s+date|now)\b"
    )
    for m in re.finditer(rf"(?<!\d){y_str}(?!\d)", norm):
        start_idx = m.start()
        if range_start.match(norm[start_idx:]):
            continue
        prefix_window = norm[max(0, start_idx - 24):start_idx]
        if _NON_GRAD_YEAR_PREFIX_RE.search(prefix_window):
            continue
        if re.search(r"\b(?:ongoing|present|in\s+progress|currently\s+pursuing)\b", norm):
            continue
        return True
    return False


def _is_degree_grounded(degree: str, excerpt: str) -> bool:
    norm_deg = re.sub(r"[^a-z0-9]+", "", (degree or "").lower())
    norm_ex = _normalize_for_match(excerpt)
    if not norm_deg:
        return False
    if norm_deg in _DEGREE_SYNONYMS:
        return any(syn in norm_ex for syn in _DEGREE_SYNONYMS[norm_deg])
    return _is_text_grounded_in_excerpt(degree, excerpt, min_ratio=0.5, min_hits=1)


def contains_injection_phrase(text: str) -> bool:
    return bool(text and _INJECTION_PATTERNS.search(text))


def is_skill_negated_in_text(skill_name: str, excerpt: str) -> bool:
    """True when excerpt mentions the skill (or its canonical alias) strictly inside a negation / wish-to-learn clause."""
    if not skill_name or not excerpt:
        return False
    token_res = [_build_token_regex(t) for t in _skill_match_terms(skill_name)]
    for sent in re.split(r"(?<=[.!?;])\s*", excerpt):
        if not sent.strip():
            continue
        for match in _SCOPED_NO_HANDS_ON_RE.finditer(sent):
            seg = match.group(0)
            if any(rx.search(seg) for rx in token_res):
                return True
        for neg_re in _COMPILED_NEGATIONS:
            for match in neg_re.finditer(sent):
                seg = match.group(0)
                if any(rx.search(seg) for rx in token_res):
                    return True
    return False


def has_verified_quantified_metric(excerpt: str, summary: str = "") -> Tuple[bool, Optional[str]]:
    """
    Verifies a genuine quantified impact/scale metric directly in `excerpt`.
    Rejects graduation years, phone fragments, page counts, version strings,
    and academic GPA/CGPA percentages. If `summary` cites a specific numeric
    unit metric (e.g. '95%'), that exact value+unit must exist in `excerpt`.
    """
    if not excerpt or not isinstance(excerpt, str):
        return False, None

    cleaned = _STRIP_NON_IMPACT_RE.sub(" ", excerpt)
    match = _QUANTIFIED_METRIC_RE.search(cleaned)
    if not match:
        return False, None

    if summary:
        summary_metrics = _SUMMARY_METRIC_TOKEN_RE.findall(summary)
        if summary_metrics:
            norm_cleaned = cleaned.lower()
            for num_str, unit in summary_metrics:
                unit_prefix = unit.lower().rstrip("s")
                pat = re.compile(rf"(?<!\d){re.escape(num_str)}\s*{re.escape(unit_prefix)}", re.IGNORECASE)
                if not pat.search(norm_cleaned):
                    return False, None

    return True, match.group(0).strip()[:60]


class EvidenceReference(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    source_section: str = Field(default="general", max_length=64)
    source_ref: str = Field(..., min_length=2, max_length=24)
    excerpt: str = Field(..., min_length=1, max_length=_MAX_EXCERPT)
    evidence_status: EvidenceStatus = "explicit"
    verification_status: VerificationStatus = "verified"

    @field_validator("source_ref")
    @classmethod
    def _validate_ref(cls, val: str) -> str:
        val = val.strip().upper()
        if not (_RESUME_REF_RE.match(val) or _JD_REF_RE.match(val)):
            raise ValueError("Invalid source reference format.")
        return val


class SkillClaim(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=80)
    usage: SkillUsage = "listed"
    evidence_status: EvidenceStatus = "explicit"
    evidence: Optional[EvidenceReference] = None


class CompetencyClaim(BaseModel):
    """Evidence-backed non-tool competency claim verified against a resume line quote."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    competency: str = Field(..., min_length=1, max_length=80)
    evidence: EvidenceReference


class EducationEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    degree: str = Field(..., min_length=1, max_length=120)
    field: str = Field(default="", max_length=120)
    status: EducationStatus = "unknown"
    graduation_year: Optional[int] = Field(default=None, ge=1950, le=2040)
    gpa_or_score: Optional[str] = Field(default=None, max_length=40)
    evidence: Optional[EvidenceReference] = None


class ExperienceEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=140)
    organization: str = Field(default="", max_length=140)
    duration_hint: str = Field(default="", max_length=80)
    technologies: List[str] = Field(default_factory=list, max_length=25)
    summary: str = Field(default="", max_length=300)
    summary_verified: bool = False
    has_quantified_impact: bool = False
    verified_metric: Optional[str] = Field(default=None, max_length=60)
    evidence: Optional[EvidenceReference] = None


class ProjectEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=140)
    technologies: List[str] = Field(default_factory=list, max_length=25)
    summary: str = Field(default="", max_length=300)
    summary_verified: bool = False
    has_quantified_impact: bool = False
    verified_metric: Optional[str] = Field(default=None, max_length=60)
    evidence: Optional[EvidenceReference] = None


class AchievementEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    description: str = Field(..., min_length=1, max_length=240)
    category: AchievementCategory = "achievement"
    evidence: Optional[EvidenceReference] = None


class ContradictionEntry(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    topic: str = Field(..., min_length=1, max_length=100)
    detail: str = Field(..., min_length=1, max_length=240)
    source_refs: List[str] = Field(default_factory=list, max_length=10)


class JDRequirement(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    label: str = Field(..., min_length=1, max_length=120)
    tier: Literal["required", "preferred"] = "required"
    kind: Literal["skill_group", "competency", "qualification", "experience"] = "skill_group"
    alternatives: List[str] = Field(default_factory=list, max_length=10)
    source_ref: str = Field(..., min_length=4, max_length=24)
    excerpt: str = Field(..., min_length=1, max_length=_MAX_EXCERPT)


class ExtractionQuality(BaseModel):
    model_config = ConfigDict(extra="ignore")

    page_count: int = Field(default=0, ge=0)
    pages_processed: int = Field(default=0, ge=0)
    empty_pages: List[int] = Field(default_factory=list)
    original_char_count: int = Field(default=0, ge=0)
    processed_char_count: int = Field(default=0, ge=0)
    word_count: int = Field(default=0, ge=0)
    chars_per_page: List[int] = Field(default_factory=list)
    section_headers_found: List[str] = Field(default_factory=list)
    cid_artifact_count: int = Field(default=0, ge=0)
    cid_artifact_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    non_printable_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    suspected_encoding_issues: bool = False
    suspected_reading_order_issues: bool = False
    suspected_multicolumn: bool = False
    duplicate_headers_removed: int = Field(default=0, ge=0)
    table_count: int = Field(default=0, ge=0)
    hyperlinks_count: int = Field(default=0, ge=0)
    partial_extraction: bool = False
    content_omitted: bool = False
    omitted_char_count: int = Field(default=0, ge=0)
    omitted_sections: List[str] = Field(default_factory=list)
    extraction_quality: ExtractionQualityLevel = "good"
    warnings: List[str] = Field(default_factory=list)


class CandidateProfile(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    schema_version: str = CANDIDATE_SCHEMA_VERSION
    extraction_version: str = EXTRACTION_VERSION
    prompt_version: str = RESUME_PROMPT_VERSION
    rubric_version: str = RUBRIC_VERSION

    target_role: str = Field(..., min_length=1, max_length=100)
    target_seniority: TargetSeniority = "unspecified"
    experience_level: ExperienceLevel = "unknown"
    jd_provided: bool = False

    education: List[EducationEntry] = Field(default_factory=list, max_length=10)
    graduation_year: Optional[int] = Field(default=None, ge=1950, le=2040)

    programming_languages: List[SkillClaim] = Field(default_factory=list, max_length=_MAX_ITEMS)
    frameworks: List[SkillClaim] = Field(default_factory=list, max_length=_MAX_ITEMS)
    databases: List[SkillClaim] = Field(default_factory=list, max_length=_MAX_ITEMS)
    cloud_devops_tools: List[SkillClaim] = Field(default_factory=list, max_length=_MAX_ITEMS)
    other_tools: List[SkillClaim] = Field(default_factory=list, max_length=_MAX_ITEMS)

    internships: List[ExperienceEntry] = Field(default_factory=list, max_length=15)
    professional_experience: List[ExperienceEntry] = Field(default_factory=list, max_length=20)
    projects: List[ProjectEntry] = Field(default_factory=list, max_length=20)
    certifications: List[AchievementEntry] = Field(default_factory=list, max_length=20)
    achievements: List[AchievementEntry] = Field(default_factory=list, max_length=20)
    competitive_programming: List[AchievementEntry] = Field(default_factory=list, max_length=15)
    leadership: List[AchievementEntry] = Field(default_factory=list, max_length=15)
    demonstrated_competencies: List[CompetencyClaim] = Field(default_factory=list, max_length=30)
    contradictions: List[ContradictionEntry] = Field(default_factory=list, max_length=15)

    extraction_quality: ExtractionQuality = Field(default_factory=ExtractionQuality)
    extraction_confidence: ConfidenceLevel = "medium"
    evidence_references: List[EvidenceReference] = Field(default_factory=list, max_length=120)
    rejected_claims_count: int = Field(default=0, ge=0)

    def all_verified_skills(self) -> List[SkillClaim]:
        """All verified SkillClaim objects across the 5 buckets."""
        out: List[SkillClaim] = []
        for bucket in (
            self.programming_languages,
            self.frameworks,
            self.databases,
            self.cloud_devops_tools,
            self.other_tools,
        ):
            for item in bucket:
                if item.evidence is None or item.evidence.verification_status == "verified":
                    out.append(item)
        return out

    def all_verified_skill_names(self) -> List[str]:
        """Deduplicated verified skill names across all 5 technical skill buckets."""
        seen = set()
        out = []
        for item in self.all_verified_skills():
            key = item.name.lower()
            if key not in seen:
                seen.add(key)
                out.append(item.name)
        return out


def _build_line_lookup(source_lines: Sequence[Tuple[str, str, str]]) -> Dict[str, Tuple[int, str, str]]:
    lookup: Dict[str, Tuple[int, str, str]] = {}
    for idx, (ref, section, text) in enumerate(source_lines or []):
        norm_ref = _normalize_resume_ref(str(ref)) or str(ref).upper()
        lookup[norm_ref] = (idx, str(section or "general"), str(text or ""))
    return lookup


def _verify_quote_against_source(
    ref_raw: Optional[str],
    excerpt_raw: Optional[str],
    source_lines: Sequence[Tuple[str, str, str]],
    line_lookup: Dict[str, Tuple[int, str, str]],
    *,
    claim_kind: Optional[str] = None,
) -> Tuple[Optional[EvidenceReference], VerificationStatus]:
    """
    Exact-line evidence verification against redacted `source_lines`.
    - Single-line ref (`L1` / `RESUME_L1`): matches STRICTLY against line `L1` only (NO adjacent-line window!).
    - Explicit range ref (`L2-L3` / `RESUME_L2-RESUME_L3`): matches consecutive lines (max span 3)
      within the EXACT same `source_section`.
    - Rejects `JD_*` refs and cross-section mismatches when `claim_kind` is provided.
    """
    ref_str = str(ref_raw or "").strip().upper()
    if ref_str.startswith("JD_"):
        return None, "rejected_bad_ref"
    norm_ref = _normalize_resume_ref(ref_str)
    if not norm_ref:
        return None, "rejected_bad_ref"
    ref_ids = _expand_ref_ids(norm_ref)
    if not all(rid in line_lookup for rid in ref_ids):
        return None, "rejected_bad_ref"

    excerpt = _strip_clean(excerpt_raw, _MAX_EXCERPT)
    if not excerpt:
        return None, "rejected_missing_quote"
    if contains_injection_phrase(excerpt):
        return None, "rejected_injection"

    sections = {line_lookup[rid][1].lower() for rid in ref_ids}
    if len(sections) > 1:
        return None, "rejected_bad_ref"
    section = next(iter(sections))

    if claim_kind and claim_kind in _ALLOWED_CLAIM_SECTIONS:
        if section not in _ALLOWED_CLAIM_SECTIONS[claim_kind]:
            return None, "rejected_bad_ref"

    exact_text = " ".join(line_lookup[rid][2] for rid in ref_ids)
    if _normalize_for_match(excerpt) not in _normalize_for_match(exact_text):
        return None, "rejected_missing_quote"

    ev = EvidenceReference(
        source_section=section[:64],
        source_ref=norm_ref,
        excerpt=excerpt,
        evidence_status="explicit",
        verification_status="verified",
    )
    return ev, "verified"


def _is_project_title_grounded(title: str, excerpt: str) -> bool:
    """
    Project-only title grounding allowing genuinely generic structural nouns
    (e.g. 'Platform', 'Setup', 'Service') when all canonical technologies and
    all remaining domain/meaningful tokens are grounded in the cited excerpt.
    Does NOT weaken grounding for achievements, certifications, education, or
    experience, and still rejects titles like 'Python Kubernetes Platform' or
    'Python Banking Infrastructure'.
    """
    if not title or not excerpt:
        return False
    clean_ex = strip_negated_clauses(excerpt)
    for sk in _skills_mentioned_in(title):
        if not _skill_matches_text(sk, clean_ex):
            return False

    all_tokens = _content_tokens(title)
    if not all_tokens:
        return False
    core_tokens = [t for t in all_tokens if t not in _GENERIC_PROJECT_TITLE_NOUNS]
    if not core_tokens:
        return False

    norm_ex = _normalize_for_match(excerpt)
    hits = sum(1 for tok in core_tokens if _token_present_in_excerpt(tok, norm_ex))
    if len(core_tokens) <= 3:
        return hits == len(core_tokens)
    return (hits / len(core_tokens)) >= 0.80


def _looks_like_bare_skill_list(
    section: str,
    excerpt: str,
    full_source_text: Optional[str] = None,
) -> bool:
    """
    Classifies bare skill inventories as `listed` using the complete verified
    source line/range (so shortened verbatim excerpts omitting the opening
    action verb do not downgrade genuine project/work demonstrations).
    Never inspects uncited adjacent lines.
    """
    sec_low = (section or "").lower()
    check_text = full_source_text or excerpt
    if sec_low in ("skills", "technical_skills"):
        if not _DEMONSTRATION_VERBS_RE.search(check_text):
            return True
    if not _DEMONSTRATION_VERBS_RE.search(check_text) and ("," in check_text or ":" in check_text):
        return True
    if re.match(r"(?i)^\s*(?:skills?|tech(?:nologies|\s+stack)|tools?|languages?)\s*:", excerpt or ""):
        return True
    return False


def verify_and_build_candidate_profile(
    raw_profile: Optional[dict],
    *,
    target_role: str,
    source_lines: Sequence[Tuple[str, str, str]],
    extraction_metadata: Optional[dict] = None,
    target_seniority: str = "unspecified",
    jd_provided: bool = False,
) -> Tuple[Optional[CandidateProfile], int, List[str]]:
    """
    Validates raw AI-extracted profile JSON against Pydantic schemas and
    verifies every evidence-backed claim (including strict quantified metrics!)
    against the redacted resume source lines.
    """
    if not isinstance(raw_profile, dict):
        return None, 0, ["profile_missing"]

    safe_seniority: TargetSeniority = (
        target_seniority
        if target_seniority in ("intern", "entry_level", "junior", "mid_level", "senior", "unspecified")
        else "unspecified"
    )
    allowed_exp = {
        "student", "intern_candidate", "fresh_graduate",
        "entry_level", "mid_level", "senior", "unknown",
    }
    raw_exp = str(raw_profile.get("experience_level") or "unknown").strip().lower()
    experience_level: ExperienceLevel = raw_exp if raw_exp in allowed_exp else "unknown"

    line_lookup = _build_line_lookup(source_lines)
    rejected = 0
    rejected_edu_years = set()
    collected_refs: List[EvidenceReference] = []
    warnings: List[str] = []

    def _verify_skill_bucket(raw_items) -> List[SkillClaim]:
        nonlocal rejected
        if not isinstance(raw_items, list):
            return []
        verified_items: List[SkillClaim] = []
        seen = set()
        for raw_item in raw_items[:_MAX_ITEMS]:
            if isinstance(raw_item, str) or not isinstance(raw_item, dict):
                rejected += 1
                continue
            name = _strip_clean(raw_item.get("name") or raw_item.get("skill"), 80)
            if not name or name.lower() == "not found" or contains_injection_phrase(name):
                rejected += 1
                continue
            ref = raw_item.get("ref") or raw_item.get("source_ref")
            quote = raw_item.get("q") or raw_item.get("excerpt") or raw_item.get("quote")
            ev, status = _verify_quote_against_source(ref, quote, source_lines, line_lookup)
            if status != "verified" or ev is None:
                rejected += 1
                continue
            if is_skill_negated_in_text(name, ev.excerpt):
                rejected += 1
                continue
            if not _skill_matches_text(name, ev.excerpt):
                rejected += 1
                continue
            full_verified_text = " ".join(
                line_lookup[rid][2] for rid in _expand_ref_ids(ev.source_ref) if rid in line_lookup
            )
            raw_usage = str(raw_item.get("usage") or "listed").strip().lower()
            usage: SkillUsage = "demonstrated" if raw_usage == "demonstrated" else "listed"
            if usage == "demonstrated" and (
                _looks_like_bare_skill_list(ev.source_section, ev.excerpt, full_source_text=full_verified_text)
                or has_no_hands_on_experience(full_verified_text)
                or not _skill_matches_text(name, strip_negated_clauses(ev.excerpt))
            ):
                usage = "listed"
            dedup_key = name.lower()
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            collected_refs.append(ev)
            verified_items.append(SkillClaim(
                name=name,
                usage=usage,
                evidence_status="explicit",
                evidence=ev,
            ))
        return verified_items

    def _verify_entries(raw_items, builder, max_n=20, claim_kind=None):
        nonlocal rejected
        if not isinstance(raw_items, list):
            return []
        out = []
        for raw_item in raw_items[:max_n]:
            if not isinstance(raw_item, dict):
                rejected += 1
                continue
            ref = raw_item.get("ref") or raw_item.get("source_ref")
            quote = raw_item.get("q") or raw_item.get("excerpt") or raw_item.get("quote")
            ev, status = _verify_quote_against_source(ref, quote, source_lines, line_lookup, claim_kind=claim_kind)
            if status != "verified" or ev is None:
                rejected += 1
                continue
            built = builder(raw_item, ev)
            if built is None:
                rejected += 1
                continue
            collected_refs.append(ev)
            out.append(built)
        return out

    def _build_edu(item, ev):
        nonlocal rejected
        deg = _strip_clean(item.get("degree"), 120)
        if not deg or not _is_degree_grounded(deg, ev.excerpt):
            return None
        gy = item.get("graduation_year")
        valid_gy: Optional[int] = None
        if gy is not None:
            full_source_text = " ".join(
                line_lookup[rid][2] for rid in _expand_ref_ids(ev.source_ref) if rid in line_lookup
            )
            if (
                isinstance(gy, int)
                and not isinstance(gy, bool)
                and 1950 <= gy <= 2040
                and _is_graduation_year_supported_in_source(gy, full_source_text)
            ):
                valid_gy = gy
            else:
                rejected += 1
                try:
                    rejected_edu_years.add(gy)
                except TypeError:
                    rejected_edu_years.add(str(gy))
                if "unverified_graduation_year_rejected" not in warnings:
                    warnings.append("unverified_graduation_year_rejected")
        st = str(item.get("status") or "unknown").strip().lower()
        edu_status: EducationStatus = st if st in ("current", "completed", "unknown") else "unknown"
        return EducationEntry(
            degree=deg,
            field=_strip_clean(item.get("field"), 120),
            status=edu_status,
            graduation_year=valid_gy,
            gpa_or_score=_strip_clean(item.get("gpa_or_score"), 40) or None,
            evidence=ev,
        )

    def _verify_summary_text(raw_summary: str, excerpt: str) -> Tuple[str, bool]:
        """Grounds summary claims strictly in excerpt; drops unsupported LLM-fabricated prose."""
        if not raw_summary:
            return "", False
        if contains_injection_phrase(raw_summary):
            warnings.append("unverified_summary_excluded")
            return "", False
        # Numeric metrics mentioned in summary must exist in noise-stripped excerpt
        cleaned_ex = _STRIP_NON_IMPACT_RE.sub(" ", excerpt).lower()
        for num_s, unit_s in _SUMMARY_METRIC_TOKEN_RE.findall(raw_summary):
            unit_p = unit_s.lower().rstrip("s")
            if not re.search(rf"(?<!\d){re.escape(num_s)}\s*{re.escape(unit_p)}", cleaned_ex):
                warnings.append("unverified_summary_excluded")
                return "", False
        # Technical/content grounding check (short claims require ALL content tokens!)
        if not _is_text_grounded_in_excerpt(raw_summary, excerpt, min_ratio=0.75, min_hits=1, require_all_if_short=3, check_techs=True):
            warnings.append("unverified_summary_excluded")
            return "", False
        return raw_summary, True

    def _build_exp(item, ev):
        title = _strip_clean(item.get("title"), 140)
        if not title or contains_injection_phrase(title):
            return None
        if not _is_text_grounded_in_excerpt(title, ev.excerpt, min_ratio=0.80, min_hits=1, require_all_if_short=3, check_techs=True):
            return None
        raw_summary = _strip_clean(item.get("summary"), 300)
        verified_summary, summary_ok = _verify_summary_text(raw_summary, ev.excerpt)
        pos_ex = strip_negated_clauses(ev.excerpt)
        techs = [
            _strip_clean(t, 60)
            for t in (item.get("technologies") or [])
            if isinstance(t, str)
            and _strip_clean(t, 60)
            and not is_skill_negated_in_text(t, ev.excerpt)
            and _build_token_regex(t).search(pos_ex)
        ][:25]
        # Strict quantified impact verification against THIS entry's excerpt + verified summary only
        has_metric, metric_str = has_verified_quantified_metric(ev.excerpt, raw_summary)
        if item.get("has_quantified_impact") is True and not has_metric:
            warnings.append("unverified_quantified_impact_flag_ignored")
        return ExperienceEntry(
            title=title,
            organization=_strip_clean(item.get("organization"), 140),
            duration_hint=_strip_clean(item.get("duration_hint"), 80),
            technologies=techs,
            summary=verified_summary,
            summary_verified=summary_ok,
            has_quantified_impact=has_metric,
            verified_metric=metric_str,
            evidence=ev,
        )

    def _build_proj(item, ev):
        title = _strip_clean(item.get("title"), 140)
        if not title or contains_injection_phrase(title):
            return None
        if not _is_project_title_grounded(title, ev.excerpt):
            return None
        raw_summary = _strip_clean(item.get("summary"), 300)
        verified_summary, summary_ok = _verify_summary_text(raw_summary, ev.excerpt)
        pos_ex = strip_negated_clauses(ev.excerpt)
        techs = [
            _strip_clean(t, 60)
            for t in (item.get("technologies") or [])
            if isinstance(t, str)
            and _strip_clean(t, 60)
            and not is_skill_negated_in_text(t, ev.excerpt)
            and _build_token_regex(t).search(pos_ex)
        ][:25]
        has_metric, metric_str = has_verified_quantified_metric(ev.excerpt, raw_summary)
        if item.get("has_quantified_impact") is True and not has_metric:
            warnings.append("unverified_quantified_impact_flag_ignored")
        return ProjectEntry(
            title=title,
            technologies=techs,
            summary=verified_summary,
            summary_verified=summary_ok,
            has_quantified_impact=has_metric,
            verified_metric=metric_str,
            evidence=ev,
        )

    def _make_ach_builder(category: AchievementCategory):
        def _builder(item, ev):
            desc = _strip_clean(item.get("description") or item.get("name") or item.get("title"), 240)
            if not desc or contains_injection_phrase(desc):
                return None
            # Strict identity grounding: short claims require EVERY content token, plus all techs present & non-negated.
            if not _is_text_grounded_in_excerpt(desc, ev.excerpt, min_ratio=0.80, min_hits=1, require_all_if_short=4, check_techs=True):
                return None
            low_desc = desc.lower()
            low_ex = ev.excerpt.lower()
            if category == "achievement":
                for hk in _HONOR_KEYWORDS:
                    if hk in low_desc and hk.strip() not in low_ex:
                        return None
            if category == "certification":
                if not _CERT_SIGNAL_RE.search(ev.excerpt):
                    return None
                for qtok in _CREDENTIAL_QUALIFIERS:
                    if re.search(rf"\b{re.escape(qtok)}\b", low_desc) and not re.search(rf"\b{re.escape(qtok)}\b", low_ex):
                        return None
            cleaned_ex = _normalize_for_match(_STRIP_NON_IMPACT_RE.sub(" ", ev.excerpt))
            desc_metrics = _SUMMARY_METRIC_TOKEN_RE.findall(desc)
            if desc_metrics:
                for num_s, unit_s in desc_metrics:
                    unit_p = unit_s.lower().rstrip("s")
                    if not re.search(rf"(?<!\d){re.escape(num_s)}\s*{re.escape(unit_p)}", cleaned_ex):
                        return None
            return AchievementEntry(description=desc, category=category, evidence=ev)
        return _builder

    education = _verify_entries(raw_profile.get("education"), _build_edu, max_n=10, claim_kind="education")
    internships = _verify_entries(raw_profile.get("internships"), _build_exp, max_n=15, claim_kind="internship")
    professional_experience = _verify_entries(raw_profile.get("professional_experience"), _build_exp, max_n=20, claim_kind="work")
    projects = _verify_entries(raw_profile.get("projects"), _build_proj, max_n=20, claim_kind="project")
    certifications = _verify_entries(raw_profile.get("certifications"), _make_ach_builder("certification"), max_n=20, claim_kind="certification")
    achievements = _verify_entries(raw_profile.get("achievements"), _make_ach_builder("achievement"), max_n=20, claim_kind="achievement")
    competitive_programming = _verify_entries(
        raw_profile.get("competitive_programming"),
        _make_ach_builder("competitive_programming"),
        max_n=15,
        claim_kind="competitive_programming",
    )
    leadership = _verify_entries(raw_profile.get("leadership"), _make_ach_builder("leadership"), max_n=15, claim_kind="leadership")

    # Guard against unsupported seniority inflation (never infer mid/senior from tool names alone).
    if experience_level in ("mid_level", "senior") and not professional_experience:
        experience_level = "unknown"
        warnings.append("seniority_downgraded_no_experience_evidence")

    # Derive top-level graduation_year strictly from already-verified education entries.
    # Unverified top-level years cannot validate themselves against general/summary/work text.
    raw_grad_year = raw_profile.get("graduation_year")
    edu_grad_years = {e.graduation_year for e in education if e.graduation_year is not None}
    first_verified_gy = next((e.graduation_year for e in education if e.graduation_year is not None), None)
    grad_year: Optional[int] = first_verified_gy
    if raw_grad_year is not None:
        if (
            isinstance(raw_grad_year, int)
            and not isinstance(raw_grad_year, bool)
            and 1950 <= raw_grad_year <= 2040
            and raw_grad_year in edu_grad_years
        ):
            grad_year = raw_grad_year
        else:
            try:
                already_rejected = raw_grad_year in rejected_edu_years
            except TypeError:
                already_rejected = str(raw_grad_year) in rejected_edu_years
            if not already_rejected:
                rejected += 1
            if "unverified_graduation_year_rejected" not in warnings:
                warnings.append("unverified_graduation_year_rejected")
            grad_year = first_verified_gy

    contradictions: List[ContradictionEntry] = []
    for item in (raw_profile.get("contradictions") or [])[:15]:
        if not isinstance(item, dict):
            continue
        topic = _strip_clean(item.get("topic"), 100)
        detail = _strip_clean(item.get("detail"), 240)
        refs = []
        for r in (item.get("source_refs") or []):
            nr = _normalize_resume_ref(r) if isinstance(r, str) else None
            if nr and nr in line_lookup:
                refs.append(nr)
        if topic and detail:
            contradictions.append(ContradictionEntry(topic=topic, detail=detail, source_refs=refs[:10]))

    # Replace unverified free-text competencies with strictly verified CompetencyClaim objects.
    verified_comps: List[CompetencyClaim] = []
    seen_comps = set()
    for raw_c in (raw_profile.get("demonstrated_competencies") or [])[:30]:
        if isinstance(raw_c, str) or not isinstance(raw_c, dict):
            rejected += 1
            continue
        comp_key = _strip_clean(raw_c.get("competency") or raw_c.get("name"), 80).lower()
        if comp_key not in COMPETENCY_PATTERNS:
            rejected += 1
            continue
        ref = raw_c.get("ref") or raw_c.get("source_ref")
        quote = raw_c.get("q") or raw_c.get("excerpt") or raw_c.get("quote")
        ev, status = _verify_quote_against_source(ref, quote, source_lines, line_lookup, claim_kind="competency")
        if status != "verified" or ev is None:
            rejected += 1
            continue
        pos_ex = strip_negated_clauses(ev.excerpt)
        if not any(pattern_matches_text(pat, pos_ex) for pat in COMPETENCY_PATTERNS[comp_key]):
            rejected += 1
            continue
        if comp_key in seen_comps:
            continue
        seen_comps.add(comp_key)
        collected_refs.append(ev)
        verified_comps.append(CompetencyClaim(competency=comp_key, evidence=ev))

    eq_model = ExtractionQuality(**(extraction_metadata or {})) if isinstance(extraction_metadata, dict) else ExtractionQuality()
    if eq_model.extraction_quality == "low" or eq_model.content_omitted:
        confidence: ConfidenceLevel = "low"
    elif eq_model.extraction_quality == "partial" or rejected > 3:
        confidence = "medium"
    else:
        confidence = "high"

    profile = CandidateProfile(
        target_role=_strip_clean(target_role, 100) or "Software Engineer",
        target_seniority=safe_seniority,
        experience_level=experience_level,
        jd_provided=bool(jd_provided),
        education=education,
        graduation_year=grad_year,
        programming_languages=_verify_skill_bucket(raw_profile.get("programming_languages")),
        frameworks=_verify_skill_bucket(raw_profile.get("frameworks")),
        databases=_verify_skill_bucket(raw_profile.get("databases")),
        cloud_devops_tools=_verify_skill_bucket(raw_profile.get("cloud_devops_tools")),
        other_tools=_verify_skill_bucket(raw_profile.get("other_tools")),
        internships=internships,
        professional_experience=professional_experience,
        projects=projects,
        certifications=certifications,
        achievements=achievements,
        competitive_programming=competitive_programming,
        leadership=leadership,
        demonstrated_competencies=verified_comps,
        contradictions=contradictions,
        extraction_quality=eq_model,
        extraction_confidence=confidence,
        evidence_references=collected_refs[:120],
        rejected_claims_count=rejected,
    )
    return profile, rejected, warnings


def verify_and_build_jd_requirements(
    raw_jd_reqs: Optional[Sequence[dict]],
    jd_lines: Sequence[Tuple[str, str]],
) -> List[JDRequirement]:
    """
    Strictly verifies AI-extracted JD requirements against `JD_L<n>` lines ONLY.
    Resume references (`L<n>` / `RESUME_L<n>`) and prompt-injection payloads are
    rejected so candidate claims can never become employer requirements.
    """
    if not raw_jd_reqs or not jd_lines:
        return []
    lookup = {str(ref).upper(): (idx, text) for idx, (ref, text) in enumerate(jd_lines)}
    verified: List[JDRequirement] = []
    for item in list(raw_jd_reqs)[:40]:
        if not isinstance(item, dict):
            continue
        ref = str(item.get("ref") or item.get("source_ref") or "").strip().upper()
        m_jd = _JD_REF_RE.match(ref)
        if not m_jd:
            continue
        s_jd = int(m_jd.group(1))
        e_jd = int(m_jd.group(2)) if m_jd.group(2) else s_jd
        if e_jd < s_jd or (e_jd - s_jd) > 2:
            continue
        req_refs = [f"JD_L{i}" for i in range(s_jd, e_jd + 1)]
        if not all(rr in lookup for rr in req_refs):
            continue
        excerpt = _strip_clean(item.get("q") or item.get("excerpt"), _MAX_EXCERPT)
        if not excerpt or contains_injection_phrase(excerpt):
            continue
        window = " ".join(lookup[rr][1] for rr in req_refs)
        if _normalize_for_match(excerpt) not in _normalize_for_match(window):
            continue
        label = _strip_clean(item.get("label") or item.get("name"), 120)
        if not label or contains_injection_phrase(label):
            continue
        tier = "preferred" if str(item.get("tier") or "required").lower() == "preferred" else "required"
        kind_raw = str(item.get("kind") or "skill_group").lower()
        kind = kind_raw if kind_raw in ("skill_group", "competency", "qualification", "experience") else "skill_group"
        alts = [
            _strip_clean(a, 60)
            for a in (item.get("alternatives") or [])
            if isinstance(a, str) and _strip_clean(a, 60) and _build_token_regex(a).search(excerpt)
        ][:10]
        if not alts and kind == "skill_group":
            continue
        verified.append(JDRequirement(
            label=label,
            tier=tier,
            kind=kind,
            alternatives=alts,
            source_ref=ref,
            excerpt=excerpt,
        ))
    return verified
