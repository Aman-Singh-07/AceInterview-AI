"""
utils/json_cleaner.py

Centralized, crash-proof JSON extraction and repair utility for parsing
LLM (IBM Granite) responses that are *supposed* to be JSON but often
aren't clean in practice: they arrive wrapped in markdown code fences,
padded with conversational preamble/postamble ("Here is the JSON:"),
truncated mid-object because of token limits, littered with illegal
trailing commas, or wrapped in a spurious top-level key like
{"response": {...}} instead of the flat schema the caller expects.

Every agent that expects structured JSON back from Granite should route
the raw text through `clean_and_parse_json()` before ever touching
`json.loads()` directly. This module never raises on bad input -- it
either returns a usable Python object or None, so callers can fall back
to their existing `fallback_data` pattern without a try/except at every
call site.

Public API:
    clean_and_parse_json(raw_text, expected_keys=None) -> dict | list | None
    merge_with_fallback(parsed, fallback) -> dict
    safe_get(data, key, default=None) -> Any

Lower-level building blocks (exposed for unit testing / reuse):
    strip_code_fences(text) -> str
    extract_json_block(text) -> str | None
    remove_trailing_commas(text) -> str
    balance_braces(text) -> str
    unwrap_known_wrappers(data, expected_keys=None) -> Any
"""

import json
import re
from typing import Any, Optional, Union


_KNOWN_WRAPPER_KEYS = ("response", "result", "output", "data", "answer", "json", "review")


def strip_code_fences(text: str) -> str:
    """
    Removes markdown code fences. If a complete ```json ... ``` block is found,
    it extracts the inner content (safely bypassing any surrounding text).
    Otherwise, it strips leading/trailing fences if they exist.
    """
    if not text:
        return text

    text = text.strip()
    
    # If the response contains a well-defined markdown block, extract it
    match = re.search(r'```(?:json|javascript|python)?\s*\n(.*?)\n```', text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
        
    text = re.sub(r'^```[a-zA-Z]*\s*\n?', '', text)
    text = re.sub(r'\n?```\s*$', '', text)

    return text.strip()


def strip_prefixes(text: str) -> str:
    """
    Removes common AI conversational prefixes that appear before the JSON.
    """
    if not text:
        return text
        
    # Strip common conversational prefixes (case-insensitive)
    text = re.sub(
        r'^\s*(?:Response|Your Response|Output|Answer|Final Answer|JSON|FUNCTION|FUNCTION RESPONSE)\s*:\s*',
        '',
        text,
        flags=re.IGNORECASE
    )
    return text.strip()


def extract_json_block(text: str) -> Optional[str]:
    """
    Extracts the most likely JSON object/array substring from noisy
    text by finding the first opening brace/bracket and walking forward
    with a proper depth counter that respects string boundaries (so a
    literal '{' or '}' typed inside a quoted string, e.g. inside a code
    submission being reviewed, doesn't throw off the count).

    If the block is truncated (never reaches depth 0), the substring
    from the opening character to the end of the text is returned as-is;
    `balance_braces()` is responsible for repairing that later.

    Returns None if no opening brace/bracket exists at all.
    """
    if not text:
        return None

    start_obj = text.find('{')
    start_arr = text.find('[')

    if start_obj == -1 and start_arr == -1:
        return None

    if start_obj == -1:
        start, open_ch, close_ch = start_arr, '[', ']'
    elif start_arr == -1:
        start, open_ch, close_ch = start_obj, '{', '}'
    elif start_obj < start_arr:
        start, open_ch, close_ch = start_obj, '{', '}'
    else:
        start, open_ch, close_ch = start_arr, '[', ']'

    depth = 0
    in_string = False
    escape = False
    end = None

    for i in range(start, len(text)):
        ch = text[i]

        if in_string:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                end = i
                break

    if end is not None:
        return text[start:end + 1]

    return text[start:]


def remove_trailing_commas(text: str) -> str:
    """
    Removes illegal trailing commas that appear immediately before a
    closing `]` or `}` (ignoring any whitespace/newlines in between),
    e.g. `"a": 1,}` or `[1, 2,]`. Operates with a string-boundary-aware
    scan so it never strips a comma that happens to be part of a quoted
    value's actual text.
    """
    if not text:
        return text

    result = []
    in_string = False
    escape = False
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]

        if in_string:
            result.append(ch)
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            result.append(ch)
            i += 1
            continue

        if ch == ',':
            j = i + 1
            while j < n and text[j] in ' \t\r\n':
                j += 1
            if j < n and text[j] in '}]':
                i += 1
                continue

        result.append(ch)
        i += 1

    return ''.join(result)


def balance_braces(text: str) -> str:
    """
    If the AI response was truncated mid-object (hit a token limit),
    this walks the text tracking open braces/brackets/quotes and
    appends whatever closing characters are needed to make it at least
    syntactically parseable -- closing any dangling string first, then
    trimming a dangling trailing comma or colon, then closing brackets
    and braces innermost-first.
    """
    if not text:
        return text

    in_string = False
    escape = False
    stack = []

    for ch in text:
        if in_string:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch in '{[':
            stack.append('}' if ch == '{' else ']')
        elif ch in '}]':
            if stack and stack[-1] == ch:
                stack.pop()

    repaired = text

    if in_string:
        repaired += '"'

    repaired = repaired.rstrip()
    repaired = re.sub(r',\s*$', '', repaired)
    repaired = re.sub(r'"\s*:\s*$', '": null', repaired)

    while stack:
        repaired += stack.pop()

    return repaired


def unwrap_known_wrappers(data: Any, expected_keys: Optional[list] = None) -> Any:
    """
    Some Granite responses wrap the real payload in an extra top-level
    key, e.g. {"response": {"score": 8, ...}} instead of the flat
    {"score": 8, ...} the prompt asked for. If `data` is a dict with
    exactly one key and that key is a commonly-seen wrapper name (or,
    failing that, `expected_keys` are all missing at the top level but
    present one level down), unwrap it and return the inner value.

    Deliberately conservative: only unwraps when there's a clear single
    candidate, so it never accidentally discards real top-level data.
    """
    if not isinstance(data, dict):
        return data

    if len(data) == 1:
        only_key = next(iter(data))
        inner = data[only_key]
        if only_key.lower() in _KNOWN_WRAPPER_KEYS and isinstance(inner, (dict, list)):
            return inner

    if expected_keys:
        top_level_hit = any(k in data for k in expected_keys)
        if not top_level_hit:
            candidates = [
                v for v in data.values()
                if isinstance(v, dict) and any(k in v for k in expected_keys)
            ]
            if len(candidates) == 1:
                return candidates[0]

    return data


def clean_and_parse_json(
    raw_text: Optional[str],
    expected_keys: Optional[list] = None
) -> Optional[Union[dict, list]]:
    """
    Runs raw LLM text through the full cleaning pipeline and returns a
    parsed Python object (dict or list), or None if it truly couldn't
    be salvaged. Never raises.

    Pipeline:
      1. Strip markdown code fences.
      2. Extract the most likely JSON block (string-boundary-aware scan;
         handles nested braces/brackets safely even inside prose or
         inside a user's submitted source code).
      3. Remove illegal trailing commas.
      4. Attempt json.loads(). On failure (typically truncation), balance
         unterminated braces/brackets/strings and retry. If that still
         fails, retry balancing against the original (un-comma-stripped)
         block as a last resort.
      5. Unwrap common single-key wrapper objects so callers can rely on
         top-level keys matching their prompt's schema.

    Args:
        raw_text: The raw text returned by the model.
        expected_keys: Optional list of keys the caller expects at the
            top level (e.g. ["score", "strengths", "weaknesses"]). Only
            used to make wrapper-unwrapping smarter -- parsing still
            works fine without it.

    Returns:
        The parsed dict/list, or None if parsing failed at every stage.
    """
    if not raw_text or not raw_text.strip():
        return None

    # 1. Trim whitespace
    text = raw_text.strip()

    # 2. Remove Markdown code fences
    text = strip_code_fences(text)
    
    # 3. Remove conversational prefixes
    text = strip_prefixes(text)

    # 4. Extract the first complete JSON object using balanced brace matching

    block = extract_json_block(text)
    if block is None:
        return None

    cleaned = remove_trailing_commas(block)

    parsed = None

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        try:
            repaired = balance_braces(cleaned)
            repaired = remove_trailing_commas(repaired)
            parsed = json.loads(repaired)
        except json.JSONDecodeError:
            try:
                repaired = balance_braces(block)
                repaired = remove_trailing_commas(repaired)
                parsed = json.loads(repaired)
            except json.JSONDecodeError:
                return None

    if parsed is None:
        return None

    return unwrap_known_wrappers(parsed, expected_keys=expected_keys)


def merge_with_fallback_meta(
    parsed: Any,
    fallback: dict,
    reject_blank_strings: bool = False,
) -> tuple[dict, str, list[str]]:
    """
    Merges `parsed` with `fallback` and reports data quality metadata:
    returns `(merged_dict, quality, missing_fields)` where `quality` is one of
    `'valid'`, `'partial'`, or `'fallback'`. Preserves legitimate zero scores.
    When `reject_blank_strings=True`, empty or whitespace-only strings are
    treated as missing rather than valid values.
    """
    if not isinstance(parsed, dict):
        return dict(fallback), "fallback", list(fallback.keys())

    merged = dict(parsed)
    missing_fields = []
    for key, default_value in fallback.items():
        if key not in merged or merged[key] is None:
            merged[key] = default_value
            missing_fields.append(key)
        else:
            val = merged[key]
            if isinstance(default_value, list) and not isinstance(val, list):
                merged[key] = [str(val)]
                missing_fields.append(key)
            elif isinstance(default_value, str) and not isinstance(val, str):
                if isinstance(val, list):
                    merged[key] = ", ".join(str(x) for x in val)
                else:
                    merged[key] = str(val)
            elif reject_blank_strings and isinstance(default_value, str) and isinstance(val, str) and not val.strip():
                merged[key] = default_value
                missing_fields.append(key)
            elif isinstance(default_value, (int, float)) and not isinstance(default_value, bool):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    try:
                        if isinstance(val, bool):
                            raise ValueError("bool is not numeric")
                        if isinstance(default_value, int):
                            merged[key] = int(float(val))
                        else:
                            merged[key] = float(val)
                    except (ValueError, TypeError):
                        merged[key] = default_value
                        missing_fields.append(key)

    if len(missing_fields) == len(fallback) and fallback:
        quality = "fallback"
    elif missing_fields:
        quality = "partial"
    else:
        quality = "valid"

    return merged, quality, missing_fields


def merge_with_fallback(parsed: Any, fallback: dict) -> dict:
    """
    Merges a successfully-parsed dict with a fallback/default dict,
    filling in any keys missing from `parsed` (or present with a None
    value) so a partially-valid AI response never crashes a template
    that expects every key to exist.

    If `parsed` isn't a dict at all (e.g. the model returned a bare
    list or string), the fallback is returned untouched.
    """
    merged, _, _ = merge_with_fallback_meta(parsed, fallback)
    return merged


def safe_get(data: Any, key: str, default: Any = None) -> Any:
    """
    Safely fetches a key from a dict that might not actually be a dict
    (defensive against upstream parsing weirdness returning a list or
    string instead of the expected object).
    """
    if isinstance(data, dict):
        return data.get(key, default)
    return default