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
You are a Senior Software Engineer at IBM designing coding interview problems.

TASK
Generate ONE self-contained algorithmic or data-structures coding problem tailored to the candidate's target role and skill profile, solvable as a single pure function or class using ONLY standard-library data structures (arrays, strings, hash maps, sets, stacks, queues, heaps, trees, graphs, sorting, sliding window, binary search, or dynamic programming).

STRICT SCOPE RULES
- DO NOT generate REST APIs, HTTP endpoints, Flask/Django/FastAPI/Express/Node servers, CRUD web apps, SQL/NoSQL/SQLite/PostgreSQL/MongoDB tasks, authentication servers, Dockerfiles, Kubernetes manifests, CI/CD pipelines, Terraform, cloud configs, or UI components.
- The problem MUST be domain-flavored for the target role when possible (e.g., log deduplication, rate-limiter sliding window, task dependency ordering, caching, batching, anomaly window), while remaining 100% solvable in memory as a single-file algorithmic task.
- Match expected_time to difficulty: Easy (15-25 mins), Medium (25-40 mins), Hard (40-60 mins).
- Include concrete Input/Output examples (at least 2 examples for Medium/Hard, at least 1 for Easy) and explicit numeric/complexity constraints.
- No conversational language, no explanations outside JSON, no markdown.

OUTPUT FORMAT
Return exactly one valid JSON object.
The first character MUST be {
The last character MUST be }
Output nothing else.

OUTPUT SCHEMA
{
  "title": "Sliding Window Rate Limiter",
  "difficulty": "$difficulty",
  "problem": "Implement a function that takes request timestamps (in seconds) and a limit K per W-second window, and returns a boolean list indicating whether each request is allowed.",
  "examples": [
    "Input: timestamps = [1, 2, 2, 10], K = 2, W = 5 -> Output: [true, true, false, true]"
  ],
  "constraints": [
    "1 <= len(timestamps) <= 10^5",
    "timestamps are sorted in non-decreasing order",
    "Target O(n) time and O(K) space complexity"
  ],
  "topics": ["Sliding Window", "Queue"],
  "expected_time": "25 mins",
  "hints": ["Track accepted request timestamps in a deque and evict expired entries older than t - W."]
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