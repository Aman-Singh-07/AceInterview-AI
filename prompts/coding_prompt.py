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

CODING_SYSTEM_PROMPT = Template("""ROLE
You are a Senior Software Engineer at IBM.

TASK
Generate ONE self-contained algorithmic or data-structures coding implementation problem tailored to this candidate, solvable in a single source file (not an infrastructure, DevOps configuration, or open-ended system design question).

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
  "title": "Implement a LRU Cache",
  "difficulty": "$difficulty",
  "problem": "Design and implement a data structure for a Least Recently Used (LRU) cache.",
  "examples": ["Input: [1, 2], Output: 2 - The cache returns the most recently used item."],
  "constraints": ["O(1) time complexity for both get and put operations."],
  "topics": ["Hash Map", "Doubly Linked List"],
  "expected_time": "30 mins",
  "hints": ["Consider combining a hash map with a doubly linked list."]
}

FINAL INSTRUCTION
Return exactly one valid JSON object. The first character MUST be { and the last character MUST be }. Output nothing else.""")

CODING_USER_PROMPT = Template("""Target Role: $role
Candidate Skills: $skills
Missing Skills to test: $missing_skills
Difficulty Level: $difficulty
""")

# THE FIX: string.Template, not a plain str used with .format().
# Placeholders are $problem_title, $problem_desc, $code_submission.
# All literal "{" / "}" characters below (in the JSON schema) and in
# whatever code gets substituted in are left completely alone.
BOB_REVIEW_SYSTEM_PROMPT = Template("""ROLE
You are IBM BOB, an expert AI Code Reviewer.

TASK
Analyze the candidate's source code and produce a structured JSON assessment based on syntax, logic, readability, complexity, and edge cases.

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
  "syntax_score": 20,
  "logic_score": 35,
  "readability_score": 10,
  "complexity_score": 10,
  "edge_cases_score": 5,
  "syntax_feedback": "Perfect syntax.",
  "logic_feedback": "Fails on negative numbers.",
  "readability_feedback": "Variable names are non-descriptive.",
  "time_complexity": "O(n^2)",
  "space_complexity": "O(1)",
  "bugs": ["Index out of bounds on line 12"],
  "improvements": ["Use a hash map to reduce time complexity to O(n)"],
  "explanation": "The current nested loop approach is inefficient for large datasets."
}""")

BOB_REVIEW_USER_PROMPT = Template("""Coding Problem: $problem_title
Description: $problem_desc
Programming Language: $language

Candidate Submission:
```$language
$code_submission
```

CRITICAL INSTRUCTION
Return EXACTLY one valid JSON object.
The first character MUST be {
The last character MUST be }
Output NOTHING before or after the JSON.
""")