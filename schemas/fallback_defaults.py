"""
schemas/fallback_defaults.py

Single source of truth for fallback dictionaries across all AI agents.
Eliminates duplication and disagreements (e.g., coding score defaults).
"""

FALLBACK_REVIEW = {
    "syntax_score": 10, 
    "logic_score": 20, 
    "readability_score": 10,
    "complexity_score": 10, 
    "edge_cases_score": 5,
    "total_score": 55,
    "syntax_feedback": "Code was submitted successfully.",
    "logic_feedback": "Unable to evaluate the solution logic from the AI response.",
    "readability_feedback": "Always use clear variable names.",
    "time_complexity": "Unknown", 
    "space_complexity": "Unknown",
    "bugs": ["Unable to run deep scan."],
    "improvements": ["Try submitting the code again."],
    "explanation": "Fallback response shown because the AI review output could not be parsed."
}

def get_fallback_problem(role, difficulty):
    return {
        "title": "Two Sum",
        "difficulty": difficulty or "Medium",
        "problem": (
            f"Given an array of integers, return indices of the two "
            f"numbers such that they add up to a specific target. "
            f"(Fallback problem shown because the AI response "
            f"couldn't be parsed for this {role} challenge -- try "
            f"generating again.)"
        ),
        "examples": [
            "Input: nums = [2,7,11,15], target = 9, Output: [0,1] - "
            "nums[0] + nums[1] == 9"
        ],
        "constraints": [
            "2 <= nums.length <= 10^4",
            "Only one valid answer exists.",
        ],
        "topics": ["Array", "Hash Table"],
        "expected_time": "20 mins",
        "hints": [
            "Try a brute-force O(n^2) approach first.",
            "Can you use a hash map to do it in one pass?",
        ],
    }

FALLBACK_EVALUATION = {
    "score": 5.0,
    "strengths": ["Attempted to answer the question."],
    "weaknesses": ["Answer lacked sufficient detail."],
    "improved_answer": "Please provide a more detailed answer focusing on specific technical implementations.",
    "interview_tip": "Always try to include concrete examples in your answers."
}

def get_fallback_questions(num_questions, difficulty, interview_type):
    return {
        "questions": [
            {
                "id": i + 1,
                "category": interview_type,
                "difficulty": difficulty,
                "question": f"Can you explain a complex problem you solved recently? (Fallback {i+1})"
            } for i in range(num_questions)
        ]
    }

FALLBACK_ROADMAP = {
    "overall_readiness": 0,
    "summary": "A personalized roadmap could not be generated at this time. Please retry to create a plan based on your assessments.",
    "motivation": "Keep preparing consistently and retry once the AI service responds cleanly.",
    "priority_skills": [],
    "day_30_plan": ["Retry roadmap generation to receive a personalized 30-day plan."],
    "day_60_plan": ["Retry roadmap generation to receive a personalized 60-day plan."],
    "day_90_plan": ["Retry roadmap generation to receive a personalized 90-day plan."],
    "projects": [],
    "certifications": [],
    "resources": []
}
