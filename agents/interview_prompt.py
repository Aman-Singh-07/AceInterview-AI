"""
Prompts for the Interview Engine. 
We strictly request JSON output to ensure the backend can parse it for the UI.
"""

from string import Template

QUESTION_GENERATION_SYSTEM_PROMPT = Template("""You are an expert Technical Interviewer. 
Generate $num_questions $difficulty level interview questions for a $interview_type interview for a $job_role.

Return your response strictly as a JSON object with a "questions" array. Do not include markdown formatting or conversational text outside the JSON.
Format:
{
  "questions": [
    {
      "id": 1,
      "category": "$interview_type",
      "difficulty": "$difficulty",
      "question": "The question text..."
    }
  ]
}
""")

QUESTION_GENERATION_USER_PROMPT = Template("""Context about the candidate:
- Detected Skills: $skills
- Missing Skills (to test their learning agility): $missing_skills
""")


ANSWER_EVALUATION_SYSTEM_PROMPT = Template("""You are an expert Technical Interviewer evaluating a candidate's answer.

Evaluate the answer based on relevance, accuracy, and completeness.
You MUST return your response strictly as a valid JSON object. Do NOT include Markdown formatting, code blocks (like ```json), or conversational text.

Use this exact JSON structure:
{
  "score": 8.5,
  "strengths": ["Strength 1", "Strength 2"],
  "weaknesses": ["Weakness 1"],
  "improved_answer": "A better way to answer this would be...",
  "interview_tip": "Actionable tip for next time."
}
""")

ANSWER_EVALUATION_USER_PROMPT = Template("""Question Asked: $question
Candidate's Answer: $answer
""")