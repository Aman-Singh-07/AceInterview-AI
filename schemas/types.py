from typing import TypedDict, List, Union

class ResumeAnalysisResult(TypedDict):
    status: str
    message: str
    data: dict

class InterviewQuestion(TypedDict):
    id: int
    category: str
    difficulty: str
    question: str

class InterviewQuestionsResult(TypedDict):
    status: str
    message: str
    data: List[InterviewQuestion]

class InterviewEvaluation(TypedDict):
    score: float
    strengths: List[str]
    weaknesses: List[str]
    improved_answer: str
    interview_tip: str

class InterviewEvaluationResult(TypedDict):
    status: str
    message: str
    data: InterviewEvaluation

class CodingProblem(TypedDict):
    title: str
    difficulty: str
    problem: str
    examples: List[str]
    constraints: List[str]
    topics: List[str]
    expected_time: str
    hints: List[str]

class CodingProblemResult(TypedDict):
    status: str
    message: str
    data: CodingProblem

class CodeReview(TypedDict):
    syntax_score: int
    logic_score: int
    readability_score: int
    complexity_score: int
    edge_cases_score: int
    total_score: int
    syntax_feedback: str
    logic_feedback: str
    readability_feedback: str
    time_complexity: str
    space_complexity: str
    bugs: List[str]
    improvements: List[str]
    explanation: str

class CodeReviewResult(TypedDict):
    status: str
    message: str
    data: CodeReview

class RoadmapPlan(TypedDict):
    overall_readiness: int
    summary: str
    priority_skills: List[str]
    day_30_plan: List[str]
    day_60_plan: List[str]
    day_90_plan: List[str]

class RoadmapResult(TypedDict):
    status: str
    message: str
    data: RoadmapPlan
