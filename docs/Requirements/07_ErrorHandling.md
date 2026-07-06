# Error Handling Strategy

| Error Case | System Response / Fallback |
| :--- | :--- |
| **Resume missing** | Show: *"Please upload a PDF."* |
| **Unsupported format** | Show: *"Only PDF format is accepted."* |
| **IBM API Failure** | Show: *"Service temporarily unavailable. Please try again later."* |
| **Internet Failure** | Show: *"Connection unavailable. Please check your network."* |
| **Empty Resume (Image/Scanned)**| Show: *"No readable text detected. Please upload a text-based PDF."* |