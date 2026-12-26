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
