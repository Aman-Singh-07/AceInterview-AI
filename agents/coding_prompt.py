"""
Prompts for the Coding Interview Engine and IBM BOB Code Review.

THE FIX (Brace-Corruption Bug):
BOB_REVIEW_PROMPT used to be a plain string interpolated with
str.format(), with the caller manually replacing every "{" and "}" in
the user's submitted code with "[" and "]" first to avoid a
KeyError/ValueError from .format(). That "fix" silently destroyed the
structure of any Java, C++, or JavaScript submission (three of the four
supported languages) before IBM BOB ever saw it — meaning BOB was
reviewing code with every function body and block stripped of its
braces.

The real fix is to stop using str.format() for this prompt. We use
string.Template instead, which only treats "$identifier" as special.
Literal "{" and "}" characters — whether in the user's code or in the
JSON schema example below — are left completely untouched, and no
mutation of the submitted code is required.
"""

from string import Template

CODING_SYSTEM_PROMPT = Template("""You are a Senior Software Engineer at IBM generating a coding interview question.

Generate ONE coding problem tailored to this candidate.
You MUST return your response strictly as a valid JSON object. Do NOT include Markdown formatting or code blocks.

Use this exact JSON structure:
{
  "title": "Problem Title",
  "difficulty": "$difficulty",
  "problem": "Clear problem statement here...",
  "examples": ["Input: x, Output: y - Explanation", "Input: a, Output: b"],
  "constraints": ["Constraint 1", "Constraint 2"],
  "topics": ["Array", "Hash Table"],
  "expected_time": "20 mins",
  "hints": ["Hint 1", "Hint 2"]
}
""")

CODING_USER_PROMPT = Template("""Target Role: $role
Candidate Skills: $skills
Missing Skills to test: $missing_skills
Difficulty Level: $difficulty
""")

# THE FIX: string.Template, not a plain str used with .format().
# Placeholders are $problem_title, $problem_desc, $code_submission.
# All literal "{" / "}" characters below (in the JSON schema) and in
# whatever code gets substituted in are left completely alone.
BOB_REVIEW_SYSTEM_PROMPT = Template("""You are IBM BOB (Business Operations Bot), an expert AI Code Reviewer.

Evaluate the candidate's code submission for the provided problem.
Evaluate syntax, logic, readability, complexity, and edge cases.
You MUST return your response strictly as a valid JSON object. Do NOT include Markdown formatting.

Use this exact JSON structure:
{
  "syntax_score": 20,
  "logic_score": 40,
  "readability_score": 15,
  "complexity_score": 15,
  "edge_cases_score": 10,
  "syntax_feedback": "Feedback on syntax.",
  "logic_feedback": "Feedback on logic.",
  "readability_feedback": "Feedback on variable names and structure.",
  "time_complexity": "O(n)",
  "space_complexity": "O(1)",
  "bugs": ["Bug 1 (or 'None')"],
  "improvements": ["Improvement 1", "Improvement 2"],
  "explanation": "Why this code works and industry best practices."
}
Note: Maximum scores are Syntax(20), Logic(40), Readability(15), Complexity(15), Edge Cases(10).
""")

BOB_REVIEW_USER_PROMPT = Template("""Problem: $problem_title - $problem_desc
Code Submitted:
$code_submission
""")