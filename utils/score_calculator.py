import math

_SCORE_TONE_TO_BOOTSTRAP = {
    "strong": "success",
    "good": "primary",
    "moderate": "warning",
    "needs_work": "danger",
    "unassessed": "secondary",
}


def get_score_tone(score):
    """
    Single source of truth mapping numeric scores to semantic tone keys
    without exposing raw hex colours from Python.

    Thresholds:
      90 and above: strong
      75-89:        good
      60-74:        moderate
      Below 60:     needs_work
      None/invalid: unassessed
    """
    if isinstance(score, bool) or score is None:
        return "unassessed"
    try:
        numeric = float(score)
    except (ValueError, TypeError):
        return "unassessed"
    if not math.isfinite(numeric):
        return "unassessed"

    val = int(numeric)
    if val >= 90:
        return "strong"
    if val >= 75:
        return "good"
    if val >= 60:
        return "moderate"
    return "needs_work"


def get_score_color_class(score):
    """
    Returns (bootstrap_class_key, semantic_tone_key) based on get_score_tone().
    Preserves the historical 2-tuple return contract without raw hex colours.
    """
    tone = get_score_tone(score)
    return _SCORE_TONE_TO_BOOTSTRAP[tone], tone


def get_readiness_label(score):
    """Returns a textual label for the readiness score."""
    if isinstance(score, bool) or score is None:
        return "Unknown"
    try:
        score = int(score)
    except (ValueError, TypeError):
        return "Unknown"

    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 60:
        return "Needs Practice"
    return "Requires Major Prep"
