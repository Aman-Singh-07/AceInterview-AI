import json
import re

def parse_granite_json(raw_text):
    """
    Aggressively cleans and parses Granite's response into a Python dictionary.
    Provides fallback defaults if parsing fails.
    """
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

    if not raw_text:
        print("Error: AI returned empty text.")
        return fallback_data

    # Print the raw output to the terminal so we can debug if needed!
    print("\n--- RAW AI RESUME ANALYSIS ---")
    print(raw_text)
    print("------------------------------\n")

    try:
        # Aggressively clean markdown formatting before parsing
        clean_text = raw_text.replace("```json", "").replace("```", "").strip()
        
        # Extract JSON block using regex
        json_match = re.search(r'\{.*\}', clean_text, re.DOTALL)
        
        if json_match:
            parsed_data = json.loads(json_match.group(0))
            
            # Merge parsed data with fallback to ensure no missing keys crash the UI
            for key in fallback_data.keys():
                if key not in parsed_data:
                    parsed_data[key] = fallback_data[key]
                    
            return parsed_data
        else:
            print("Error: No JSON braces found in resume analysis.")
            return fallback_data
            
    except json.JSONDecodeError as e:
        print(f"Resume JSON Parsing Error: {e}")
        return fallback_data
    except Exception as e:
        print(f"Unexpected Resume Parsing Error: {e}")
        return fallback_data