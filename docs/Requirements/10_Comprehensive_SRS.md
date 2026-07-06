# Software Requirements Analysis (SRA)
**Project:** AceInterview AI
**Document Version:** 1.0 (MVP)

---

## 1. Functional Requirements (FR)

**FR-1: Resume Upload & Parsing**
* The system shall allow users to upload their resume in PDF format.
* The system shall extract key text including Name, Education, Skills, Experience, and Projects.

**FR-2: AI Resume Analysis**
* The system shall analyze the parsed resume to identify the candidate's core domain, strong competencies, and missing technologies based on industry standards.

**FR-3: Dynamic Interview Generation**
* The system shall utilize IBM Granite to generate a customized set of HR, Technical, and Behavioral questions based on the resume analysis.

**FR-4: Interactive Coding Interview**
* The system shall generate algorithmic coding challenges aligned with the user's domain (e.g., Data Structures and Algorithms).
* The system shall accept user-submitted code in standard languages (like Java, Python, or C++).

**FR-5: IBM BOB Code Review**
* The system shall transmit user code to IBM BOB for real-time evaluation.
* The system shall return detailed feedback, including syntax debugging, time/space complexity analysis, and optimization strategies.

**FR-6: Comprehensive Answer Evaluation**
* The system shall evaluate textual or simulated verbal responses against industry benchmarks for correctness, technical depth, and communication clarity.

**FR-7: Skill Gap Analysis**
* The system shall compare the candidate's demonstrated performance and resume against standard job role expectations to highlight specific technical deficits.

**FR-8: Personalized Learning Roadmap**
* The system shall generate a structured 30/60/90-day learning plan to address the identified skill gaps.

**FR-9: Performance Dashboard**
* The system shall display a unified dashboard summarizing the Interview Score, Resume Score, Coding Performance, and the recommended Roadmap.

---

## 2. Non-Functional Requirements (NFR)

* **NFR-1 Performance:** API calls to IBM Watsonx.ai and IBM BOB must return responses within 5 seconds to maintain conversational fluidity.
* **NFR-2 Scalability:** The Python Flask backend must be stateless to allow for horizontal scaling and handling multiple concurrent interview sessions.
* **NFR-3 Security:** Uploaded PDF files must be parsed in memory and discarded immediately. API keys for IBM services must be strictly managed via environment variables.
* **NFR-4 Usability:** The Bootstrap UI must achieve a Google Lighthouse accessibility score of 90+ and be fully responsive on mobile, tablet, and desktop viewports.
* **NFR-5 Reliability:** The system shall implement robust fallback mechanisms (e.g., graceful error messages) if the LangChain orchestration or FAISS retrieval fails.

---

## 3. User Stories

* **US-1:** As a job seeker, I want to upload my PDF resume so that the system can automatically configure an interview tailored to my specific background.
* **US-2:** As a candidate preparing for technical rounds, I want to submit my code to IBM BOB so that I can receive expert-level debugging and optimization advice.
* **US-3:** As a student preparing for placements, I want a detailed breakdown of my skill gaps so that I know exactly what to focus on before the real interview.
* **US-4:** As an interviewee, I want to see a comprehensive dashboard of my performance so that I can track my readiness objectively.

---

## 4. Use Cases

**UC-01: End-to-End Mock Interview**
* **Actor:** Candidate
* **Precondition:** User is on the web interface with a valid PDF resume.
* **Main Flow:**
    1. Actor uploads the resume.
    2. System parses and analyzes the document.
    3. System presents a tailored technical question.
    4. Actor inputs their answer/code.
    5. System routes code to IBM BOB and text to Granite.
    6. System displays the evaluated score and a customized learning roadmap.

**UC-02: Code Optimization Review**
* **Actor:** Candidate
* **Precondition:** User is in the coding module.
* **Main Flow:**
    1. Actor submits a brute-force solution to an algorithmic problem.
    2. System queries IBM BOB.
    3. System returns the optimized code, highlighting improvements in Big-O time complexity.

---

## 5. Acceptance Criteria (Given / When / Then)

* **Resume Upload:**
    * *Given* a user has selected a standard PDF resume, *When* they click upload, *Then* the system must extract and display the identified skills within 10 seconds.
* **Code Review:**
    * *Given* a user submits a Java solution with a logical flaw, *When* the code is processed by IBM BOB, *Then* the system must output the specific line number of the error and suggest a corrected implementation.
* **Roadmap Generation:**
    * *Given* a user scores below 50% on a specific technology, *When* the interview concludes, *Then* the dashboard must feature a 30-day learning module specifically targeting that technology.

---

## 6. Assumptions

* Candidates will upload resumes that contain machine-readable text (not purely scanned images).
* IBM Watsonx.ai and IBM BOB API endpoints will maintain standard uptime and backwards compatibility.
* The target deployment environment (e.g., IBM Cloud) supports Flask and standard Python scientific libraries (FAISS).

---

## 7. Constraints

* **Time Restriction:** The MVP must be fully functional and documented within the timeline of the internship.
* **Resource Limits:** API usage is constrained by the tier limits provided by IBM SkillsBuild; therefore, prompt optimization and payload minimization are strictly required.
* **Scope Lock:** The V1 release will strictly exclude user authentication, database persistence, and video/audio processing to ensure delivery of core features.

---

## 8. Risks & Mitigation

| Risk ID | Description | Impact | Mitigation Strategy |
| :--- | :--- | :--- | :--- |
| **R-01** | LLM Hallucination during technical evaluation | High | Utilize LangChain and FAISS (RAG) to ground the Granite model's responses strictly in validated coding concepts. |
| **R-02** | IBM API Rate Limiting | Medium | Implement exponential backoff and retry logic in the Flask backend. |
| **R-03** | Poor PDF text extraction | Medium | Use robust libraries (like `PyMuPDF` or `pdfplumber`) and provide a UI for users to manually correct extracted skills if needed. |

---

## 9. Requirement Traceability Matrix (RTM)

| Req ID | Description | Associated User Story | Test Strategy / Acceptance |
| :--- | :--- | :--- | :--- |
| **FR-1** | Resume Upload & Parsing | US-1 | Upload valid PDF; verify extracted text matches source. |
| **FR-3** | Question Generation | US-1, US-3 | Trigger generation; verify 3 distinct question types appear. |
| **FR-5** | IBM BOB Code Review | US-2 | Submit known buggy code; verify BOB identifies the specific bug. |
| **FR-8** | Learning Roadmap | US-3 | Complete session with intentional errors; verify roadmap addresses those errors. |
| **FR-9** | Performance Dashboard | US-4 | Complete full flow; verify UI renders all score components correctly. |

---

## 10. Glossary

* **FAISS (Facebook AI Similarity Search):** A library used for efficient similarity search and clustering of dense vectors, utilized here to retrieve relevant technical context.
* **LangChain:** A framework for developing applications powered by language models, used for orchestrating prompts and RAG workflows.
* **IBM Watsonx.ai:** The enterprise AI platform providing access to the Granite foundation models for text generation and evaluation.
* **IBM BOB:** A specialized AI capability tuned for code review, debugging, and software engineering tasks.
* **RAG (Retrieval-Augmented Generation):** An AI framework that improves the quality of LLM responses by grounding the model on external sources of knowledge.