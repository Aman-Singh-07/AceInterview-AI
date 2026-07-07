"""
Prompts for the Interview Engine. 
We strictly request JSON output to ensure the backend can parse it for the UI.
"""

QUESTION_GENERATION_PROMPT = """You are an expert Technical Interviewer. 
Generate {num_questions} {difficulty} level interview questions for a {interview_type} interview for a {job_role}.

Context about the candidate:
- Detected Skills: {skills}
- Missing Skills (to test their learning agility): {missing_skills}

Return your response strictly as a JSON object with a "questions" array. Do not include markdown formatting or conversational text outside the JSON.
Format:
{{
  "questions": [
    {{
      "id": 1,
      "category": "{interview_type}",
      "difficulty": "{difficulty}",
      "question": "The question text..."
    }}
  ]
}}
"""

ANSWER_EVALUATION_PROMPT = """You are an expert Technical Interviewer evaluating a candidate's answer.

Question Asked: {question}
Candidate's Answer: {answer}

Evaluate the answer based on relevance, accuracy, and completeness.
You MUST return your response strictly as a valid JSON object. Do NOT include Markdown formatting, code blocks (like ```json), or conversational text.

Use this exact JSON structure:
{{
  "score": 8.5,
  "strengths": ["Strength 1", "Strength 2"],
  "weaknesses": ["Weakness 1"],
  "improved_answer": "A better way to answer this would be...",
  "interview_tip": "Actionable tip for next time."
}}
"""