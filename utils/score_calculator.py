def get_score_color_class(score):
    """
    Returns the appropriate Bootstrap color class and hex code based on the score.
    90-100: Green (Success)
    75-89: Blue (Primary/IBM Blue)
    60-74: Yellow (Warning)
    Below 60: Red (Danger)
    """
    try:
        score = int(score)
    except (ValueError, TypeError):
        return "secondary", "#C6C6C6" # Default

    if score >= 90:
        return "success", "#24A148"
    elif score >= 75:
        return "primary", "#0F62FE"
    elif score >= 60:
        return "warning", "#F1C21B"
    else:
        return "danger", "#DA1E28"

def get_readiness_label(score):
    """Returns a textual label for the readiness score."""
    try:
        score = int(score)
    except (ValueError, TypeError):
        return "Unknown"
        
    if score >= 90: return "Excellent"
    if score >= 75: return "Good"
    if score >= 60: return "Needs Practice"
    return "Requires Major Prep"