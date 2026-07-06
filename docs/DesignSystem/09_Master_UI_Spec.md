# Enterprise UI/UX Specification: AceInterview AI
**Role:** Senior Product Designer & Frontend Architect

## 1. Design System Overview
The AceInterview AI design system is built on a "Dark Neo-Corporate" aesthetic. It leverages high contrast for readability, utilizing deep slate backgrounds punctuated by vibrant IBM Blue and status-indicator accents. The goal is to make the user feel they are interacting with a high-end, premium AI system.

## 2. Accessibility Recommendations
* **Contrast Ratios:** Ensure all text passes WCAG AA standards (4.5:1 ratio). Gray secondary text (`#C6C6C6`) against the dark background (`#0F172A`) is specifically chosen to pass this.
* **Focus States:** Custom highly visible focus rings (using the IBM Blue accent) on all form inputs and buttons for keyboard navigation.
* **Aria Labels:** All icon-only buttons (like download or close) must have descriptive `aria-label` attributes.

## 3. Recommended Bootstrap 5 Components
To accelerate development, we will heavily utilize:
* `Card`: For wrapping dashboard metrics and feature highlights.
* `Grid (Row/Col)`: For all layout structuring.
* `Offcanvas`: For mobile navigation.
* `Progress`: For the Skill Gap Meter and Roadmap timeline.
* `Modal`: For confirming destructive actions (e.g., "Are you sure you want to end the interview?").
* `Badge`: For displaying individual skills parsed from the resume.

## 4. Screen-by-Screen Specifications

### Screen 1: Landing Page
* **Hero Section:** Two-column layout. Left column contains a bold `h1` ("Prepare Smarter..."), a descriptive paragraph, and a large primary CTA button. Right column features a subtle, floating abstract tech illustration or the "System Online" status card.
* **Features:** A 3x2 grid of Cards. Each card has a top-aligned icon (Lucide), a bold title, and 2 lines of descriptive text. Hovering lifts the card by 4px (`translateY`).
* **Tech Stack:** A horizontal, scrolling marquee or evenly spaced flex-row of grayscale logos (Flask, LangChain, IBM) that turn full-color on hover.

### Screen 2: Resume Upload
* **Layout:** Centered, single-column focus layout.
* **Upload Area:** A large dashed-border dropzone (`border-2 border-dashed border-secondary`). Background turns slightly lighter on `dragover`. Includes a cloud-upload icon and text: "Drag & Drop PDF or Browse".
* **Role Input:** A sleek Bootstrap `form-floating` input below the dropzone for selecting the target role.

### Screen 3: Analysis Dashboard
* **Top Ribbon:** Candidate Name, Target Role, and a global "Interview Readiness Score" (Circular progress indicator).
* **Main Grid:**
    * Left Column (66%): "Identified Skills" displayed as a wrap-flex container of Bootstrap Badges.
    * Right Column (33%): "Missing Skills" highlighted in warning/danger colors.
* **Action Bar:** Sticky bottom or top right buttons to proceed to "Start HR Interview" or "Start Tech Interview".

### Screen 4: Interview Chat
* **Layout:** A messaging-app interface.
* **AI Messages:** Aligned left, gray background (`#1E293B`), with a small AI avatar.
* **User Input:** Aligned right, blue background (`#0F62FE`).
* **Input Area:** Fixed at the bottom of the screen. A `textarea` that auto-expands, coupled with a "Send" icon button.

### Screen 5: Coding Review Page
* **Layout:** Split-screen (Desktop).
    * **Left Pane (40%):** Problem description, constraints, and examples.
    * **Right Pane (60%):** A code editor (using a library like CodeMirror or Ace Editor themed to dark mode).
* **Feedback Overlay:** When "Review Code" is clicked, an offcanvas panel slides in from the right or a modal pops up detailing IBM BOB's analysis (Bugs found, Big-O complexity, optimized code snippet in a `<pre><code>` block).

### Screen 6: Learning Roadmap
* **Layout:** A vertical timeline layout.
* **Nodes:** Three major milestones (30, 60, 90 days). Each node expands into a card detailing specific topics to study, directly tied to the missing skills identified in the dashboard.
* **Styling:** Use a vertical left-border with circular indicators to represent the timeline path.

### Screen 7: Final Report Page
* **Header:** "Interview Debrief" with a primary button to "Download PDF".
* **Summary:** 3 large stat blocks (HR Score, Tech Score, Code Quality).
* **Detailed Breakdown:** Accordion style (`Bootstrap Accordion`). Clicking a section (e.g., "Communication") reveals specific quotes from the user's answers and Granite's constructive feedback.