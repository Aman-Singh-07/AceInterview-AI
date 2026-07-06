# System Architecture

## Product Description
AceInterview AI is an AI-powered interview preparation platform that analyzes a candidate's resume, understands their target job role, generates personalized interview questions, evaluates responses, performs coding review using IBM BOB, identifies skill gaps, and creates a structured learning roadmap using IBM Granite models.

## Core Workflow
User ➔ Upload Resume ➔ Resume Parser ➔ Resume Analyzer ➔ Target Role Selection ➔ Granite ➔ Interview Questions ➔ User Answers ➔ Evaluation ➔ IBM BOB (Coding) ➔ Skill Gap Analysis ➔ Roadmap ➔ Dashboard ➔ Download Report

## Overall Architecture
```text
                 +-----------------------+
                 |      Web Browser      |
                 +-----------+-----------+
                             |
                     HTML / CSS / JS
                             |
                     Flask Application
                             |
         ----------------------------------------
         |              |            |          |
 Resume Parser     Granite AI     IBM BOB     FAISS
         |              |            |          |
         ----------------------------------------
                             |
                      Result Generator
                             |
                      Performance Dashboard