"""
services/roadmap_planner.py

Deterministic, zero-cost, zero-LLM Personalized DSA Roadmap & Career Guidance
engine for AceInterview AI (Phase 6).

Core guarantees:
- Works completely offline from AI providers (zero Watsonx/LLM calls).
- Reads verified problem metadata directly from `services.problem_bank` without
  ever modifying problem specs or importing `load_reference_solution`.
- Explicitly separates:
    * `user_provided` preparation preferences
    * `session_extracted` read-only resume/assessment facts (never duplicated)
    * `self_reported` manual completion statuses
    * `browser_local_untrusted` client-side practice history (read-only UI overlay)
    * `ai_static_review` / `ai_evaluated` assessment feedback
    * `server_verified` assessment evidence (honestly marked unavailable for DSA execution)
- Never fabricates scores, readiness percentages, salaries, placement rates,
  or employer-specific hiring requirements.
"""

from datetime import date
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from schemas.planner import (
    CAREER_TRACK_IDS,
    PLANNER_SCHEMA_VERSION,
    PROVENANCE_AI_EVALUATED,
    PROVENANCE_AI_STATIC_REVIEW,
    PROVENANCE_BROWSER_LOCAL_UNTRUSTED,
    PROVENANCE_SELF_REPORTED,
    PROVENANCE_SERVER_VERIFIED,
    PROVENANCE_SESSION_EXTRACTED,
    PROVENANCE_TRACK_DEFAULT,
    PROVENANCE_USER_PROVIDED,
)
from services.problem_bank import list_verified_problems

# ---------------------------------------------------------------------------
# 1. Career Tracks (Illustrative, editable — no salary/placement/hiring claims)
# ---------------------------------------------------------------------------

CAREER_TRACKS: Dict[str, Dict[str, Any]] = {
    "software_engineer": {
        "id": "software_engineer",
        "label": "Software Engineer",
        "summary": "Balanced core computer-science foundations, problem solving, and communication for general software-engineering roles.",
        "skills": [
            {
                "id": "track_swe_dsa",
                "title": "Data Structures & Algorithms",
                "why_it_matters": "Structured problem solving helps you reason about correctness, edge cases, and time/space trade-offs in interviews and production code.",
                "prerequisites": [],
                "learning_objective": "Recognize common patterns (arrays, hashing, sliding window, binary search, stacks, BFS, DP) and justify complexity.",
                "suggested_practice": "Work through the DSA Roadmap stages linked to the verified problem bank.",
                "estimated_hours": 8,
            },
            {
                "id": "track_swe_oop",
                "title": "OOP & Language Fundamentals",
                "why_it_matters": "Clean abstractions, types, memory behavior, and standard-library mastery reduce bugs during live coding and day-to-day work.",
                "prerequisites": [],
                "learning_objective": "Explain encapsulation, composition vs inheritance, mutability, and common language pitfalls in your primary language.",
                "suggested_practice": "Implement a small domain module (e.g., task queue or cache) with unit tests in your chosen language.",
                "estimated_hours": 4,
            },
            {
                "id": "track_swe_os",
                "title": "Operating Systems Basics",
                "why_it_matters": "Processes, threads, scheduling, virtual memory, and deadlocks explain how programs actually behave under load.",
                "prerequisites": [],
                "learning_objective": "Contrast processes vs threads, explain mutexes/race conditions, and describe virtual memory paging.",
                "suggested_practice": "Write concise study notes comparing thread synchronization primitives and deadlock prevention.",
                "estimated_hours": 4,
            },
            {
                "id": "track_swe_dbms",
                "title": "DBMS & SQL Foundations",
                "why_it_matters": "Most applications persist structured data; understanding indexing, transactions, and normalization prevents performance and integrity bugs.",
                "prerequisites": [],
                "learning_objective": "Write joins/aggregations confidently and explain ACID properties, isolation levels, and B-tree indexes.",
                "suggested_practice": "Design a 4-table schema with indexes and practice explaining query plans.",
                "estimated_hours": 4,
            },
            {
                "id": "track_swe_networks",
                "title": "Computer Networks Basics",
                "why_it_matters": "HTTP, TCP/UDP, DNS, and TLS underpin modern web services and API debugging.",
                "prerequisites": [],
                "learning_objective": "Trace an HTTPS request from DNS lookup through TCP/TLS handshake to HTTP response status codes.",
                "suggested_practice": "Sketch request lifecycles and debug sample status/timeout scenarios.",
                "estimated_hours": 3,
            },
            {
                "id": "track_swe_projects",
                "title": "Projects & Technical Communication",
                "why_it_matters": "Clear explanation of real trade-offs, testing, and failures differentiates engineers during interviews.",
                "prerequisites": ["track_swe_oop"],
                "learning_objective": "Summarize one project in 2 minutes covering architecture, measurable constraints, one bug resolved, and what you would change.",
                "suggested_practice": "Draft an architecture outline and run a mock walkthrough using the Interview module.",
                "estimated_hours": 3,
            },
        ],
    },
    "backend_engineer": {
        "id": "backend_engineer",
        "label": "Backend Engineer",
        "summary": "Server-side engineering fundamentals focused on APIs, databases, security, reliability, and concurrency.",
        "skills": [
            {
                "id": "track_be_dsa",
                "title": "Core DSA for Backend Work",
                "why_it_matters": "Hashing, prefix sums, queues, binary search, and complexity analysis directly apply to request processing and indexing.",
                "prerequisites": [],
                "learning_objective": "Solve linear, lookup, binary-search, and BFS problems cleanly with explicit complexity trade-offs.",
                "suggested_practice": "Complete Stage 1–3 items in the DSA Roadmap using real verified problems.",
                "estimated_hours": 6,
            },
            {
                "id": "track_be_apis",
                "title": "APIs & Backend Architecture",
                "why_it_matters": "Predictable schemas, pagination, idempotency, and error contracts keep services maintainable for clients.",
                "prerequisites": [],
                "learning_objective": "Design REST endpoints with input validation, pagination, explicit error codes, and idempotency keys.",
                "suggested_practice": "Document an API contract for a small service including error cases and rate limits.",
                "estimated_hours": 4,
            },
            {
                "id": "track_be_db",
                "title": "Databases & SQL Performance",
                "why_it_matters": "Slow queries and race conditions during writes are among the most common production backend bottlenecks.",
                "prerequisites": [],
                "learning_objective": "Explain composite indexes, N+1 queries, transactions, and optimistic vs pessimistic locking.",
                "suggested_practice": "Profile sample SQL queries and fix a synthetic N+1 query pattern.",
                "estimated_hours": 5,
            },
            {
                "id": "track_be_auth",
                "title": "Authentication & Authorization",
                "why_it_matters": "Session handling, CSRF protection, password hashing, and access-control checks protect user data.",
                "prerequisites": ["track_be_apis"],
                "learning_objective": "Distinguish authentication vs authorization, cookie flags, CSRF tokens, and server-side ownership checks.",
                "suggested_practice": "Audit a sample endpoint checklist for IDOR, CSRF, and input-validation gaps.",
                "estimated_hours": 4,
            },
            {
                "id": "track_be_concurrency",
                "title": "Concurrency & Reliability",
                "why_it_matters": "Real backends serve overlapping requests that can corrupt shared state if locking and retries are poorly designed.",
                "prerequisites": ["track_be_apis"],
                "learning_objective": "Explain race conditions, atomic file/DB updates, bounded retries, timeouts, and backpressure.",
                "suggested_practice": "Review a producer-consumer queue or lock-guarded update for failure modes.",
                "estimated_hours": 4,
            },
            {
                "id": "track_be_caching",
                "title": "Caching & Distributed-Systems Basics",
                "why_it_matters": "Read/write caching, invalidation, and eventual consistency help scale services safely without stale-data bugs.",
                "prerequisites": ["track_be_db"],
                "learning_objective": "Compare cache-aside vs write-through caching, TTL tradeoffs, and stale invalidation risks.",
                "suggested_practice": "Sketch a caching layer with invalidation triggers and failure fallback.",
                "estimated_hours": 4,
            },
            {
                "id": "track_be_testing",
                "title": "Testing, Observability & Backend Projects",
                "why_it_matters": "Automated regression tests and structured logs make backend changes safe to deploy and debug.",
                "prerequisites": ["track_be_apis"],
                "learning_objective": "Structure unit + integration tests, avoid silent fallbacks, and define useful health/error metrics.",
                "suggested_practice": "Add negative/boundary test cases to a backend project you built.",
                "estimated_hours": 3,
            },
        ],
    },
    "ai_ml_engineer": {
        "id": "ai_ml_engineer",
        "label": "AI/ML Engineer",
        "summary": "Foundational Python, mathematics, machine learning evaluation, data pipelines, and applied LLM/agent engineering.",
        "skills": [
            {
                "id": "track_ml_python",
                "title": "Python & Programming Fundamentals",
                "why_it_matters": "Data pipelines, experimentation, and model tooling rely heavily on readable, reproducible Python code.",
                "prerequisites": [],
                "learning_objective": "Write clean Python using comprehensions, generators, vectorization awareness, and solid edge-case handling.",
                "suggested_practice": "Use Python as your primary language on applicable DSA Roadmap problems.",
                "estimated_hours": 4,
            },
            {
                "id": "track_ml_math",
                "title": "Mathematics & Statistics",
                "why_it_matters": "Linear algebra, gradients, probability, and hypothesis testing explain why models converge, overfit, or miscalibrate.",
                "prerequisites": [],
                "learning_objective": "Review matrix operations, Bayes rule, distributions, variance/bias, and confidence intervals.",
                "suggested_practice": "Work through 5–10 applied probability and linear-algebra exercises.",
                "estimated_hours": 6,
            },
            {
                "id": "track_ml_core",
                "title": "Machine Learning Fundamentals",
                "why_it_matters": "Classical baselines (linear/logistic regression, trees, k-means) remain fast, interpretable, and hard to beat on tabular data.",
                "prerequisites": ["track_ml_python", "track_ml_math"],
                "learning_objective": "Compare supervised vs unsupervised algorithms, regularization, cross-validation, and data leakage.",
                "suggested_practice": "Build a clean train/validation/test baseline with explicit leakage checks.",
                "estimated_hours": 5,
            },
            {
                "id": "track_ml_data",
                "title": "Data Processing & Feature Engineering",
                "why_it_matters": "Data quality, missing values, class imbalance, and splits dominate real-world model performance.",
                "prerequisites": ["track_ml_python"],
                "learning_objective": "Handle missingness, skewed features, categorical encoding, and reproducible preprocessing pipelines.",
                "suggested_practice": "Write an exploratory audit checklist for a small synthetic dataset.",
                "estimated_hours": 4,
            },
            {
                "id": "track_ml_dl",
                "title": "Deep Learning Fundamentals",
                "why_it_matters": "Backpropagation, optimization, regularization, and attention underpin modern vision, speech, and language models.",
                "prerequisites": ["track_ml_core"],
                "learning_objective": "Explain backpropagation, learning-rate schedules, dropout/batch-norm, and transformer attention intuition.",
                "suggested_practice": "Trace tensor shapes and loss behavior on a minimal neural-network loop.",
                "estimated_hours": 5,
            },
            {
                "id": "track_ml_eval",
                "title": "Model Evaluation & Error Analysis",
                "why_it_matters": "A single accuracy number hides slice failures, calibration drift, and false-positive costs.",
                "prerequisites": ["track_ml_core"],
                "learning_objective": "Choose precision/recall/F1, ROC-AUC, PR-AUC, or calibration metrics appropriate to the task.",
                "suggested_practice": "Inspect confusion matrices and document error buckets instead of tuning blindly.",
                "estimated_hours": 4,
            },
            {
                "id": "track_ml_llm",
                "title": "LLM & Agent Engineering (Applied)",
                "why_it_matters": "Production AI apps require structured outputs, prompt-injection defense, deterministic validation, and timeout handling.",
                "prerequisites": ["track_ml_eval"],
                "learning_objective": "Separate LLM extraction from deterministic scoring, bound retries, and build regression benchmarks.",
                "suggested_practice": "Create a small schema-validated prompt benchmark with adversarial test inputs.",
                "estimated_hours": 4,
            },
            {
                "id": "track_ml_projects",
                "title": "Deployable Project Evidence",
                "why_it_matters": "End-to-end projects with reproducible evaluation and clear limitations demonstrate engineering rigor.",
                "prerequisites": ["track_ml_eval"],
                "learning_objective": "Package one ML/AI project with dataset card, baseline comparison, and honest failure-mode notes.",
                "suggested_practice": "Document one project's baseline, metrics, and runtime constraints.",
                "estimated_hours": 4,
            },
        ],
    },
    "quantitative_developer": {
        "id": "quantitative_developer",
        "label": "Quantitative Developer",
        "summary": "High-rigor algorithms, probability, mathematics, systems programming, concurrency, and numerical performance.",
        "skills": [
            {
                "id": "track_qd_dsa",
                "title": "Algorithms, Complexity & Problem Solving",
                "why_it_matters": "Asymptotic efficiency, edge-case discipline, and fast implementation are central to quantitative engineering workflows.",
                "prerequisites": [],
                "learning_objective": "Analyze worst-case complexity, optimize O(n^2) approaches to O(n log n)/O(n), and prevent integer overflow.",
                "suggested_practice": "Complete Stage 2–4 DSA Roadmap problems (especially binary search, monotonic stack, DP, BFS).",
                "estimated_hours": 8,
            },
            {
                "id": "track_qd_prob",
                "title": "Probability & Statistics",
                "why_it_matters": "Expected value, variance, conditional probability, and estimation drive both interviews and quantitative modeling.",
                "prerequisites": [],
                "learning_objective": "Work fluently with Bayes theorem, linearity of expectation, Markov/normal intuition, and sampling error.",
                "suggested_practice": "Practice expectation, combinatorics, and variance exercises with step-by-step proofs.",
                "estimated_hours": 6,
            },
            {
                "id": "track_qd_math",
                "title": "Linear Algebra & Applied Math",
                "why_it_matters": "Matrix factorizations, eigenvalues, calculus, and optimization underpin numerical solvers and signal processing.",
                "prerequisites": [],
                "learning_objective": "Review vector spaces, positive definiteness, derivatives, and numerical conditioning.",
                "suggested_practice": "Summarize conditioning, stability, and floating-point precision pitfalls.",
                "estimated_hours": 5,
            },
            {
                "id": "track_qd_systems",
                "title": "Systems Programming & Memory",
                "why_it_matters": "Cache locality, allocation overhead, and deterministic memory layout govern low-latency code performance.",
                "prerequisites": [],
                "learning_objective": "Contrast stack vs heap, contiguous vs linked layouts, cache misses, and undefined behavior risks.",
                "suggested_practice": "Solve DSA Roadmap problems in C++ or Java and review memory/allocation costs.",
                "estimated_hours": 5,
            },
            {
                "id": "track_qd_concurrency",
                "title": "Concurrency & Performance Engineering",
                "why_it_matters": "Measuring bottlenecks accurately and coordinating shared state safely prevents contention and tail-latency spikes.",
                "prerequisites": ["track_qd_systems"],
                "learning_objective": "Explain locks vs lock-free trade-offs, false sharing, benchmarking methodology, and latency percentiles.",
                "suggested_practice": "Write a small benchmark comparing median/tail latency across two data layouts.",
                "estimated_hours": 4,
            },
            {
                "id": "track_qd_numerical",
                "title": "Numerical Computing Fundamentals",
                "why_it_matters": "IEEE-754 rounding, catastrophic cancellation, and epsilon comparisons affect financial/scientific correctness.",
                "prerequisites": ["track_qd_math"],
                "learning_objective": "Apply relative/absolute tolerances, avoid unsafe float equality, and watch for overflow/underflow.",
                "suggested_practice": "Review tolerance-based assertions and 64-bit integer precision boundaries.",
                "estimated_hours": 4,
            },
            {
                "id": "track_qd_projects",
                "title": "Quantitative Project Evidence",
                "why_it_matters": "Clean, reproducible simulations or order-book/backtest prototypes demonstrate both mathematical and systems rigor.",
                "prerequisites": ["track_qd_systems", "track_qd_prob"],
                "learning_objective": "Present a project with reproducible benchmarks, unit tests, and explicit assumptions.",
                "suggested_practice": "Document one performance or numerical experiment with reproducible inputs.",
                "estimated_hours": 4,
            },
        ],
    },
    "swe_internship": {
        "id": "swe_internship",
        "label": "General Software Engineering Internship",
        "summary": "Practical starter path focused on core coding fluency, foundational CS concepts, and one strong portfolio project.",
        "skills": [
            {
                "id": "track_int_dsa",
                "title": "Essential DSA Patterns",
                "why_it_matters": "Consistent mastery of core arrays, strings, hashing, and two-pointer patterns covers the most common foundational exercises.",
                "prerequisites": [],
                "learning_objective": "Solve Easy and core Medium problems independently with clear edge-case checks.",
                "suggested_practice": "Complete Stage 1 and Stage 2 items in the DSA Roadmap.",
                "estimated_hours": 6,
            },
            {
                "id": "track_int_lang",
                "title": "Primary Language Fluency",
                "why_it_matters": "Debugging syntax quickly lets you focus mental energy on algorithmic logic during interviews.",
                "prerequisites": [],
                "learning_objective": "Read stdin, manipulate lists/maps/sets, sort with comparators, and handle strings cleanly in one primary language.",
                "suggested_practice": "Re-solve Stage 1 verified problems without referencing notes.",
                "estimated_hours": 3,
            },
            {
                "id": "track_int_cs",
                "title": "Core CS Essentials (OOP, DBMS, OS Basics)",
                "why_it_matters": "Foundational CS questions frequently accompany internship coding rounds.",
                "prerequisites": [],
                "learning_objective": "Explain basic OOP concepts, primary/foreign keys, SQL joins, and process vs thread differences.",
                "suggested_practice": "Keep a concise 1-page revision sheet for core definitions and trade-offs.",
                "estimated_hours": 4,
            },
            {
                "id": "track_int_git",
                "title": "Git, Testing & Debugging Workflow",
                "why_it_matters": "Teams value interns who write small, testable changes and diagnose bugs methodically.",
                "prerequisites": ["track_int_lang"],
                "learning_objective": "Use branches, clear commit messages, basic unit tests, and minimal reproducible examples.",
                "suggested_practice": "Write custom edge-case tests in Coding Practice for at least 3 problems.",
                "estimated_hours": 3,
            },
            {
                "id": "track_int_project",
                "title": "One Well-Documented Project",
                "why_it_matters": "A working, honestly documented project provides concrete evidence when formal experience is limited.",
                "prerequisites": ["track_int_git"],
                "learning_objective": "Explain what problem your project solves, one technical challenge, and how you tested it.",
                "suggested_practice": "Update your project README with architecture notes and screenshots.",
                "estimated_hours": 4,
            },
            {
                "id": "track_int_comm",
                "title": "Clear Problem Walkthroughs",
                "why_it_matters": "Thinking aloud about brute force, edge cases, and trade-offs makes collaboration easier to evaluate.",
                "prerequisites": ["track_int_dsa"],
                "learning_objective": "Practice stating assumptions, walking through a small example, and checking boundary inputs before finishing.",
                "suggested_practice": "Explain your solution aloud before running local practice tests.",
                "estimated_hours": 2,
            },
        ],
    },
}

TRACK_ROLE_SYNONYMS: List[Tuple[Tuple[str, ...], str]] = [
    (("quant", "trading", "low latency", "low-latency", "hft"), "quantitative_developer"),
    (("ml", "machine learning", "ai", "data scien", "deep learning", "nlp"), "ai_ml_engineer"),
    (("backend", "back-end", "api", "server", "django", "flask", "spring", "node"), "backend_engineer"),
    (("intern", "fresher", "new grad", "entry"), "swe_internship"),
]

# ---------------------------------------------------------------------------
# 2. Honest DSA Curriculum Map tied to actual verified problem metadata
# ---------------------------------------------------------------------------

DSA_CURRICULUM: List[Dict[str, Any]] = [
    {
        "id": "dsa_arrays_strings",
        "stage": 1,
        "stage_label": "Stage 1 — Foundations",
        "topic": "Arrays & Strings",
        "match_topics": ["Arrays", "Strings", "Scanning", "Modular Arithmetic"],
        "why_it_matters": "Nearly every coding problem builds on array indexing, boundary handling, and character processing.",
        "prerequisites": [],
        "learning_objective": "Iterate safely without off-by-one errors, handle empty/single-element inputs, and normalize strings cleanly.",
        "base_hours": 3,
        "track_relevance": ["software_engineer", "backend_engineer", "ai_ml_engineer", "quantitative_developer", "swe_internship"],
    },
    {
        "id": "dsa_prefix_sums",
        "stage": 2,
        "stage_label": "Stage 2 — Linear & Lookup Patterns",
        "topic": "Prefix Sums",
        "match_topics": ["Prefix Sum"],
        "why_it_matters": "Prefix sums turn repeated range/subarray sum queries from O(n) into O(1) lookups.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Build running totals, watch for 64-bit overflow, and combine prefix sums with hash maps for negative numbers.",
        "base_hours": 2,
        "track_relevance": ["software_engineer", "backend_engineer", "ai_ml_engineer", "quantitative_developer", "swe_internship"],
    },
    {
        "id": "dsa_hash_maps",
        "stage": 2,
        "stage_label": "Stage 2 — Linear & Lookup Patterns",
        "topic": "Hash Maps & Frequency Counting",
        "match_topics": ["Hash Map"],
        "why_it_matters": "Fast membership/complement lookups eliminate nested loops in data aggregation and lookup problems.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Apply complement maps, frequency tables, and tie-breaking rules while handling collisions/duplicates cleanly.",
        "base_hours": 3,
        "track_relevance": ["software_engineer", "backend_engineer", "ai_ml_engineer", "quantitative_developer", "swe_internship"],
    },
    {
        "id": "dsa_two_pointers",
        "stage": 2,
        "stage_label": "Stage 2 — Linear & Lookup Patterns",
        "topic": "Two Pointers",
        "match_topics": ["Two Pointers"],
        "why_it_matters": "In-place pointer scans solve symmetry, filtering, and sorted-sequence tasks with O(1) extra space.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Maintain converging or slow/fast pointer invariants without skipping valid characters or elements.",
        "base_hours": 2,
        "track_relevance": ["software_engineer", "backend_engineer", "swe_internship"],
    },
    {
        "id": "dsa_sliding_window",
        "stage": 2,
        "stage_label": "Stage 2 — Linear & Lookup Patterns",
        "topic": "Sliding Window",
        "match_topics": ["Sliding Window"],
        "why_it_matters": "Sliding windows solve contiguous substring/subarray optimization problems in linear time.",
        "prerequisites": ["dsa_hash_maps", "dsa_two_pointers"],
        "learning_objective": "Expand and shrink windows deterministically while tracking character/element validity invariants.",
        "base_hours": 3,
        "track_relevance": ["software_engineer", "backend_engineer", "quantitative_developer", "swe_internship"],
    },
    {
        "id": "dsa_binary_search",
        "stage": 3,
        "stage_label": "Stage 3 — Search & Monotonic Structures",
        "topic": "Binary Search",
        "match_topics": ["Binary Search"],
        "why_it_matters": "Logarithmic boundary search powers fast lookups over sorted data and monotonic decision spaces.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Write bug-free lower/upper-bound binary search handling duplicates and absent targets.",
        "base_hours": 2,
        "track_relevance": ["software_engineer", "backend_engineer", "ai_ml_engineer", "quantitative_developer", "swe_internship"],
    },
    {
        "id": "dsa_monotonic_stack",
        "stage": 3,
        "stage_label": "Stage 3 — Search & Monotonic Structures",
        "topic": "Monotonic Stack",
        "match_topics": ["Stack", "Monotonic Stack"],
        "why_it_matters": "Monotonic stacks find next-greater/smaller boundaries in O(n) amortized time instead of O(n^2).",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Maintain strict vs non-strict stack order and handle equal elements cleanly.",
        "base_hours": 3,
        "track_relevance": ["software_engineer", "backend_engineer", "quantitative_developer"],
    },
    {
        "id": "dsa_graph_bfs",
        "stage": 4,
        "stage_label": "Stage 4 — Graphs & Dynamic Programming",
        "topic": "Graph Traversal (BFS / Grid Shortest Path)",
        "match_topics": ["Graphs", "BFS", "Matrix"],
        "why_it_matters": "Unweighted shortest-path search and reachability apply to routing, dependencies, and grid problems.",
        "prerequisites": ["dsa_arrays_strings", "dsa_hash_maps"],
        "learning_objective": "Model grid/graph states, mark visited nodes on enqueue, and detect unreachable targets cleanly.",
        "base_hours": 3,
        "track_relevance": ["software_engineer", "backend_engineer", "ai_ml_engineer", "quantitative_developer"],
    },
    {
        "id": "dsa_dynamic_programming",
        "stage": 4,
        "stage_label": "Stage 4 — Graphs & Dynamic Programming",
        "topic": "Dynamic Programming",
        "match_topics": ["Dynamic Programming"],
        "why_it_matters": "DP decomposes overlapping subproblems systematically and teaches how to optimize O(n^2) solutions.",
        "prerequisites": ["dsa_binary_search", "dsa_arrays_strings"],
        "learning_objective": "Recognize subsequence state transitions and optimize Longest Increasing Subsequence to O(n log n).",
        "base_hours": 4,
        "track_relevance": ["software_engineer", "ai_ml_engineer", "quantitative_developer"],
    },
    # Explicitly labeled future/external study objectives (0 curated bank problems!)
    {
        "id": "dsa_trees_recursion",
        "stage": 5,
        "stage_label": "Stage 5 — Future / External Practice Objectives",
        "topic": "Trees & Recursion",
        "match_topics": [],
        "why_it_matters": "Hierarchical structures (ASTs, DOM, indexes, filesystems) rely on recursive DFS and level-order traversal.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Implement preorder/inorder/postorder traversals, BST invariants, and recursion base-case reasoning.",
        "base_hours": 4,
        "track_relevance": ["software_engineer", "backend_engineer", "swe_internship"],
        "external_only": True,
    },
    {
        "id": "dsa_heaps_pq",
        "stage": 5,
        "stage_label": "Stage 5 — Future / External Practice Objectives",
        "topic": "Heaps & Priority Queues",
        "match_topics": [],
        "why_it_matters": "Top-k queries, schedulers, and weighted shortest paths (Dijkstra) rely on O(log n) priority operations.",
        "prerequisites": ["dsa_binary_search"],
        "learning_objective": "Maintain bounded min/max heaps for streaming top-k selection and priority scheduling.",
        "base_hours": 3,
        "track_relevance": ["backend_engineer", "quantitative_developer", "software_engineer"],
        "external_only": True,
    },
    {
        "id": "dsa_greedy_backtracking",
        "stage": 5,
        "stage_label": "Stage 5 — Future / External Practice Objectives",
        "topic": "Greedy & Backtracking",
        "match_topics": [],
        "why_it_matters": "Interval scheduling and constrained search problems teach proof-of-choice and pruning strategies.",
        "prerequisites": ["dsa_arrays_strings"],
        "learning_objective": "Verify exchange arguments for greedy rules and bound exponential search with pruning.",
        "base_hours": 4,
        "track_relevance": ["software_engineer", "quantitative_developer"],
        "external_only": True,
    },
]

# Day distribution templates (never exceed weekly_hours * 60 minutes)
_INTENSITY_DAYS = {
    "light": ["Mon", "Wed", "Fri", "Sat"],
    "balanced": ["Mon", "Tue", "Thu", "Fri", "Sat"],
    "focused": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
}

_LEVEL_TIME_MULTIPLIER = {
    "unspecified": 1.0,
    "beginner": 1.25,
    "intermediate": 1.0,
    "advanced": 0.75,
}

DEFAULT_WEEKLY_HOURS = 6
DEFAULT_INTENSITY = "balanced"
DEFAULT_TRACK = "software_engineer"


# ---------------------------------------------------------------------------
# 3. Helpers
# ---------------------------------------------------------------------------

def infer_track_from_role(target_role: Optional[str]) -> Optional[str]:
    if not isinstance(target_role, str) or not target_role.strip():
        return None
    low = target_role.strip().lower()
    for keywords, track_id in TRACK_ROLE_SYNONYMS:
        if any(kw in low for kw in keywords):
            return track_id
    if any(kw in low for kw in ("software", "engineer", "developer")):
        return "software_engineer"
    return None


def _clean_items(values: Optional[List[str]]) -> List[str]:
    out: List[str] = []
    for raw in values or []:
        if isinstance(raw, str):
            t = raw.strip()
            if t and t.lower() != "not found":
                out.append(t)
    return out


def _matches_any_term(item_text: str, terms: List[str]) -> List[str]:
    low = item_text.lower()
    item_tokens = set(re.findall(r"[a-z0-9+#]+", low))
    hits: List[str] = []
    for term in terms:
        t = term.strip()
        if not t:
            continue
        tl = t.lower()
        t_tokens = set(re.findall(r"[a-z0-9+#]+", tl))
        if tl in low or (len(tl) >= 3 and t_tokens and t_tokens.issubset(item_tokens)):
            hits.append(t)
    return hits


def _safe_parse_date(raw: Optional[str]) -> Optional[date]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _make_custom_skill_id(track_id: str, title: str) -> str:
    digest = hashlib.sha256(f"{track_id}:{title.lower()}".encode("utf-8")).hexdigest()[:8]
    return f"custom_{digest}"


def normalize_stored_state(raw_state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Returns a safe normalized copy of session planner_state without mutating inputs."""
    src = raw_state if isinstance(raw_state, dict) else {}
    return {
        "schema_version": PLANNER_SCHEMA_VERSION,
        "profile": dict(src.get("profile")) if isinstance(src.get("profile"), dict) else {},
        "progress": dict(src.get("progress")) if isinstance(src.get("progress"), dict) else {},
        "recommendation_actions": (
            dict(src.get("recommendation_actions"))
            if isinstance(src.get("recommendation_actions"), dict)
            else {}
        ),
        "custom_track_skills": (
            dict(src.get("custom_track_skills"))
            if isinstance(src.get("custom_track_skills"), dict)
            else {}
        ),
        "hidden_default_skills": (
            dict(src.get("hidden_default_skills"))
            if isinstance(src.get("hidden_default_skills"), dict)
            else {}
        ),
        "last_recovery_strategy": src.get("last_recovery_strategy") or "redistribute_next_week",
        "updated_at": src.get("updated_at"),
    }


def build_effective_profile(
    stored_state: Dict[str, Any],
    assessment_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Merges user-provided preferences with read-only session-extracted resume
    context while keeping provenance explicit for EVERY single field.
    Never infers personal attributes from ambiguous resume data.
    """
    user_prof = stored_state.get("profile") or {}
    summary = assessment_summary if isinstance(assessment_summary, dict) else {}
    has_completed_resume = (
        summary.get("resume_status") == "completed"
        and not summary.get("resume_is_fallback")
        and not summary.get("resume_score_is_fallback")
        and summary.get("ats_score") is not None
    )

    session_role = summary.get("target_role") if has_completed_resume else None
    session_track = infer_track_from_role(session_role) if session_role else None
    session_strengths = _clean_items(summary.get("technical_skills")) if has_completed_resume else []
    session_gaps = _clean_items(summary.get("missing_skills")) if has_completed_resume else []
    session_seniority = summary.get("target_seniority") if has_completed_resume else None

    if user_prof.get("target_track") in CAREER_TRACK_IDS:
        effective_track = user_prof["target_track"]
        track_source = PROVENANCE_USER_PROVIDED
    elif session_track:
        effective_track = session_track
        track_source = PROVENANCE_SESSION_EXTRACTED
    else:
        effective_track = DEFAULT_TRACK
        track_source = "default_fallback"

    primary_language = user_prof.get("primary_language") or "unspecified"
    language_source = PROVENANCE_USER_PROVIDED if user_prof.get("primary_language") else "not_provided"

    experience_level = user_prof.get("experience_level") or "unspecified"
    experience_source = PROVENANCE_USER_PROVIDED if user_prof.get("experience_level") else "not_provided"

    user_strengths = _clean_items(user_prof.get("strengths"))
    user_weak_topics = _clean_items(user_prof.get("weak_topics"))

    raw_hours = user_prof.get("weekly_hours")
    if isinstance(raw_hours, int) and 1 <= raw_hours <= 40:
        weekly_hours = raw_hours
        hours_source = PROVENANCE_USER_PROVIDED
    else:
        weekly_hours = DEFAULT_WEEKLY_HOURS
        hours_source = "default_assumption"

    intensity = user_prof.get("intensity") or DEFAULT_INTENSITY
    intensity_source = PROVENANCE_USER_PROVIDED if user_prof.get("intensity") else "default_assumption"

    target_date = user_prof.get("target_date") or None
    target_date_source = PROVENANCE_USER_PROVIDED if target_date else "not_provided"

    missing_inputs: List[str] = []
    if not user_prof.get("target_track") and not session_track:
        missing_inputs.append("Target career track not selected (showing default Software Engineer track).")
    if experience_level == "unspecified":
        missing_inputs.append("Experience level not specified (using balanced effort estimates).")
    if not user_prof.get("weekly_hours"):
        missing_inputs.append(f"Weekly availability not set (planning conservatively within {DEFAULT_WEEKLY_HOURS} h/week).")
    if not user_weak_topics and not session_gaps:
        missing_inputs.append("No weak topics or analyzed resume skill gaps available yet; prioritizing foundational prerequisites first.")
    if primary_language == "unspecified":
        missing_inputs.append("Primary programming language not set (curated problems support JS, Python, C++, and Java).")

    return {
        "target_track": effective_track,
        "target_track_label": CAREER_TRACKS[effective_track]["label"],
        "primary_language": primary_language,
        "experience_level": experience_level,
        "weekly_hours": weekly_hours,
        "intensity": intensity,
        "target_date": target_date,
        "user_strengths": user_strengths,
        "user_weak_topics": user_weak_topics,
        "session_context": {
            "has_completed_resume": has_completed_resume,
            "target_role": session_role,
            "inferred_track": session_track,
            "target_seniority": session_seniority if session_seniority != "unspecified" else None,
            "extracted_skills": session_strengths,
            "extracted_gaps": session_gaps,
        },
        "field_provenance": {
            "target_track": track_source,
            "primary_language": language_source,
            "experience_level": experience_source,
            "strengths": PROVENANCE_USER_PROVIDED if user_strengths else (PROVENANCE_SESSION_EXTRACTED if session_strengths else "not_provided"),
            "weak_topics": PROVENANCE_USER_PROVIDED if user_weak_topics else (PROVENANCE_SESSION_EXTRACTED if session_gaps else "not_provided"),
            "weekly_hours": hours_source,
            "intensity": intensity_source,
            "target_date": target_date_source,
        },
        "missing_inputs": missing_inputs,
    }


def _build_dsa_roadmap(
    effective_profile: Dict[str, Any],
    progress_map: Dict[str, Dict[str, Any]],
    verified_problems: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    mult = _LEVEL_TIME_MULTIPLIER.get(effective_profile["experience_level"], 1.0)
    track = effective_profile["target_track"]
    lang = effective_profile["primary_language"]

    items: List[Dict[str, Any]] = []
    for node in DSA_CURRICULUM:
        matched_probs: List[Dict[str, Any]] = []
        match_set = {t.lower() for t in node["match_topics"]}
        if match_set:
            for prob in verified_problems:
                p_topics = {t.lower() for t in prob.get("topics", [])}
                overlap = sorted(t for t in prob.get("topics", []) if t.lower() in match_set)
                if p_topics & match_set:
                    matched_probs.append({
                        "problem_id": prob["problem_id"],
                        "title": prob["title"],
                        "difficulty": prob["difficulty"],
                        "expected_time": prob["expected_time"],
                        "expected_time_complexity": prob["expected_time_complexity"],
                        "public_test_count": prob["public_test_count"],
                        "provenance": "curated_verified",
                        "verification_status": prob["verification_status"],
                        "fit_reason": f"Exercises {', '.join(overlap)} ({prob['difficulty']}, {prob['expected_time_complexity']}) using {prob['public_test_count']} curated public tests.",
                    })

        # Keep status strictly self-reported (never auto-set from local practice)
        raw_prog = progress_map.get(node["id"]) or {}
        status = raw_prog.get("status") if raw_prog.get("status") in (
            "not_started", "in_progress", "self_reported_complete", "needs_revision"
        ) else "not_started"

        est_hours = max(1, round(node["base_hours"] * mult))
        if node.get("external_only") or not matched_probs:
            coverage_status = "insufficient_bank_coverage"
            coverage_note = (
                "Current verified problem bank (12 problems) has 0 exercises for this topic. "
                "Use external practice or custom local test cases until additional verified problems are added."
            )
            suggested_practice = "Review core theory and write your own custom practice tests in Coding Practice."
        elif len(matched_probs) == 1:
            coverage_status = "limited_coverage"
            coverage_note = "1 curated verified problem is currently available for this topic in the bank; supplement with additional practice for mastery."
            suggested_practice = f"Start with \"{matched_probs[0]['title']}\"" + (f" in {lang}" if lang != "unspecified" else "") + "."
        else:
            coverage_status = "supported"
            coverage_note = f"{len(matched_probs)} curated verified problems in the current bank exercise this topic."
            suggested_practice = f"Work through {len(matched_probs)} verified bank problems starting with \"{matched_probs[0]['title']}\" ({matched_probs[0]['difficulty']})."

        if status == "self_reported_complete":
            next_action = "Completed (self-reported). Revisit only if you mark it Needs Revision."
        elif matched_probs:
            next_action = f"Open Coding Practice and solve \"{matched_probs[0]['title']}\", then manually update status here."
        else:
            next_action = "Study this topic externally and track your progress manually here."

        items.append({
            "id": node["id"],
            "kind": "dsa_topic",
            "stage": node["stage"],
            "stage_label": node["stage_label"],
            "title": node["topic"],
            "topic": node["topic"],
            "why_it_matters": node["why_it_matters"],
            "prerequisites": list(node["prerequisites"]),
            "learning_objective": node["learning_objective"],
            "suggested_practice": suggested_practice,
            "recommended_problems": matched_probs,
            "coverage_status": coverage_status,
            "coverage_note": coverage_note,
            "estimated_hours": est_hours,
            "status": status,
            "status_provenance": PROVENANCE_SELF_REPORTED if status != "not_started" else "not_started",
            "note": raw_prog.get("note") or "",
            "recommended_next_action": next_action,
            "in_selected_track": track in node["track_relevance"],
            "search_text": f"{node['topic']} {' '.join(node['match_topics'])} {node['learning_objective']}",
        })
    return items


def _build_career_track(
    track_id: str,
    stored_state: Dict[str, Any],
    effective_profile: Dict[str, Any],
    progress_map: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    base_track = CAREER_TRACKS[track_id]
    hidden = set((stored_state.get("hidden_default_skills") or {}).get(track_id) or [])
    custom_list = list((stored_state.get("custom_track_skills") or {}).get(track_id) or [])
    mult = _LEVEL_TIME_MULTIPLIER.get(effective_profile["experience_level"], 1.0)

    skills: List[Dict[str, Any]] = []
    hidden_defaults: List[Dict[str, Any]] = []

    for sk in base_track["skills"]:
        if sk["id"] in hidden:
            hidden_defaults.append({"id": sk["id"], "title": sk["title"]})
            continue
        raw_prog = progress_map.get(sk["id"]) or {}
        status = raw_prog.get("status") if raw_prog.get("status") in (
            "not_started", "in_progress", "self_reported_complete", "needs_revision"
        ) else "not_started"
        skills.append({
            "id": sk["id"],
            "kind": "career_skill",
            "stage": 6,
            "stage_label": f"Career Track — {base_track['label']}",
            "title": sk["title"],
            "why_it_matters": sk["why_it_matters"],
            "prerequisites": list(sk["prerequisites"]),
            "learning_objective": sk["learning_objective"],
            "suggested_practice": sk["suggested_practice"],
            "estimated_hours": max(1, round(sk["estimated_hours"] * mult)),
            "status": status,
            "status_provenance": PROVENANCE_SELF_REPORTED if status != "not_started" else "not_started",
            "note": raw_prog.get("note") or "",
            "is_custom": False,
            "source": PROVENANCE_TRACK_DEFAULT,
            "in_selected_track": True,
            "recommended_next_action": (
                "Completed (self-reported)."
                if status == "self_reported_complete"
                else sk["suggested_practice"]
            ),
            "search_text": f"{sk['title']} {sk['why_it_matters']} {sk['learning_objective']}",
        })

    for csk in custom_list:
        cid = str(csk.get("id") or "")
        if not cid:
            continue
        raw_prog = progress_map.get(cid) or {}
        status = raw_prog.get("status") if raw_prog.get("status") in (
            "not_started", "in_progress", "self_reported_complete", "needs_revision"
        ) else "not_started"
        skills.append({
            "id": cid,
            "kind": "career_skill",
            "stage": 6,
            "stage_label": f"Career Track — {base_track['label']} (Custom)",
            "title": str(csk.get("title") or "Custom Skill"),
            "why_it_matters": str(csk.get("why_it_matters") or "User-added preparation goal."),
            "prerequisites": [],
            "learning_objective": f"Build practical fluency in {csk.get('title')}.",
            "suggested_practice": "Define concrete practice tasks and mark progress manually.",
            "estimated_hours": int(csk.get("estimated_hours") or 3),
            "status": status,
            "status_provenance": PROVENANCE_SELF_REPORTED if status != "not_started" else "not_started",
            "note": raw_prog.get("note") or "",
            "is_custom": True,
            "source": PROVENANCE_USER_PROVIDED,
            "in_selected_track": True,
            "recommended_next_action": (
                "Completed (self-reported)."
                if status == "self_reported_complete"
                else "Practice this custom goal and update your self-reported status when ready."
            ),
            "search_text": f"{csk.get('title', '')} {csk.get('why_it_matters', '')}",
        })

    return {
        "id": base_track["id"],
        "label": base_track["label"],
        "summary": base_track["summary"],
        "disclaimer": (
            "Illustrative skill areas only — not a guarantee of hiring eligibility, "
            "placement outcomes, salary, or employer-specific criteria."
        ),
        "skills": skills,
        "hidden_defaults": hidden_defaults,
    }


def _compute_recommendations(
    all_items: List[Dict[str, Any]],
    effective_profile: Dict[str, Any],
    actions_map: Dict[str, Dict[str, Any]],
    today: date,
) -> Dict[str, Any]:
    """
    Transparent, deterministic rule-based recommendation engine.
    Returns top 3 actionable items with exact signal breakdowns.
    Never invents readiness percentages or claims job readiness.
    """
    status_by_id = {it["id"]: it["status"] for it in all_items}
    title_by_id = {it["id"]: it["title"] for it in all_items}

    user_weak = effective_profile["user_weak_topics"]
    user_strengths = effective_profile["user_strengths"]
    sess_gaps = effective_profile["session_context"]["extracted_gaps"]
    target_d = _safe_parse_date(effective_profile["target_date"])
    urgent_deadline = bool(target_d and 0 <= (target_d - today).days <= 30)

    candidates: List[Dict[str, Any]] = []
    deferred: List[Dict[str, Any]] = []

    for it in all_items:
        item_id = it["id"]
        if it["status"] == "self_reported_complete":
            continue

        act = actions_map.get(item_id) or {}
        action_type = act.get("action")
        if action_type in ("dismiss", "postpone"):
            deferred.append({
                "id": item_id,
                "title": it["title"],
                "kind": it["kind"],
                "action": action_type,
                "reason": act.get("reason") or "",
            })
            continue

        unmet_prereqs = [
            p for p in it["prerequisites"]
            if p in status_by_id and status_by_id[p] != "self_reported_complete"
        ]

        priority = 0
        signals: List[Dict[str, Any]] = []
        reasons: List[str] = []

        weak_hits = _matches_any_term(it["search_text"], user_weak)
        if weak_hits:
            priority += 40
            signals.append({"signal": "user_weak_topic", "source": PROVENANCE_USER_PROVIDED, "weight": 40, "detail": ", ".join(weak_hits)})
            reasons.append(f"Matches topics you marked as difficult ({', '.join(weak_hits)})")

        gap_hits = _matches_any_term(it["search_text"], sess_gaps)
        if gap_hits:
            priority += 35
            signals.append({"signal": "session_missing_skill", "source": PROVENANCE_SESSION_EXTRACTED, "weight": 35, "detail": ", ".join(gap_hits)})
            reasons.append(f"Overlaps with skill gaps from your analyzed resume ({', '.join(gap_hits)})")

        if unmet_prereqs:
            priority -= 50
            unmet_names = [title_by_id.get(p, p) for p in unmet_prereqs]
            signals.append({"signal": "unmet_prerequisites", "source": "curriculum_graph", "weight": -50, "detail": ", ".join(unmet_names)})
            reasons.append(f"Complete prerequisite(s) first: {', '.join(unmet_names)}")
        else:
            priority += 25
            signals.append({"signal": "prerequisites_ready", "source": "curriculum_graph", "weight": 25, "detail": "All prerequisites clear"})

        if it.get("in_selected_track"):
            priority += 20
            signals.append({"signal": "target_track_alignment", "source": effective_profile["field_provenance"]["target_track"], "weight": 20, "detail": effective_profile["target_track_label"]})
            reasons.append(f"Core focus area for {effective_profile['target_track_label']}")

        if it["status"] == "needs_revision":
            priority += 18
            signals.append({"signal": "needs_revision", "source": PROVENANCE_SELF_REPORTED, "weight": 18, "detail": "Marked needs revision"})
            reasons.append("You flagged this topic for revision")
        elif it["status"] == "in_progress":
            priority += 15
            signals.append({"signal": "in_progress", "source": PROVENANCE_SELF_REPORTED, "weight": 15, "detail": "Already in progress"})
            reasons.append("Already in progress — finishing builds momentum")

        if urgent_deadline and it.get("stage", 6) <= 3:
            priority += 10
            signals.append({"signal": "upcoming_deadline", "source": PROVENANCE_USER_PROVIDED, "weight": 10, "detail": f"Target date {effective_profile['target_date']}"})
            reasons.append(f"Prioritized for your upcoming target date ({effective_profile['target_date']})")

        if it.get("coverage_status") == "insufficient_bank_coverage":
            priority -= 5
            signals.append({"signal": "external_practice_only", "source": "problem_bank_coverage", "weight": -5, "detail": "0 verified bank exercises"})

        strength_hits = _matches_any_term(it["search_text"], user_strengths)
        if strength_hits:
            priority -= 15
            signals.append({"signal": "user_strength", "source": PROVENANCE_USER_PROVIDED, "weight": -15, "detail": ", ".join(strength_hits)})
            reasons.append(f"Lowered priority because you listed strength in {', '.join(strength_hits)}")

        # Deterministic tie-breaking: priority DESC, stage ASC, id ASC
        if not reasons:
            reasons.append("Foundational ready-to-start learning objective with no unmet prerequisites")

        candidates.append({
            "id": it["id"],
            "title": it["title"],
            "kind": it["kind"],
            "stage": it.get("stage", 6),
            "estimated_hours": it["estimated_hours"],
            "status": it["status"],
            "priority": priority,
            "blocked_by_prerequisites": bool(unmet_prereqs),
            "unmet_prerequisites": [title_by_id.get(p, p) for p in unmet_prereqs],
            "reason": "; ".join(reasons) + ".",
            "signals": signals,
            "recommended_next_action": it["recommended_next_action"],
            "recommended_problems": it.get("recommended_problems", [])[:2],
        })

    candidates.sort(key=lambda c: (-c["priority"], c["stage"], c["id"]))
    top_recommendations = candidates[:3]

    return {
        "top_next_actions": top_recommendations,
        "deferred": deferred,
        "all_ranked_count": len(candidates),
        "missing_inputs": effective_profile["missing_inputs"],
        "readiness_score": None,
        "claims_job_ready": False,
        "methodology_note": (
            "Priority points are transparent deterministic rules (weak topics +40, resume gaps +35, "
            "ready prerequisites +25, track fit +20, revision +18, in-progress +15, <=30d deadline +10, "
            "unmet prereqs -50, declared strengths -15). They never predict hiring outcomes or invent a job-readiness score."
        ),
    }


def _build_weekly_plan(
    all_items: List[Dict[str, Any]],
    recommendations: Dict[str, Any],
    effective_profile: Dict[str, Any],
    actions_map: Dict[str, Dict[str, Any]],
    recovery_strategy: str,
) -> Dict[str, Any]:
    """
    Converts roadmap items into a calm, bounded weekly/daily plan that NEVER
    schedules more minutes than `weekly_hours * 60`.
    """
    weekly_hours = int(effective_profile["weekly_hours"])
    weekly_minutes_budget = weekly_hours * 60
    intensity = effective_profile["intensity"]
    days = _INTENSITY_DAYS.get(intensity, _INTENSITY_DAYS["balanced"])
    per_session_cap = max(30, weekly_minutes_budget // len(days))

    if recovery_strategy == "keep_light":
        effective_budget = max(60, int(weekly_minutes_budget * 0.75))
    else:
        effective_budget = weekly_minutes_budget

    item_by_id = {it["id"]: it for it in all_items}
    completed_tasks = [
        {"id": it["id"], "title": it["title"], "kind": it["kind"], "status_provenance": PROVENANCE_SELF_REPORTED}
        for it in all_items
        if it["status"] == "self_reported_complete"
    ]
    postponed_tasks = [
        {
            "id": d["id"],
            "title": d["title"],
            "kind": d["kind"],
            "action": d["action"],
            "reason": d["reason"],
            "estimated_hours": item_by_id.get(d["id"], {}).get("estimated_hours", 2),
        }
        for d in recommendations["deferred"]
    ]

    # Order active tasks: ready recommendations first, then remaining incomplete non-deferred items
    active_pool: List[Dict[str, Any]] = []
    seen_ids = set()
    for rec in recommendations["top_next_actions"]:
        it = item_by_id.get(rec["id"])
        if it and not rec["blocked_by_prerequisites"]:
            active_pool.append(it)
            seen_ids.add(it["id"])
    for it in sorted(
        [x for x in all_items if x["status"] != "self_reported_complete" and x["id"] not in seen_ids and x["id"] not in actions_map],
        key=lambda x: (x.get("stage", 6), x["id"]),
    ):
        active_pool.append(it)

    scheduled: List[Dict[str, Any]] = []
    upcoming_milestones: List[Dict[str, Any]] = []
    minutes_used = 0
    day_idx = 0

    for it in active_pool:
        if minutes_used >= effective_budget or day_idx >= len(days):
            upcoming_milestones.append({
                "id": it["id"],
                "title": it["title"],
                "stage_label": it["stage_label"],
                "estimated_hours": it["estimated_hours"],
            })
            continue

        remaining = effective_budget - minutes_used
        raw_need_min = max(30, int(it["estimated_hours"]) * 60)
        alloc_min = min(per_session_cap, remaining, raw_need_min)
        if alloc_min < 30:
            upcoming_milestones.append({
                "id": it["id"],
                "title": it["title"],
                "stage_label": it["stage_label"],
                "estimated_hours": it["estimated_hours"],
            })
            continue

        scheduled.append({
            "session_index": day_idx,
            "day": f"Session {day_idx + 1}",
            "is_today": day_idx == 0,
            "id": it["id"],
            "title": it["title"],
            "kind": it["kind"],
            "allocated_minutes": alloc_min,
            "total_estimated_hours": it["estimated_hours"],
            "status": it["status"],
            "next_action": it["recommended_next_action"],
        })
        minutes_used += alloc_min
        day_idx += 1

    today_tasks = [t for t in scheduled if t["is_today"]]
    recovery_options = [
        {
            "strategy": "redistribute_next_week",
            "label": "Redistribute within weekly budget",
            "description": "Keeps completed work intact and fits upcoming sessions inside your normal weekly hour cap without piling up overdue tasks.",
        },
        {
            "strategy": "keep_light",
            "label": "Temporarily lighten next week (75%)",
            "description": "Reduces planned load to 75% of your weekly budget so you can recover calmly without burnout or streak pressure.",
        },
        {
            "strategy": "restore_postponed",
            "label": "Restore postponed/dismissed items",
            "description": "Moves postponed tasks back into the candidate queue so the planner can re-prioritize them cleanly.",
        },
    ]

    return {
        "weekly_hours_configured": weekly_hours,
        "budget_minutes": effective_budget,
        "allocated_minutes": minutes_used,
        "within_budget": minutes_used <= weekly_minutes_budget,
        "intensity": intensity,
        "recovery_strategy": recovery_strategy,
        "today_tasks": today_tasks,
        "this_week_goals": scheduled,
        "completed_tasks": completed_tasks,
        "missed_or_postponed_tasks": postponed_tasks,
        "upcoming_milestones": upcoming_milestones[:6],
        "recovery_options": recovery_options,
        "calm_guidance": (
            "Missed or postponed tasks are never marked complete and never stack into an overdue backlog. "
            "Adjust your weekly hours, lighten intensity, or change your target date anytime."
        ),
    }


def _build_evidence_summary(assessment_summary: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    s = assessment_summary if isinstance(assessment_summary, dict) else {}
    has_resume = (
        s.get("resume_status") == "completed"
        and not s.get("resume_is_fallback")
        and not s.get("resume_score_is_fallback")
        and s.get("ats_score") is not None
    )
    has_interview = (
        s.get("interview_status") == "completed"
        and not s.get("interview_is_provisional")
        and s.get("interview_score") is not None
    )
    has_coding_review = (
        s.get("coding_status") == "completed"
        and not s.get("coding_is_provisional")
        and s.get("coding_score") is not None
    )

    return {
        "self_reported_progress": {
            "provenance": PROVENANCE_SELF_REPORTED,
            "label": "Self-Reported Progress",
            "description": "Items you manually mark In Progress, Complete, or Needs Revision. Never alters official assessment scores.",
        },
        "browser_local_practice": {
            "provenance": PROVENANCE_BROWSER_LOCAL_UNTRUSTED,
            "label": "Browser-Local Practice (Client-Side · Untrusted)",
            "description": "JS/Python/C++/Java runs inside your isolated browser runner. Displayed locally for review only; never completes milestones or changes server scores.",
            "server_trusted": False,
        },
        "resume_assessment": {
            "available": has_resume,
            "score": s.get("ats_score") if has_resume else None,
            "provenance": PROVENANCE_SERVER_VERIFIED if has_resume else "not_available",
            "label": "Deterministic Resume Match" if has_resume else "No completed resume analysis yet",
        },
        "mock_interview": {
            "available": has_interview,
            "score": s.get("interview_score") if has_interview else None,
            "provenance": PROVENANCE_AI_EVALUATED if has_interview else "not_available",
            "label": "AI-Evaluated Rubric Interview" if has_interview else "No completed mock interview yet",
        },
        "coding_static_review": {
            "available": has_coding_review,
            "score": s.get("coding_score") if has_coding_review else None,
            "provenance": PROVENANCE_AI_STATIC_REVIEW if has_coding_review else "not_available",
            "label": "AI Static Code Review (NOT hidden-test execution)" if has_coding_review else "No completed AI static code review yet",
        },
        "server_verified_dsa_grading": {
            "available": False,
            "provenance": "unavailable",
            "label": "Server-Verified Assessment (Unavailable in this version)",
        },
    }


def get_valid_item_ids(stored_state: Dict[str, Any], track_id: str) -> set:
    valid = {node["id"] for node in DSA_CURRICULUM}
    for tid, track in CAREER_TRACKS.items():
        for sk in track["skills"]:
            valid.add(sk["id"])
        for csk in (stored_state.get("custom_track_skills") or {}).get(tid) or []:
            cid = csk.get("id")
            if isinstance(cid, str):
                valid.add(cid)
    return valid


def build_planner_state(
    raw_stored_state: Optional[Dict[str, Any]],
    assessment_summary: Optional[Dict[str, Any]] = None,
    *,
    today: Optional[date] = None,
    problems_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Main deterministic entrypoint. Produces the complete roadmap, career track,
    recommendations, weekly plan, and provenance summary with zero AI/network calls.
    """
    ref_today = today or date.today()
    stored = normalize_stored_state(raw_stored_state)
    effective_profile = build_effective_profile(stored, assessment_summary)

    listing = (
        list_verified_problems(problems_dir=problems_dir)
        if problems_dir is not None
        else list_verified_problems()
    )
    verified_problems = listing.get("problems", [])

    progress_map = stored["progress"]
    actions_map = stored["recommendation_actions"]

    dsa_items = _build_dsa_roadmap(effective_profile, progress_map, verified_problems)
    active_track = _build_career_track(effective_profile["target_track"], stored, effective_profile, progress_map)
    all_items = dsa_items + active_track["skills"]

    recommendations = _compute_recommendations(all_items, effective_profile, actions_map, ref_today)
    weekly_plan = _build_weekly_plan(
        all_items,
        recommendations,
        effective_profile,
        actions_map,
        stored["last_recovery_strategy"],
    )

    dsa_complete = sum(1 for x in dsa_items if x["status"] == "self_reported_complete")
    track_complete = sum(1 for x in active_track["skills"] if x["status"] == "self_reported_complete")

    return {
        "schema_version": PLANNER_SCHEMA_VERSION,
        "generated_by": "deterministic_rules_v1",
        "ai_provider_called": False,
        "zero_cost": True,
        "storage_disclosure": (
            "Preferences and self-reported progress are stored in your isolated server session "
            "(absolute 24-hour lifetime from session creation or reset; activity does not extend this deadline) and never modify official assessment scores. "
            "No resume/career data is uploaded externally by this planner."
        ),
        "available_tracks": [
            {"id": tid, "label": CAREER_TRACKS[tid]["label"], "summary": CAREER_TRACKS[tid]["summary"]}
            for tid in CAREER_TRACK_IDS
        ],
        "problem_bank_summary": {
            "total_verified": listing.get("total_verified", len(verified_problems)),
            "catalogue_version": listing.get("catalogue_version"),
            "disclaimer": (
                "The current verified bank contains 12 original problems across core topics. "
                "Topics without verified problems are marked explicitly as future/external practice objectives."
            ),
        },
        "profile": effective_profile,
        "dsa_roadmap": dsa_items,
        "career_track": active_track,
        "recommendations": recommendations,
        "weekly_plan": weekly_plan,
        "progress_summary": {
            "dsa_total": len(dsa_items),
            "dsa_self_reported_complete": dsa_complete,
            "track_total": len(active_track["skills"]),
            "track_self_reported_complete": track_complete,
            "overall_provenance": PROVENANCE_SELF_REPORTED,
        },
        "evidence_summary": _build_evidence_summary(assessment_summary),
        "custom_skill_id_helper": None,
    }


def make_custom_skill_record(track_id: str, title: str, why_it_matters: Optional[str], estimated_hours: Optional[int]) -> Dict[str, Any]:
    return {
        "id": _make_custom_skill_id(track_id, title),
        "title": title,
        "why_it_matters": why_it_matters or "User-added skill objective tailored to your preparation goal.",
        "estimated_hours": int(estimated_hours or 3),
        "source": PROVENANCE_USER_PROVIDED,
    }
