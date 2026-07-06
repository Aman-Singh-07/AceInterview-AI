# Software Requirements Specification (SRS)
## Project Name: AceInterview AI
**Document Version:** 1.0
**Project Context:** IBM SkillsBuild AICTE Internship

---

### 1. Executive Summary
AceInterview AI is an enterprise-grade, AI-driven interview preparation platform designed to bridge the gap between academic learning and industry readiness. Leveraging the power of IBM Granite models via IBM Watsonx.ai, and integrated with IBM BOB for code review, this system provides a comprehensive, end-to-end simulated interview experience. By analyzing candidate resumes and simulating both technical and HR interview rounds, AceInterview AI delivers actionable feedback, identifies specific skill gaps, and generates personalized learning roadmaps, ultimately enhancing a candidate's employability.

### 2. Problem Statement
Job candidates, particularly fresh graduates and placement-seeking students, often struggle with the transition from theoretical knowledge to practical interview scenarios. Existing platforms either provide generic, static question banks or lack deep, contextual evaluation of both verbal responses and functional code. There is a critical need for an intelligent system that can tailor the interview experience to an individual's specific background (via their resume) and provide expert-level, real-time feedback on both logical reasoning and coding proficiency.

### 3. Objectives
* **Automated Profiling:** Accurately parse and analyze PDF resumes to extract candidate skills, experience, and domain focus.
* **Dynamic Simulation:** Generate highly personalized HR, technical, and coding interview questions based on the candidate's profile using IBM Granite.
* **Intelligent Evaluation:** Assess candidate responses for accuracy, depth, and relevance.
* **Advanced Code Review:** Utilize IBM BOB to evaluate submitted coding solutions, providing syntax debugging, optimization suggestions, and logical corrections.
* **Actionable Feedback:** Synthesize interview performance to identify precise skill gaps and formulate a targeted, step-by-step learning roadmap.

### 4. Stakeholders
* **Primary Users:** Students, freshers, and experienced professionals preparing for job interviews.
* **Administrators/Mentors:** Academic staff or placement cells monitoring student readiness.
* **Sponsors:** IBM SkillsBuild and AICTE (overseeing the project's educational and technical standards).
* **Development Team:** Software architects, AI engineers, and UI/UX designers building the platform.

### 5. Functional Requirements
* **FR-1 Resume Processing:** The system shall accept standard PDF file uploads and extract text utilizing optical/text parsing libraries.
* **FR-2 Skill Extraction:** The system shall utilize NLP/LLMs to map extracted text against industry-standard skill taxonomies.
* **FR-3 Question Generation:** The system shall generate a minimum of 3 HR and 3 Technical questions specifically tailored to the extracted skills.
* **FR-4 Coding Challenge Module:** The system shall present dynamic coding problems corresponding to the user's stated programming proficiencies.
* **FR-5 Code Evaluation & Debugging:** The system shall send user-submitted code to IBM BOB, returning structured feedback encompassing bug identification, logic flaws, and optimization hints.
* **FR-6 Performance Scoring:** The system shall evaluate text/verbal responses using IBM Granite, assigning a proficiency score and qualitative feedback.
* **FR-7 Roadmap Generation:** Post-interview, the system shall aggregate performance data to generate a prioritized, module-based learning roadmap.

### 6. Non-Functional Requirements
* **NFR-1 Scalability:** The backend (Python Flask) must handle concurrent API requests to IBM Watsonx asynchronously to prevent bottlenecking.
* **NFR-2 Latency:** AI question generation and evaluation responses should return within 3-5 seconds to maintain conversational flow.
* **NFR-3 Security:** Uploaded resumes (PDFs) must be temporarily stored in memory or immediately purged from the server after parsing to ensure data privacy.
* **NFR-4 Usability:** The user interface (Bootstrap) must be fully responsive, ensuring accessibility across desktop and mobile devices.
* **NFR-5 Accuracy:** RAG implementations using FAISS must maintain a high retrieval accuracy to ensure LLM context is strictly limited to accepted coding standards and interview best practices.

### 7. Assumptions
* Users will upload resumes in standard, text-readable PDF formats (not scanned images).
* IBM Watsonx.ai and IBM BOB API endpoints will remain stable and accessible throughout the development and deployment lifecycle.
* Users possess a stable internet connection capable of handling continuous asynchronous requests.

### 8. Constraints
* **Model Lock-in:** The system is constrained to utilizing IBM Granite models and IBM BOB, preventing the substitution of third-party LLMs for core logic.
* **Timeline:** The project must be developed, tested, and documented within the strict timeframe of the AICTE internship schedule.
* **Compute Limits:** Reliance on free-tier or educational-tier IBM cloud resources may impose rate limits on API calls.

### 9. User Personas
* **Rahul (The Fresher):** Final-year B.Tech student needing to translate academic projects into strong interview answers. Lacks confidence in HR rounds.
* **Priya (The Coder):** Preparing for product-based company technical rounds. Needs rigorous algorithmic challenges and specific, line-by-line code review to optimize her logic.
* **Arjun (The Career Transitioner):** Experienced QA engineer moving to a full-stack role. Needs the AI to recognize his existing experience while aggressively testing his newly acquired development skills.

### 10. User Stories
* *As a user, I want to upload my PDF resume so that the system understands my current skill set without manual entry.*
* *As a user, I want to receive tailored coding questions so that I can practice problems relevant to the jobs I am applying for.*
* *As a user, I want my submitted code reviewed by IBM BOB so that I can learn industry-standard debugging and optimization techniques.*
* *As a user, I want a post-interview learning roadmap so that I know exactly which topics to study before my real interview.*

### 11. Use Cases
* **UC-01: Initialization:** User uploads a resume; system parses it and displays a recognized skill profile.
* **UC-02: HR Interview:** System asks behavioral questions; user types responses; system scores the STAR (Situation, Task, Action, Result) format alignment.
* **UC-03: Technical Interview:** System generates a coding problem; user inputs code; system queries IBM BOB; system displays debugged code and optimization tips.
* **UC-04: Debrief:** User completes the session; system aggregates FAISS retrieved data and LLM evaluations to render a final dashboard and roadmap.

### 12. Module Breakdown
* **Module 1: User Interface (UI):** Built with HTML/CSS and Bootstrap for responsive design.
* **Module 2: Application Server:** Python Flask routing, state management, and API bridging.
* **Module 3: Document Processing:** PDF ingestion and text normalization engine.
* **Module 4: Orchestration Engine:** LangChain managing prompt templates, LLM chains, and context passing.
* **Module 5: Knowledge Retrieval (RAG):** FAISS vector database storing coding standards, interview patterns, and HR rubrics.
* **Module 6: Evaluation & Feedback:** Integration layers specifically for IBM Watsonx.ai (Granite) and IBM BOB.

### 13. High-Level Architecture
1.  **Client Tier:** Web browser rendering Bootstrap UI.
2.  **Application Tier:** Python Flask server exposing RESTful APIs.
3.  **Orchestration Tier:** LangChain routing requests to either the RAG subsystem or directly to the LLMs.
4.  **Data/Retrieval Tier:** FAISS vector store providing semantic context.
5.  **Cognitive Tier:** IBM Watsonx.ai (hosting Granite models for NLP/generation) and IBM BOB (for code-specific evaluation).

### 14. Technology Justification
* **IBM Granite & Watsonx.ai:** Provides enterprise-grade, secure, and highly capable generative AI models tailored for business and technical logic.
* **IBM BOB:** Specifically optimized for code analysis, offering superior contextual debugging compared to generic text LLMs.
* **Python Flask:** Lightweight, unopinionated micro-framework ideal for rapidly building AI middleware and APIs without unnecessary overhead.
* **Bootstrap:** Ensures a clean, professional, and accessible user interface with minimal front-end development time.
* **LangChain & FAISS:** Essential for orchestrating complex AI workflows and grounding the LLM's responses in factual, retrieved context (RAG) to prevent hallucination.

### 15. Risks
* **Risk:** Hallucinations by the LLM providing incorrect technical feedback.
    * *Mitigation:* Strict prompt engineering, temperature control, and grounding responses heavily via the FAISS vector database.
* **Risk:** IBM API rate limiting causing application timeouts.
    * *Mitigation:* Implement exponential backoff, retry logic, and caching of common responses.
* **Risk:** Poor resume parsing leading to irrelevant question generation.
    * *Mitigation:* Implement a fallback UI allowing the user to manually edit or confirm extracted skills before the interview starts.

### 16. Future Scope
* Integration of WebRTC for live audio/video interview analysis (sentiment and tone).
* Implementation of user accounts and PostgreSQL database to track progress over multiple sessions.
* Creation of a mock-interviewer voice using Text-to-Speech (TTS) models.
* Peer-to-peer interview mode facilitated by the AI.