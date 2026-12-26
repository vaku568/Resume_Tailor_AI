<<<<<<< HEAD
# Resume Tailor Agentic AI System — Version 2.1

A production-structured, human-in-the-loop **five-agent** Resume Tailoring application built with **Python**, **Streamlit**, **LangGraph**, **Pydantic**, **Google Gemini API (`google-genai`)**, **PyMuPDF**, **python-docx**, **ReportLab**, and **SQLite**.

> **Core Principle:** AI analyzes, tailors (without fabricating facts), optionally checks quality, and evaluates ATS alignment — while the **human retains complete control** over manual editing, feedback, and final approval.

---

## Five-Agent Architecture

| Agent | Responsibility | Required? |
|---|---|---|
| **Agent 1 — Resume Analyzer** | Extracts structured JSON (contact info, technical/soft skills, experience, education, projects, certifications, structure, missing info). | Yes |
| **Agent 2 — Job Description Analyzer** | Extracts job title, qualifications, mandatory vs preferred skills, ATS keywords, and importance-classified requirements. | Yes |
| **Agent 3 — Resume Tailoring Agent** | Aligns resume to JD **without fabricating** facts, skills, or certifications. Accepts editing instructions strictly as directives. | Yes |
| **Agent 4 — Quality Checker** | Audits grammar, spelling, accuracy, clarity, tone, unsupported claims, repetition, keyword stuffing, and formatting. | **Optional** (Run or Skip) |
| **Agent 5 — Advanced ATS Evaluator** | Runs **only after human approval & freeze**. Combines Custom Python ATS Engine + optional Affinda/RChilli adapters + optional Gemini qualitative check. | Yes (Post-Approval) |

---

## Workflow

```text
User Upload (PDF/DOCX) + Job Description
  ↓
Document Processing (PyMuPDF / python-docx + validation)
  ↓
Agent 1 (Resume Analyzer)  +  Agent 2 (JD Analyzer)   [parallel LangGraph fan-out]
  ↓
Agent 3 (Resume Tailoring — non-fabricating)
  ↓
Initial Resume Review [HITL interrupt]
  ├── Manual section edits / separate instructions → Agent 3 revision loop
  ├── Run Optional Gemini QC (Agent 4) → Human Final Review
  └── Skip QC → Human Final Review
  ↓
Human-in-the-Loop Final Review [HITL interrupt]
  ├── Request Revision (within MAX_REVISIONS limit) → Agent 3 → Final Review
  └── Approve → FREEZE Resume (unique APR-XXXXXXXX ID + SHA-256 hash)
  ↓
Agent 5 (Custom Python ATS + optional external APIs + optional Gemini assessment)
  ↓
Clean ATS-Friendly DOCX & PDF Generation (ONLY approved content)
  ↓
Download
```

---

## Strict Data Separation & Security

1. **Secrets in Environment Only:** `GEMINI_API_KEY` and `GEMINI_MODEL` are read solely from environment / local `.env`. Never hardcoded, never shown in the UI, and automatically redacted from logs.
2. **Comments Isolated from Resume:** `TailoredResume` (Structure A) and `user_feedback` (Structure B) are stored in separate state keys and separate SQLite tables (`draft_versions` vs `user_feedback`).
3. **Clean Exports:** DOCX and PDF generators accept **only** `TailoredResume`. Comments, instructions, QC notes, approval notes, and logs cannot leak into downloaded files.
4. **Post-Approval Gate:** Agent 5 refuses to run unless a frozen `ApprovalRecord` exists.
5. **Upload Validation:** Extension allowlist (`.pdf`, `.docx`), size limit (`MAX_UPLOAD_SIZE_MB`), magic-byte signature verification, and automatic temporary file cleanup.

---

## Local Setup

### 1. Create a Virtual Environment & Install Dependencies

```powershell
cd C:\Users\Administrator\.gemini\antigravity\scratch\resume_tailor_ai
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Your Local `.env`

Copy `.env.example` to `.env` (already excluded by `.gitignore`) and enter your real key locally:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Optional external ATS variables (`AFFINDA_API_KEY`, `AFFINDA_WORKSPACE_ID`, `RCHILLI_USER_KEY`, `RCHILLI_SUB_USER_ID`) can be left blank.

### 3. Run Automated Tests (Offline / Mocked Gemini)

```powershell
pytest -v
```

### 4. Launch Streamlit Application

```powershell
streamlit run app.py
```

---

## Deploy to Streamlit Community Cloud

1. Push the repository to GitHub (verify `.env` and `data/` are **not** tracked by Git).
2. In [Streamlit Community Cloud](https://share.streamlit.io/), create a new app pointing to `app.py`.
3. Under **App Settings → Secrets**, add:
   ```toml
   GEMINI_API_KEY = "your_actual_gemini_api_key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"
   ```
4. Deploy. All optional external ATS keys remain disabled unless added to Secrets.

---

## Project Structure

```text
resume_tailor_ai/
├── app.py                        # Streamlit entrypoint & 10-page navigation
├── config.py                     # Env-only settings & startup validator
├── requirements.txt
├── .env.example
├── .gitignore
├── .streamlit/config.toml
├── models/schemas.py             # Pydantic v2 schemas for all 5 agents & state
├── services/
│   ├── gemini_service.py         # Centralized Google Gen AI SDK client
│   ├── document_parser.py        # Secure PyMuPDF & python-docx parser
│   ├── ats_engine.py             # Deterministic custom Python ATS scorer
│   ├── external_ats_adapters.py  # Optional Affinda & RChilli adapters
│   ├── document_generator.py     # Clean DOCX & PDF exporters
│   ├── database.py               # SQLite store, version history, locks, freeze
│   └── logger.py                 # Secret-redacting logger
├── agents/
│   ├── resume_analyzer.py        # Agent 1
│   ├── job_analyzer.py           # Agent 2
│   ├── resume_tailor.py          # Agent 3
│   ├── quality_checker.py        # Agent 4 (optional)
│   └── ats_evaluator.py          # Agent 5 (post-approval only)
├── graph/
│   ├── state.py                  # LangGraph WorkflowState with reducers
│   └── workflow.py               # 11-node LangGraph StateGraph + HITL interrupts
├── ui/
│   ├── styles.py                 # Custom CSS theme
│   ├── components.py             # Shared widgets, preview, section editor
│   └── pages/                    # 10 Streamlit pages
└── tests/                        # Offline pytest suite (no live key required)
```

---

## Disclaimer

Scores produced by the Custom Python ATS Engine are **estimated compatibility metrics** for guidance only and do not represent proprietary scores from employer ATS platforms (e.g., Workday, Greenhouse, Taleo).
=======
# Resume Tailor Agentic AI

An Agentic AI-powered application that analyzes resumes, understands job descriptions, generates tailored resumes, and evaluates ATS compatibility using multiple specialized AI agents.

## 1. Project Overview

Resume Tailor Agentic AI is designed to help job seekers create customized resumes for specific job opportunities. Instead of manually rewriting a resume for every application, users can upload their existing resume, provide a target job description, and receive an optimized version aligned with the role's requirements.

The application uses a multi-agent architecture powered by Google's Gemini API and orchestrated through LangGraph. Each agent performs a specific task, creating a structured workflow for resume analysis, job requirement extraction, content tailoring, quality checking, and ATS evaluation.

An important feature is human involvement in the process. Users can preview the generated resume, review its content, make edits, add instructions, request modifications, and approve the final version before ATS evaluation.

The project aims to provide an accessible, user-friendly resume optimization platform with a free-tier-first development and deployment approach.

## 2. Project Objectives

- Automate resume analysis and job-specific customization.
- Identify relevant skills and keywords from job descriptions.
- Improve alignment between candidate experience and job requirements.
- Use specialized AI agents for individual tasks.
- Provide users with control over generated resume content.
- Evaluate estimated ATS compatibility.
- Generate downloadable resume documents.
- Provide access through a web application across supported devices.

## 3. Key Features

### 3.1 Resume Upload and Analysis

- Upload an existing resume.
- Support PDF and DOCX document formats.
- Extract relevant resume information using Python-based processing.
- Identify candidate skills, qualifications, experience, projects, and achievements.
- Organize extracted information for subsequent agent processing.

### 3.2 Job Description Analysis

- Accept job descriptions through a text input.
- Identify required and preferred skills.
- Extract important keywords and qualifications.
- Understand job responsibilities and experience requirements.
- Identify the most relevant requirements for resume customization.

### 3.3 AI-Powered Resume Tailoring

The Resume Tailoring Agent compares the candidate's existing information with the job requirements.

It aims to:

- Improve resume content relevance.
- Incorporate relevant job-specific keywords naturally.
- Improve professional summaries and experience descriptions.
- Highlight relevant skills and achievements.
- Maintain factual accuracy.
- Avoid generating unsupported qualifications or experience.

### 3.4 Optional Quality Checking

The Quality Checker reviews the tailored resume for:

- Grammar and language quality.
- Content consistency.
- Formatting-related issues.
- Repeated information.
- Missing or unclear details.
- Relevance to the target job description.

Users can skip this quality-checking stage when it is unnecessary.

### 3.5 Human Review and Editing

Human review is an important part of the application workflow.

Users can:

- Open and preview the tailored resume.
- Read and verify the generated content.
- Edit resume sections.
- Add comments and modification instructions.
- Request changes from the Resume Tailoring Agent.
- Review the revised version.
- Approve the final resume.

User comments and instructions should be handled separately from the actual resume content.

The ATS evaluation process begins only after the user approves the resume.

### 3.6 ATS Compatibility Evaluation

The ATS Evaluator assesses the approved resume using multiple analysis methods.

**Gemini-based evaluation**

- Analyzes keyword alignment.
- Evaluates skill coverage.
- Reviews job requirement alignment.
- Identifies potential content improvements.

**Custom Python ATS engine**

- Performs keyword matching.
- Checks important sections.
- Analyzes text structure.
- Identifies missing job-related terms.
- Evaluates selected formatting and readability factors.

**Optional external ATS API integration**

The architecture allows integration with an external ATS parsing service, such as Affinda or RChilli, subject to API access, pricing, and availability.

**ATS result comparison**

Results from available evaluation methods can be presented together to provide a clearer understanding of resume compatibility.

ATS scores are estimates and do not represent the proprietary scoring systems of individual employers.

### 3.7 Resume Generation and Download

The application is designed to generate downloadable resume documents.

Supported output formats:

- PDF
- DOCX

The final document should contain the approved resume content.

## 4. Multi-Agent Architecture

The application consists of five specialized agents.

| Agent | Responsibility |
|---|---|
| Agent 1: Resume Analyzer | Analyzes uploaded resumes and extracts candidate information. |
| Agent 2: Job Description Analyzer | Extracts job requirements, skills, and keywords. |
| Agent 3: Resume Tailoring Agent | Creates job-specific resume content. |
| Agent 4: Quality Checker | Optionally checks the generated resume for quality and consistency. |
| Agent 5: ATS Evaluator | Evaluates ATS compatibility after user approval. |

All five agents can use the same Gemini model with different prompts, responsibilities, and processing instructions.

LangGraph manages the execution flow, state, conditional routing, and revision cycles between agents.

## 5. Application Workflow

The planned application workflow is:

1. User opens the application.
2. User uploads an existing resume.
3. Python extracts the resume content.
4. Resume Analyzer processes the candidate information.
5. User provides a target job description.
6. Job Description Analyzer extracts relevant requirements.
7. Resume Tailoring Agent generates customized resume content.
8. Quality Checker optionally reviews the generated content.
9. User opens and reviews the tailored resume.
10. User edits content or provides modification instructions if required.
11. The Tailoring Agent processes requested revisions.
12. User reviews the updated version and approves it.
13. ATS Evaluator performs compatibility analysis.
14. Available ATS evaluation results are compared and presented.
15. The application generates the final report and downloadable resume.

## 6. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development and processing |
| Streamlit | Interactive web application interface |
| Google Gemini API | AI-powered analysis and content generation |
| LangGraph | Multi-agent workflow orchestration |
| PyMuPDF | PDF text extraction |
| python-docx | DOCX document processing |
| ReportLab | PDF document generation |
| Custom Python ATS Engine | Keyword and compatibility analysis |
| External ATS API | Optional resume parsing and evaluation |
| Git and GitHub | Version control and project management |
| Streamlit Community Cloud | Deployment and web hosting |

## 7. Project Directory Structure

The proposed project structure is:

```text
resume-tailor-ai/
│
├── app.py
├── requirements.txt
├── .gitignore
├── README.md
│
├── agents/
│   ├── __init__.py
│   ├── resume_analyzer.py
│   ├── jd_analyzer.py
│   ├── resume_tailor.py
│   ├── quality_checker.py
│   └── ats_evaluator.py
│
├── graph/
│   ├── __init__.py
│   ├── state.py
│   └── workflow.py
│
├── services/
│   ├── __init__.py
│   ├── gemini_service.py
│   ├── resume_parser.py
│   └── document_generator.py
│
├── prompts/
│   ├── resume_prompt.py
│   ├── jd_prompt.py
│   └── tailoring_prompt.py
│
└── .streamlit/
    └── secrets.toml
```

Additional modules can be introduced as the project develops.

## 8. Installation and Setup

### Prerequisites

Install the following tools:

- Python 3.11 or a compatible supported version.
- Visual Studio Code.
- Git.
- A Google Gemini API key.

### Step 1: Clone the Repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
```

Navigate to the project directory:

```bash
cd resume-tailor-ai
```

### Step 2: Create a Virtual Environment

```bash
python -m venv venv
```

Activate the environment on Windows:

```bash
venv\Scripts\activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Configure Gemini API

Generate an API key through Google AI Studio:

https://aistudio.google.com/apikey

Create the following file:

`.streamlit/secrets.toml`

Add your configuration:

```toml
GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"
GEMINI_MODEL = "YOUR_AVAILABLE_FLASH_MODEL"
```

Use a currently available Gemini model and verify its API limits and free-tier eligibility.

### Step 5: Run the Application

```bash
streamlit run app.py
```

The application will become available through the local Streamlit development server.

## 9. Environment Variables and Security

Security is important because resumes contain personal information and the application uses external API services.

Recommended practices:

- Store API keys in Streamlit secrets.
- Never hardcode API keys in Python files.
- Never commit `secrets.toml` to GitHub.
- Include sensitive files in `.gitignore`.
- Avoid retaining uploaded resumes unnecessarily.
- Do not share candidate information with external services without appropriate user consent.
- Handle API failures and rate limits safely.

Example `.gitignore`:

```gitignore
venv/
__pycache__/
*.pyc
.env
.streamlit/secrets.toml
*.pdf
*.docx
```

## 10. Deployment

The application is designed for deployment using Streamlit Community Cloud.

General deployment process:

1. Push the project code to GitHub.
2. Open Streamlit Community Cloud.
3. Connect your GitHub account.
4. Select the project repository.
5. Choose `app.py` as the application entry point.
6. Add the Gemini API key and model configuration through the deployment secrets settings.
7. Deploy the application.
8. Access the application through its generated web URL.

The deployed application can be accessed from supported desktop and mobile browsers.

Free hosting and API usage are subject to provider limits and policies, which may change.

## 11. Current Development Status

**Project Status: Development in Progress**

The project is being developed incrementally, with individual components implemented and tested before full integration.

Planned development milestones:

- Project environment and Gemini API configuration.
- Resume parsing and extraction.
- Individual AI agent development.
- LangGraph workflow integration.
- Resume preview and human editing.
- Optional quality-checking implementation.
- ATS evaluation integration.
- Document generation.
- Testing and deployment.

## 12. Limitations and Considerations

- Gemini API usage is subject to model availability, quotas, and rate limits.
- External ATS API integration depends on provider access and pricing.
- ATS compatibility scores are estimates, not guarantees of interview selection.
- Different employers may use different ATS platforms and evaluation methods.
- AI-generated resume content must be reviewed for factual accuracy.
- Free-tier hosting and API availability are not guaranteed permanently.

## 13. Future Enhancements

Potential future improvements include:

- Additional resume templates.
- More detailed ATS analysis reports.
- Improved resume formatting and customization.
- Multiple job application tracking.
- Resume version management.
- Additional document export options.
- Enhanced user experience and mobile responsiveness.
- More advanced agent evaluation and error handling.

## 14. Contribution

Contributions, suggestions, bug reports, and feature improvements are welcome.

If you would like to contribute:

1. Fork the repository.
2. Create a new feature branch.
3. Implement and test your changes.
4. Submit a pull request with a clear explanation.

## 15. License

A suitable open-source license can be added to this repository before distributing the project.

---

**Resume Tailor Agentic AI**

Building a smarter resume customization experience through multi-agent AI, human review, and ATS compatibility analysis.
>>>>>>> fdffbf92fd464f64524cbad242eb7753c4e17dec
