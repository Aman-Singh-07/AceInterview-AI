# Non-Functional Requirements

* **Performance:** Resume analysis must complete under 10 seconds.
* **Reliability:** System should gracefully recover from API failures.
* **Security:** API keys must be securely stored in `.env` and never committed.
* **Scalability:** Modular architecture to allow future expansion.
* **Usability:** UI must be mobile responsive (Bootstrap).
* **Availability:** 99% uptime during the presentation/demo phase.
* **Maintainability:** Strict separation of modules (Flask routes vs AI logic).
* **Compatibility:** Fully functional on Chrome, Edge, and Firefox.
* **Portability:** Containerized or easily deployable on IBM Cloud.