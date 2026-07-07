import json
import re
from agents.granite_client import generate_ai_response
from agents.coding_prompt import CODING_QUESTION_PROMPT

def generate_coding_problem(role, skills, missing_skills, difficulty):
    """Generates a tailored coding problem and parses the JSON safely."""
    
    prompt = CODING_QUESTION_PROMPT.format(
        role=role, 
        skills=skills, 
        missing_skills=missing_skills, 
        difficulty=difficulty
    )
    
    response_text, error = generate_ai_response(prompt)
    
    if error:
        return {"status": "error", "message": error}
        
    try:
        clean_text = response_text.replace("```json", "").replace("```", "").strip()
        json_match = re.search(r'\{.*\}', clean_text, re.DOTALL)
        
        if json_match:
            problem_data = json.loads(json_match.group(0))
            return {"status": "success", "data": problem_data}
        else:
            raise ValueError("No JSON block found.")
            
    except Exception as e:
        print(f"Coding Problem Generation Error: {e}")
        # Bulletproof Fallback Problem
        fallback = {
            "title": "Two Sum (Fallback)",
            "difficulty": difficulty,
            "problem": "Given an array of integers nums and an integer target, return indices of the two numbers such that they add up to target.",
            "examples": ["Input: nums = [2,7,11,15], target = 9 \nOutput: [0,1]"],
            "constraints": ["2 <= nums.length <= 10^4", "-10^9 <= nums[i] <= 10^9"],
            "topics": ["Array", "Hash Table"],
            "expected_time": "15 mins",
            "hints": ["Try using a Hash Map to store values you have already seen."]
        }
        return {"status": "success", "data": fallback}