import json
import re

def parse_granite_json(raw_text):
    """
    Strips any Markdown formatting (like ```json ... ```) from Granite's response
    and parses it into a Python dictionary. Provides fallback defaults if parsing fails.
    """
    # Default fallback structure in case of AI failure
    fallback_data = {
        "candidate_summary": "Analysis currently unavailable.",
        "ats_score": 0,
        "interview_score": 0,
        "technical_skills": ["Not found"],
        "missing_skills": ["Not found"],
        "strengths": ["Not found"],
        "improvements": ["Not found"],
        "recommended_topics": ["Not found"],
        "suggestions": ["Please try analyzing the resume again."]
    }

    try:
        # Extract JSON block using regex in case Granite adds conversational text
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
        if json_match:
            clean_json = json_match.group(0)
            parsed_data = json.loads(clean_json)
            
            # Merge parsed data with fallback to ensure no missing keys crash the UI
            for key in fallback_data.keys():
                if key not in parsed_data:
                    parsed_data[key] = fallback_data[key]
                    
            return parsed_data
        else:
            return fallback_data
            
    except json.JSONDecodeError:
        print("Error: Failed to parse Granite JSON.")
        return fallback_data