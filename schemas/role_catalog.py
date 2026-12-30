"""
schemas/role_catalog.py

Data-driven role catalog, canonical skill aliases, strict non-equivalence
guards, transferable technology families, and competency keyword sets for
deterministic Phase 3C scoring.

Version: ROLE_CATALOG_VERSION = "roles-v1.1".
No universal Docker/Kubernetes/AWS/Microservices requirement is forced onto
general software engineering roles.
"""

import re
from typing import Dict, List, Set, Tuple

# Canonical skill alias normalization (lowercase keys -> canonical display name).
# Strict distinctions preserved:
#   java != javascript
#   react != react native
#   c != c++ != c# != objective-c
#   node.js != javascript (related, tracked separately)
# Overly broad English words ("rest", "spring", "shell") removed to prevent false hits.
SKILL_ALIASES: Dict[str, str] = {
    "py": "Python",
    "python": "Python",
    "python3": "Python",
    "java": "Java",
    "core java": "Java",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "es6": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "c": "C",
    "c language": "C",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    "objective-c": "Objective-C",
    "objc": "Objective-C",
    ".net": ".NET",
    "dotnet": ".NET",
    "asp.net": ".NET",
    "go": "Go",
    "golang": "Go",
    "rust": "Rust",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "dart": "Dart",
    "ruby": "Ruby",
    "php": "PHP",
    "scala": "Scala",
    "r": "R",
    "sql": "SQL",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "sqlite": "SQLite",
    "mssql": "SQL Server",
    "sql server": "SQL Server",
    "oracle": "Oracle",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "redis": "Redis",
    "dynamodb": "DynamoDB",
    "cassandra": "Cassandra",
    "elasticsearch": "Elasticsearch",
    "flask": "Flask",
    "django": "Django",
    "fastapi": "FastAPI",
    "spring boot": "Spring Boot",
    "spring framework": "Spring Boot",
    "spring mvc": "Spring Boot",
    "node": "Node.js",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "express": "Express.js",
    "express.js": "Express.js",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "react native": "React Native",
    "next.js": "Next.js",
    "nextjs": "Next.js",
    "vue": "Vue.js",
    "vue.js": "Vue.js",
    "angular": "Angular",
    "flutter": "Flutter",
    "html": "HTML",
    "html5": "HTML",
    "css": "CSS",
    "css3": "CSS",
    "tailwind": "Tailwind CSS",
    "tailwind css": "Tailwind CSS",
    "bootstrap": "Bootstrap",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "restful": "REST APIs",
    "restful api": "REST APIs",
    "restful apis": "REST APIs",
    "graphql": "GraphQL",
    "grpc": "gRPC",
    "git": "Git",
    "github": "Git",
    "gitlab": "Git",
    "linux": "Linux",
    "bash": "Bash",
    "shell scripting": "Bash",
    "shell script": "Bash",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "terraform": "Terraform",
    "ansible": "Ansible",
    "helm": "Helm",
    "prometheus": "Prometheus",
    "grafana": "Grafana",
    "jenkins": "Jenkins",
    "ci/cd": "CI/CD",
    "github actions": "CI/CD",
    "aws": "AWS",
    "amazon web services": "AWS",
    "azure": "Azure",
    "gcp": "GCP",
    "google cloud": "GCP",
    "pytest": "Testing",
    "junit": "Testing",
    "jest": "Testing",
    "selenium": "Testing",
    "cypress": "Testing",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "keras": "TensorFlow",
    "xgboost": "XGBoost",
    "matplotlib": "Data Visualization",
    "seaborn": "Data Visualization",
    "tableau": "Tableau",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "excel": "Excel",
    "spark": "Apache Spark",
    "apache spark": "Apache Spark",
    "airflow": "Airflow",
    "kafka": "Kafka",
    "langchain": "LLM Frameworks",
    "transformers": "Transformers",
    "hugging face": "Transformers",
    "huggingface": "Transformers",
    "opencv": "OpenCV",
    "nlp": "NLP",
    "rag": "RAG",
    "wireshark": "Wireshark",
    "burp suite": "Burp Suite",
    "nmap": "Nmap",
    "metasploit": "Metasploit",
    "owasp": "OWASP",
    "siem": "SIEM",
    "splunk": "SIEM",
    "oauth": "OAuth",
    "jwt": "JWT",
    "android": "Android",
    "ios": "iOS",
    "dsa": "Data Structures & Algorithms",
    "data structures": "Data Structures & Algorithms",
    "algorithms": "Data Structures & Algorithms",
}

# Transferable sibling families (earn 0.75x when a SPECIFIC sibling is requested,
# 1.0x when the family/group itself is requested). Never equate Java/JavaScript or React/React Native.
TRANSFERABLE_FAMILIES: Dict[str, Set[str]] = {
    "relational_db": {"PostgreSQL", "MySQL", "SQLite", "SQL Server", "Oracle"},
    "python_web": {"Flask", "Django", "FastAPI"},
    "cloud_platform": {"AWS", "Azure", "GCP"},
    "frontend_spa": {"React", "Vue.js", "Angular"},
    "nosql_db": {"MongoDB", "DynamoDB", "Cassandra"},
    "dl_framework": {"PyTorch", "TensorFlow"},
    "bi_tool": {"Tableau", "Power BI"},
    "js_runtime_lang": {"JavaScript", "TypeScript"},
    "ci_tool": {"CI/CD", "Jenkins"},
    "monitoring": {"Prometheus", "Grafana"},
    "mobile_cross": {"React Native", "Flutter"},
}

# Maps canonical skill -> family keys it belongs to.
SKILL_TO_FAMILIES: Dict[str, Set[str]] = {}
for _fam, _members in TRANSFERABLE_FAMILIES.items():
    for _m in _members:
        SKILL_TO_FAMILIES.setdefault(_m, set()).add(_fam)


def canonicalize_skill(name: str) -> str:
    if not isinstance(name, str):
        return ""
    cleaned = name.strip()
    if not cleaned:
        return ""
    return SKILL_ALIASES.get(cleaned.lower(), cleaned)


# Case-sensitive and prefix-collision-safe token regexes for short/ambiguous
# or prefix-colliding skills so English prose ("report", "go to market", "C.",
# "R&D", lowercase "r") and distinct sibling skills ("Objective-C" vs "C",
# "React Native" vs "React") never produce false credit.
_AMBIGUOUS_SKILL_REGEXES: Dict[str, re.Pattern] = {
    "r": re.compile(r"(?<![A-Za-z0-9_+#.])R(?![A-Za-z0-9_+#&.])"),
    "c": re.compile(r"(?<![A-Za-z0-9_+#.\-])C(?![A-Za-z0-9_+#.])"),
    "go": re.compile(r"(?<![A-Za-z0-9_+#.])(?:Go|Golang)(?![A-Za-z0-9_+#])"),
    "react": re.compile(r"(?<![A-Za-z0-9_+#.])react(?!\s+native\b)(?![A-Za-z0-9_+#])", re.IGNORECASE),
    "reactjs": re.compile(r"(?<![A-Za-z0-9_+#.])reactjs(?!\s+native\b)(?![A-Za-z0-9_+#])", re.IGNORECASE),
    "react.js": re.compile(r"(?<![A-Za-z0-9_+#.])react\.js(?!\s+native\b)(?![A-Za-z0-9_+#])", re.IGNORECASE),
}

_LANGUAGE_EQUIVALENCE_CLASS: Set[str] = {
    "Python", "Java", "Go", "C", "C++", "C#", "Rust", "Ruby", "PHP",
    "JavaScript", "TypeScript", "Node.js", "Scala", "Kotlin", "Swift", "Dart", "R",
}


def build_skill_match_regex(term: str) -> re.Pattern:
    """
    Boundary-aware, deterministic skill matcher handling symbolic names
    (C++, C#, .NET, Node.js, CI/CD) and short/ambiguous names (R, C, Go).
    """
    raw = (term or "").strip()
    low = raw.lower()
    if low in _AMBIGUOUS_SKILL_REGEXES:
        return _AMBIGUOUS_SKILL_REGEXES[low]
    escaped = re.escape(low)
    return re.compile(rf"(?<![a-z0-9_+#.]){escaped}(?![a-z0-9_+#])", re.IGNORECASE)


def skills_share_category(skill_a: str, skill_b: str) -> bool:
    """True when two canonical skills belong to the same transferable family or language class."""
    ca = canonicalize_skill(skill_a)
    cb = canonicalize_skill(skill_b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    if SKILL_TO_FAMILIES.get(ca, set()) & SKILL_TO_FAMILIES.get(cb, set()):
        return True
    if ca in _LANGUAGE_EQUIVALENCE_CLASS and cb in _LANGUAGE_EQUIVALENCE_CLASS:
        return True
    return False


_COMP_PAT_CACHE: Dict[str, re.Pattern] = {}


def pattern_matches_text(pattern: str, text: str) -> bool:
    """Word-start-safe competency matcher preventing hits like 'eda' inside 'metadata'."""
    if not pattern or not text:
        return False
    rx = _COMP_PAT_CACHE.get(pattern)
    if rx is None:
        # Short acronyms (<= 4 chars) require strict boundaries on both sides.
        if len(pattern) <= 4 and pattern.isalpha():
            rx = re.compile(rf"(?<![a-z0-9]){re.escape(pattern)}(?![a-z0-9])", re.IGNORECASE)
        else:
            rx = re.compile(rf"(?<![a-z0-9]){re.escape(pattern)}", re.IGNORECASE)
        _COMP_PAT_CACHE[pattern] = rx
    return bool(rx.search(text))


# Distinct, disjoint non-tool engineering competency keyword patterns (Category 3: 20 pts).
# Excludes standalone tool names and avoids cross-competency phrase overlap.
COMPETENCY_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "algorithmic_problem_solving": ("algorithm", "big-o", "o(n", "time complexity", "space complexity", "dynamic programming", "graph traversal", "sliding window", "binary search", "competitive programming", "leetcode", "codeforces"),
    "data_structures": ("data structure", "hash map", "hashmap", "binary tree", "min-heap", "max-heap", "trie", "linked list", "priority queue"),
    "oop_design": ("object-oriented", "oop", "solid principles", "design pattern", "abstraction", "encapsulation", "polymorphism", "modular architecture"),
    "debugging_profiling": ("debug", "root cause", "troubleshoot", "profiled", "profiling", "memory leak", "performance bottleneck"),
    "testing_quality": ("unit test", "integration test", "end-to-end test", "e2e test", "automated test", "tdd", "test coverage", "regression test"),
    "api_design": ("api design", "restful api", "rest api", "endpoint", "pagination", "rate limit", "api versioning", "openapi", "swagger", "webhook"),
    "data_modeling": ("schema design", "database schema", "relational schema", "sql schema", "data model", "normalization", "normalized schema", "erd", "foreign key", "schema migration"),
    "query_optimization": ("query optim", "database index", "sql index", "composite index", "explain analyze", "n+1 query", "slow query", "execution plan"),
    "auth_security": ("authentication", "authorization", "jwt auth", "oauth2", "rbac", "csrf", "xss", "input validation", "secure coding", "password hash"),
    "concurrency_async": ("concurren", "multithread", "async worker", "asyncio", "thread-safe", "mutex", "semaphore", "worker pool", "race condition", "task queue"),
    "caching_perf": ("caching", "cache invalidation", "redis cache", "ttl", "cdn", "throughput", "p95 latency", "p99 latency", "response latency"),
    "reliability_ops": ("retry backoff", "idempoten", "circuit breaker", "fault toleran", "graceful shutdown", "health check", "monitoring", "alerting", "structured logging", "uptime"),
    "ui_accessibility": ("responsive design", "accessibility", "a11y", "aria", "wcag", "cross-browser", "mobile-first", "semantic html", "state management"),
    "frontend_perf": ("core web vitals", "bundle size", "code splitting", "lazy load", "tree shaking", "hydration", "virtualized list", "lighthouse"),
    "data_cleaning_eda": ("data cleaning", "missing value", "exploratory data", "eda", "feature engineering", "outlier", "preprocessing", "imputation"),
    "stats_experimentation": ("hypothesis test", "a/b test", "p-value", "statistical", "confidence interval", "regression analysis", "variance analysis"),
    "ml_evaluation": ("cross-validation", "precision", "recall", "f1 score", "f1-score", "roc-auc", "confusion matrix", "overfitting", "bias-variance"),
    "ml_deployment": ("model serving", "inference latency", "quantization", "onnx", "batch prediction", "model drift", "evaluation pipeline", "prompt engineering", "hallucination"),
    "iac_automation": ("infrastructure as code", "provisioning", "build automation", "deployment pipeline", "rollback", "blue-green", "canary deployment"),
    "security_analysis": ("vulnerability", "threat model", "penetration test", "pentest", "incident response", "access control", "security audit", "least privilege", "risk assessment", "system hardening", "encryption"),
    "mobile_lifecycle": ("app lifecycle", "activity lifecycle", "offline support", "push notification", "battery optimization", "app store", "play store", "async storage"),
    "version_control_collab": ("code review", "pull request", "git branching", "agile", "scrum", "technical documentation", "mentored", "collaborat"),
}

# Seniority expectations (used cleanly by Category 2 — never penalizes interns for missing full-time YOE).
DEFAULT_SENIORITY_EXPECTATIONS = {
    "intern": {
        "accepts_academic_projects": True,
        "requires_fulltime_exp": False,
        "target_items": 2,
        "values_architecture_leadership": False,
    },
    "entry_level": {
        "accepts_academic_projects": True,
        "requires_fulltime_exp": False,
        "target_items": 2,
        "values_architecture_leadership": False,
    },
    "junior": {
        "accepts_academic_projects": True,
        "requires_fulltime_exp": False,
        "target_items": 2,
        "values_architecture_leadership": False,
    },
    "mid_level": {
        "accepts_academic_projects": False,
        "requires_fulltime_exp": True,
        "target_items": 2,
        "values_architecture_leadership": True,
    },
    "senior": {
        "accepts_academic_projects": False,
        "requires_fulltime_exp": True,
        "target_items": 3,
        "values_architecture_leadership": True,
    },
    "unspecified": {
        "accepts_academic_projects": True,
        "requires_fulltime_exp": False,
        "target_items": 2,
        "values_architecture_leadership": False,
    },
}

# 15 role definitions (core_skill_groups are alternative/equivalent groups so multiple
# valid stacks score fairly without hardcoding Docker/Kubernetes/AWS onto general roles).
ROLE_CATALOG: Dict[str, dict] = {
    "software_engineer": {
        "role_id": "software_engineer",
        "display_name": "Software Engineer",
        "aliases": ["swe", "sde", "sde i", "sde 1", "software developer", "generalist software engineer"],
        "core_skill_groups": [
            {"label": "Core Programming Language", "skills": ["Python", "Java", "C++", "C#", "Go", "JavaScript", "TypeScript"]},
            {"label": "Database / Storage Fundamentals", "skills": ["SQL", "PostgreSQL", "MySQL", "SQLite", "MongoDB", "SQL Server", "Oracle"]},
            {"label": "Version Control", "skills": ["Git"]},
            {"label": "Algorithms & Data Structures", "skills": ["Data Structures & Algorithms"]},
        ],
        "preferred_skills": ["Testing", "Linux", "REST APIs", "CI/CD", "Docker", "Redis"],
        "core_competencies": ["algorithmic_problem_solving", "data_structures", "oop_design", "debugging_profiling", "testing_quality", "version_control_collab"],
    },
    "backend_developer": {
        "role_id": "backend_developer",
        "display_name": "Backend Developer",
        "aliases": ["backend engineer", "back-end developer", "api developer", "server engineer", "solutions engineer"],
        "core_skill_groups": [
            {"label": "Backend Language", "skills": ["Python", "Java", "Go", "Node.js", "C#", "Rust", "PHP", "Ruby"]},
            {"label": "Web / API Framework", "skills": ["Flask", "Django", "FastAPI", "Spring Boot", "Express.js", ".NET"]},
            {"label": "Relational or NoSQL Database", "skills": ["PostgreSQL", "MySQL", "SQLite", "SQL Server", "Oracle", "SQL", "MongoDB"]},
            {"label": "API Development", "skills": ["REST APIs", "GraphQL", "gRPC"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Redis", "Testing", "Docker", "CI/CD", "Linux", "Kafka", "AWS", "GCP", "Azure"],
        "core_competencies": ["api_design", "data_modeling", "query_optimization", "auth_security", "concurrency_async", "caching_perf", "reliability_ops", "testing_quality"],
    },
    "frontend_developer": {
        "role_id": "frontend_developer",
        "display_name": "Frontend Developer",
        "aliases": ["frontend engineer", "front-end developer", "ui developer", "web developer"],
        "core_skill_groups": [
            {"label": "Core Web Language", "skills": ["JavaScript", "TypeScript"]},
            {"label": "Markup & Styling", "skills": ["HTML", "CSS", "Tailwind CSS", "Bootstrap"]},
            {"label": "Frontend Framework", "skills": ["React", "Vue.js", "Angular", "Next.js"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Testing", "REST APIs", "GraphQL", "CI/CD"],
        "core_competencies": ["ui_accessibility", "frontend_perf", "api_design", "testing_quality", "debugging_profiling", "version_control_collab"],
    },
    "full_stack_developer": {
        "role_id": "full_stack_developer",
        "display_name": "Full Stack Developer",
        "aliases": ["fullstack developer", "full-stack engineer", "full stack engineer"],
        "core_skill_groups": [
            {"label": "Frontend Language & Styling", "skills": ["JavaScript", "TypeScript", "HTML", "CSS"]},
            {"label": "Frontend Framework", "skills": ["React", "Vue.js", "Angular", "Next.js"]},
            {"label": "Backend Language/Runtime", "skills": ["Python", "Node.js", "Java", "C#", "Go"]},
            {"label": "Database", "skills": ["PostgreSQL", "MySQL", "SQLite", "MongoDB", "SQL"]},
            {"label": "API Integration", "skills": ["REST APIs", "GraphQL"]},
        ],
        "preferred_skills": ["Git", "Testing", "Flask", "Django", "FastAPI", "Express.js", "Spring Boot", "Redis", "Docker", "CI/CD"],
        "core_competencies": ["api_design", "ui_accessibility", "data_modeling", "auth_security", "testing_quality", "debugging_profiling"],
    },
    "java_developer": {
        "role_id": "java_developer",
        "display_name": "Java Developer",
        "aliases": ["java engineer", "java backend developer", "spring boot developer"],
        "core_skill_groups": [
            {"label": "Java Language", "skills": ["Java"]},
            {"label": "Java Framework", "skills": ["Spring Boot"]},
            {"label": "Relational Database", "skills": ["PostgreSQL", "MySQL", "Oracle", "SQL Server", "SQL"]},
            {"label": "API Development", "skills": ["REST APIs", "GraphQL", "gRPC"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Testing", "Kafka", "Redis", "Docker", "CI/CD", "Linux", "AWS"],
        "core_competencies": ["oop_design", "api_design", "data_modeling", "concurrency_async", "testing_quality", "debugging_profiling"],
    },
    "python_developer": {
        "role_id": "python_developer",
        "display_name": "Python Developer",
        "aliases": ["python engineer", "python backend developer"],
        "core_skill_groups": [
            {"label": "Python Language", "skills": ["Python"]},
            {"label": "Python Framework or Toolkit", "skills": ["Flask", "Django", "FastAPI", "Pandas", "NumPy"]},
            {"label": "Database", "skills": ["PostgreSQL", "MySQL", "SQLite", "SQL", "MongoDB"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["REST APIs", "Testing", "Redis", "Linux", "Docker", "CI/CD", "Airflow"],
        "core_competencies": ["oop_design", "api_design", "testing_quality", "debugging_profiling", "data_modeling", "version_control_collab"],
    },
    "data_analyst": {
        "role_id": "data_analyst",
        "display_name": "Data Analyst",
        "aliases": ["business analyst", "bi analyst", "analytics engineer"],
        "core_skill_groups": [
            {"label": "Query Language", "skills": ["SQL", "PostgreSQL", "MySQL", "SQL Server", "Oracle"]},
            {"label": "Analysis Tool", "skills": ["Python", "R", "Excel", "Pandas"]},
            {"label": "Visualization / BI", "skills": ["Tableau", "Power BI", "Data Visualization"]},
        ],
        "preferred_skills": ["NumPy", "Git", "Airflow", "Apache Spark"],
        "core_competencies": ["data_cleaning_eda", "stats_experimentation", "data_modeling", "query_optimization", "version_control_collab"],
    },
    "data_scientist": {
        "role_id": "data_scientist",
        "display_name": "Data Scientist",
        "aliases": ["applied scientist", "data science engineer"],
        "core_skill_groups": [
            {"label": "Programming Language", "skills": ["Python", "R"]},
            {"label": "Data Manipulation", "skills": ["Pandas", "NumPy", "SQL"]},
            {"label": "Machine Learning Library", "skills": ["scikit-learn", "XGBoost", "PyTorch", "TensorFlow"]},
            {"label": "Visualization", "skills": ["Data Visualization", "Tableau", "Power BI"]},
        ],
        "preferred_skills": ["Apache Spark", "Git", "PostgreSQL", "NLP", "AWS", "GCP", "Azure"],
        "core_competencies": ["data_cleaning_eda", "stats_experimentation", "ml_evaluation", "data_modeling", "version_control_collab"],
    },
    "ml_engineer": {
        "role_id": "ml_engineer",
        "display_name": "Machine Learning Engineer",
        "aliases": ["machine learning engineer", "ml eng", "deep learning engineer"],
        "core_skill_groups": [
            {"label": "Programming Language", "skills": ["Python", "C++"]},
            {"label": "ML / DL Framework", "skills": ["PyTorch", "TensorFlow", "scikit-learn", "XGBoost"]},
            {"label": "Data Stack", "skills": ["NumPy", "Pandas", "SQL"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Docker", "Linux", "REST APIs", "FastAPI", "Flask", "OpenCV", "NLP", "Transformers", "AWS", "GCP", "CI/CD"],
        "core_competencies": ["data_cleaning_eda", "ml_evaluation", "ml_deployment", "stats_experimentation", "testing_quality", "debugging_profiling"],
    },
    "ai_engineer": {
        "role_id": "ai_engineer",
        "display_name": "AI Engineer",
        "aliases": ["ai/ml engineer", "genai engineer", "llm engineer", "generative ai engineer"],
        "core_skill_groups": [
            {"label": "Programming Language", "skills": ["Python", "TypeScript", "JavaScript"]},
            {"label": "AI / ML Stack", "skills": ["PyTorch", "TensorFlow", "Transformers", "NLP", "RAG", "LLM Frameworks", "scikit-learn"]},
            {"label": "API / Integration", "skills": ["REST APIs", "FastAPI", "Flask", "Node.js"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["PostgreSQL", "Redis", "Docker", "Testing", "CI/CD", "AWS", "GCP", "Azure"],
        "core_competencies": ["ml_evaluation", "ml_deployment", "api_design", "testing_quality", "auth_security", "reliability_ops"],
    },
    "devops_engineer": {
        "role_id": "devops_engineer",
        "display_name": "DevOps Engineer",
        "aliases": ["site reliability engineer", "sre", "platform engineer", "build and release engineer"],
        "core_skill_groups": [
            {"label": "OS & Scripting", "skills": ["Linux", "Bash", "Python", "Go"]},
            {"label": "CI/CD Automation", "skills": ["CI/CD", "Jenkins"]},
            {"label": "Containers", "skills": ["Docker"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Kubernetes", "Terraform", "Ansible", "Helm", "Prometheus", "Grafana", "AWS", "Azure", "GCP"],
        "core_competencies": ["iac_automation", "reliability_ops", "auth_security", "debugging_profiling", "concurrency_async", "version_control_collab"],
    },
    "cloud_engineer": {
        "role_id": "cloud_engineer",
        "display_name": "Cloud Engineer",
        "aliases": ["cloud architect", "cloud infrastructure engineer", "aws engineer", "azure engineer", "gcp engineer"],
        "core_skill_groups": [
            {"label": "Cloud Platform", "skills": ["AWS", "Azure", "GCP"]},
            {"label": "OS & Scripting", "skills": ["Linux", "Python", "Bash", "Go"]},
            {"label": "Infrastructure as Code", "skills": ["Terraform", "Ansible"]},
            {"label": "Containers / Orchestration", "skills": ["Docker", "Kubernetes"]},
        ],
        "preferred_skills": ["CI/CD", "Git", "Prometheus", "Grafana", "Helm", "SQL", "Redis"],
        "core_competencies": ["iac_automation", "reliability_ops", "auth_security", "caching_perf", "debugging_profiling", "version_control_collab"],
    },
    "cybersecurity_analyst": {
        "role_id": "cybersecurity_analyst",
        "display_name": "Cybersecurity Analyst",
        "aliases": ["security analyst", "infosec analyst", "security engineer", "soc analyst", "application security engineer"],
        "core_skill_groups": [
            {"label": "Security Fundamentals", "skills": ["OWASP", "SIEM", "Wireshark", "Burp Suite", "Nmap", "Metasploit"]},
            {"label": "Operating Systems", "skills": ["Linux", "Bash"]},
            {"label": "Scripting / Languages", "skills": ["Python", "SQL", "Go", "C"]},
        ],
        "preferred_skills": ["AWS", "Azure", "GCP", "Docker", "Git", "CI/CD", "OAuth", "JWT"],
        "core_competencies": ["security_analysis", "auth_security", "debugging_profiling", "reliability_ops", "version_control_collab"],
    },
    "mobile_developer": {
        "role_id": "mobile_developer",
        "display_name": "Mobile Application Developer",
        "aliases": ["mobile developer", "android developer", "ios developer", "flutter developer", "react native developer"],
        "core_skill_groups": [
            {"label": "Mobile Language / Stack", "skills": ["Kotlin", "Java", "Swift", "Dart", "Flutter", "React Native", "Android", "iOS"]},
            {"label": "API Integration", "skills": ["REST APIs", "GraphQL"]},
            {"label": "Version Control", "skills": ["Git"]},
        ],
        "preferred_skills": ["Testing", "SQLite", "CI/CD", "TypeScript", "JavaScript"],
        "core_competencies": ["mobile_lifecycle", "ui_accessibility", "api_design", "testing_quality", "debugging_profiling", "version_control_collab"],
    },
    "custom": {
        "role_id": "custom",
        "display_name": "Other / Custom",
        "aliases": [],
        "core_skill_groups": [],
        "preferred_skills": [],
        "core_competencies": [],
    },
}

UPLOAD_ROLE_CHOICES: List[Tuple[str, str]] = [
    (meta["role_id"], meta["display_name"])
    for meta in ROLE_CATALOG.values()
]
