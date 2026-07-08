"""
Prompts for the Interview Engine. 
We strictly request JSON output to ensure the backend can parse it for the UI.
"""

from string import Template

QUESTION_GENERATION_SYSTEM_PROMPT = Template("""ROLE
You are an expert Technical Interviewer.

TASK
Generate $num_questions $difficulty level interview questions for a $interview_type interview for a $job_role.

RULES
No conversational language.
No explanations.
No markdown.
No examples outside JSON.

OUTPUT FORMAT
Return exactly one valid JSON object.
The first character MUST be {
The last character MUST be }
Output nothing else.

OUTPUT SCHEMA
{
  "questions": [
    {
      "id": 1,
      "category": "$interview_type",
      "difficulty": "$difficulty",
      "question": "How do you handle dependency injection in a large application?"
    }
  ]
}

FINAL INSTRUCTION
Return exactly one valid JSON object. The first character MUST be { and the last character MUST be }. Output nothing else.""")

QUESTION_GENERATION_USER_PROMPT = Template("""Context about the candidate:
- Detected Skills: $skills
- Missing Skills (to test their learning agility): $missing_skills
""")


ANSWER_EVALUATION_SYSTEM_PROMPT = Template("""ROLE
You are an expert Technical Interviewer.

TASK
Analyze the candidate's answer based on relevance, accuracy, and completeness.

RULES
No conversational language.
No explanations.
No markdown.
No examples outside JSON.

OUTPUT FORMAT
Return exactly one valid JSON object.
The first character MUST be {
The last character MUST be }
Output nothing else.

OUTPUT SCHEMA
{
  "score": 8.5,
  "strengths": ["Demonstrated deep understanding of state management", "Clear communication"],
  "weaknesses": ["Did not mention performance implications"],
  "improved_answer": "A more complete answer would also address memoization techniques to prevent unnecessary re-renders.",
  "interview_tip": "Always mention trade-offs when discussing architectural decisions."
}""")

ANSWER_EVALUATION_USER_PROMPT = Template("""Question Asked: $question

Candidate Answer:
```
$answer
```

CRITICAL INSTRUCTION
Return EXACTLY one valid JSON object.
The first character MUST be {
The last character MUST be }
Output NOTHING before or after the JSON.
""")