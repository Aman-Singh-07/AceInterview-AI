import json
import re
from agents.granite_client import generate_ai_response
from agents.interview_prompt import ANSWER_EVALUATION_PROMPT

def evaluate_answer(question, answer):
    """Evaluates a single answer and returns structured feedback safely."""
    
    # 1. The Safety Net: If the AI completely fails, show this instead of crashing (500 error)
    fallback_data = {
        "score": 5,
        "strengths": ["You provided an answer to the question."],
        "weaknesses": ["The AI had trouble formatting this specific evaluation."],
        "improved_answer": "Try formatting your answer more clearly using the STAR method.",
        "interview_tip": "Don't worry, even AI interviewers get confused sometimes!"
    }

    if not answer or len(answer.strip()) < 5:
        fallback_data["weaknesses"] = ["Answer was too short or empty."]
        fallback_data["score"] = 0
        return {"status": "success", "data": fallback_data}

    # 2. Prevent user input from breaking the Python .format() string
    safe_answer = answer.replace("{", "[").replace("}", "]")
    prompt = ANSWER_EVALUATION_PROMPT.format(question=question, answer=safe_answer)
    
    response_text, error = generate_ai_response(prompt)
    
    if error:
        print(f"Granite API Error: {error}")
        return {"status": "success", "data": fallback_data}

    # 3. Print the raw output to your terminal so we can see what Granite is actually doing!
    print("\n--- RAW AI RESPONSE ---")
    print(response_text)
    print("-----------------------\n")
        
    try:
        # 4. Aggressively clean the AI's response before parsing
        clean_text = response_text.replace("```json", "").replace("```", "").strip()
        
        # Search for anything that looks like a JSON dictionary
        json_match = re.search(r'\{.*\}', clean_text, re.DOTALL)
        
        if json_match:
            parsed_data = json.loads(json_match.group(0))
            
            # Ensure no missing keys break the frontend UI
            for key in fallback_data.keys():
                if key not in parsed_data:
                    parsed_data[key] = fallback_data[key]
                    
            return {"status": "success", "data": parsed_data}
        else:
            print("Error: No JSON braces found in the AI response.")
            return {"status": "success", "data": fallback_data}
            
    except json.JSONDecodeError as e:
        print(f"JSON Parsing Error: {e}")
        return {"status": "success", "data": fallback_data}
    except Exception as e:
        print(f"Unexpected Backend Error: {e}")
        return {"status": "success", "data": fallback_data}
