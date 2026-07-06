# API Flow

**1. Upload Resume**
POST `/upload` ➔ Resume Parser ➔ Granite ➔ Response

**2. Generate Interview**
POST `/generate` ➔ Granite ➔ Questions

**3. Submit Code**
POST `/coding` ➔ IBM BOB ➔ Feedback

**4. Generate Roadmap**
POST `/roadmap` ➔ Granite ➔ Learning Plan