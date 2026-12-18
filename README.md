# BriefReady

> **"From Vague Requests to Verified Project Scope."**

BriefReady is a full-stack AI requirement intelligence platform that transforms vague, incomplete, unstructured client project requests into structured, evidence-backed, editable project briefs.

- **Live Web App (Vercel):** https://briefready-fawn-eight.vercel.app
- **Live API (Render):** https://briefready-api-a0dp.onrender.com (Swagger UI at `/docs`, health at `/api/health`)

---

## Core Product Principle

**NEVER INVENT REQUIREMENTS.**

Every extracted item is strictly classified into one of three categories:

1. **Confirmed:** Explicitly stated in the client's original request with verified verbatim substring evidence.
2. **Unclear:** Mentioned in the request, but ambiguous, subjective, or unquantified (e.g., `"modern"`, `"simple"`, `"ASAP"`).
3. **Missing:** An applicable project decision that was never provided (`evidence: null`).

Backend validation checks every confirmed and unclear quotation against the exact characters of the original request. Unsupported AI quotations are automatically rejected, downgraded from confirmed scope, and flagged for human review.

---

## Problem Statement

Freelancers, software developers, agencies, and product teams routinely receive brief, unstructured client messages such as *"Build a modern e-commerce website and finish ASAP."* Starting engineering without surfacing unstated pages, third-party providers, timelines, content ownership, and acceptance criteria leads to estimation errors, rework, and scope creep.

BriefReady bridges this gap by extracting only what is explicitly evidenced, detecting subjective wording and domain-relevant omissions, prioritizing client clarification questions, assessing scope risks, and compiling a 14-section draft brief requiring human sign-off.

---

## Main Features & Round 3 Improvements

1. **AI-Powered Requirement Validation & Completeness Analysis**
   - Two-stage Google Gemini extraction paired with deterministic substring evidence verification (`evidence_validator.py`), vague-language detection (`vague_detector.py`), and domain-aware missing-decision detection (`missing_detector.py`).
   - Interactive **Split-View Evidence Highlighter** linking requirements directly to verbatim phrases in the original client request.
   - Transparent category-level **Scope Completeness Indicator** (`completeness.py`) excluding non-applicable categories so projects are not unfairly penalized.

2. **Interactive Client Clarification & Requirement Resolution**
   - Prioritized (`High` / `Medium` / `Low`), deduplicated **Clarification Question Generator** (`question_generator.py`) anchored to unclear requirements and missing decisions.
   - Inline question editing, removal, and one-click copy (individual or all questions) persisted to both browser `localStorage` and backend persistence.
   - Interactive **Deliverables Checklist** split into *Confirmed Deliverables*, *Pending Clarification*, and *Optional Recommendations*.
   - Full **14-Section Editable Project Brief** (`/brief/:id`) where unspecified fields explicitly state `"To be confirmed."`, with autosave after edits, restore-original support, print view, clipboard copy, and ReportLab PDF export.

3. **Intelligent Project Scope Risk Assessment & Prioritization**
   - **Scope Risk Analyzer** (`risk_analyzer.py`) identifying potential delivery, estimation, architectural, QA, budget, and unverified-extraction risks with `High` / `Medium` / `Low` severity badges, potential impact, and suggested mitigations.

---

## Technology Stack

### Frontend (`frontend/`)
- **React 18** + **TypeScript 5.6** + **Vite 5.4**
- **Tailwind CSS 3.4** with light (Warm Ivory) and dark (Midnight Plum) themes
- **React Router v6**
- **Lucide React** icons
- **Browser `localStorage`** caching alongside backend persistence
- **Vitest 2.1** + **React Testing Library** + **jsdom**

### Backend (`backend/`)
- **Python 3.13** + **FastAPI** + **Pydantic v2** + **Uvicorn**
- **Google Gen AI SDK (`google-genai`)** for Gemini integration
- **SQLAlchemy 2.0** (SQLite locally by default; PostgreSQL-ready via `DATABASE_URL`)
- **ReportLab** for branded draft PDF generation
- **Pytest** + **HTTPX** for API, classification, evidence, risk, and PDF tests

---

## Architecture

```text
┌─────────────────────────────┐         /api/* (Vercel Rewrite or Vite/CORS)        ┌──────────────────────────────┐
│   React + TypeScript SPA    │ ──────────────────────────────────────────────────► │     FastAPI REST Backend     │
│   (frontend/src)            │ ◄────────────────────────────────────────────────── │     (backend/app)            │
│   • Landing & Dashboard     │                      JSON / PDF                     │   • Sliding-window Limiter   │
│   • Analyze Workspace       │                                                     │   • Gemini Two-Stage Engine  │
│   • Split Evidence View     │                                                     │   • Evidence Validator       │
│   • Questions & Risk UI     │                                                     │   • Completeness & Risks     │
│   • 14-Section Brief Editor │                                                     │   • 14-Section Brief & PDF   │
└──────────────┬──────────────┘                                                     └──────────────┬───────────────┘
               │                                                                                   │
               ▼                                                                                   ▼
     Browser localStorage                                                           SQLite / PostgreSQL + Google Gemini
```

### Frontend Routes
- `/` — SaaS Landing Page with interactive preview
- `/dashboard` — Project Intelligence Workspace & live saved-analysis metrics
- `/analyze` — Client request submission workspace with 6 sample scenarios & Demo Mode toggle
- `/analysis/:id` — Split-view Evidence Comparison, Completeness Ring, Vague Terms, Missing Decisions, Clarification Questions, Deliverables Checklist & Scope Risks
- `/brief/:id` — Editable 14-section Project Brief with autosave, restore, clipboard copy, print & PDF export
- `/history` — Saved analyses search, filter, sort, rename, and delete
- `/settings` — Theme selector, workspace settings, backend health status, and local history cleanup

---

## AI API Integration

BriefReady integrates with the **Google Gemini API** via the official `google-genai` Python SDK (`backend/app/services/ai_engine.py`):

- **Two-Stage Structured Pipeline:**
  - *Stage 1* extracts `project_info`, `requirements` (with verbatim quotes), and `vague_terms` using strict `response_mime_type="application/json"` instructions that treat client requests as untrusted data (prompt-injection hardened).
  - *Stage 2* produces domain-relevant `missing_information` and `clarification_questions`.
- **Resilience & Model Fallback:** Transient upstream `503 UNAVAILABLE` or HTTP protocol errors automatically pause and retry across `TRANSIENT_FALLBACK_MODELS` (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.5-flash`, `gemini-flash-lite-latest`), returning `503 AI_SERVICE_UNAVAILABLE` if exhausted.
- **Evidence Guardrails:** Every Gemini quote is verified deterministically against `original_request` (`find_exact_substring`). Unverified quotes are rejected and downgraded to `unclear` with `needs_review=True`.
- **Deterministic Demo Mode (`demo_mode: true`):** Clearly labeled deterministic extractor available when no Gemini key is configured or when upstream AI is temporarily unavailable.
- **Security:** `GEMINI_API_KEY` is read exclusively on the backend and never returned to or bundled in the frontend. *(Note: Groq API is not integrated in this repository; BriefReady uses Google Gemini + deterministic Demo Mode.)*

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend health, database connectivity, Gemini configuration state, and active model name |
| `POST` | `/api/settings/api-key` | Local-only helper to persist `GEMINI_API_KEY` to `backend/.env` (`403` disabled when `RENDER` is set) |
| `POST` | `/api/analyze` | Run Gemini two-stage analysis (or explicit `demo_mode`) and persist results |
| `POST` | `/api/brief/generate` | Regenerate the 14-section structured project brief |
| `PUT` | `/api/brief/{brief_id}` | Save edited brief title and sections |
| `POST` | `/api/questions/generate` | Regenerate prioritized clarification questions |
| `POST` | `/api/export/pdf` | Generate and download a branded draft PDF document |
| `GET` | `/api/history` | List saved analyses with deduplicated requirement counts |
| `GET` | `/api/history/{analysis_id}` | Retrieve full analysis record |
| `PATCH` | `/api/history/{analysis_id}` | Rename a saved project |
| `PUT` | `/api/history/{analysis_id}/deliverables` | Persist deliverables checklist updates |
| `PUT` | `/api/history/{analysis_id}/questions` | Persist edited/removed clarification questions |
| `DELETE` | `/api/history/{analysis_id}` | Delete a saved analysis |

---

## Local Development Setup

### Prerequisites
- **Python 3.11+** (tested on Python 3.13)
- **Node.js 18+** and **npm**
- A **Google Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey) (optional if using Demo Mode)

### 1. Clone the Repository

```bash
git clone https://github.com/Durganagesh79/CodeEncoders-UPD.git
cd CodeEncoders-UPD
```

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment and install dependencies:

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  copy .env.example .env
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  cp .env.example .env
  ```

Edit `backend/.env` with your configuration (see `backend/.env.example`):

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
FRONTEND_ORIGIN=http://localhost:5173,http://127.0.0.1:5173
DATABASE_URL=sqlite:///./briefready.db
RATE_LIMIT_PER_MINUTE=30
AI_TIMEOUT_SECONDS=45
```

Start the FastAPI backend:

```bash
uvicorn app.main:app --reload --port 8000
```

Swagger API documentation will be available at `http://localhost:8000/docs`.

### 3. Frontend Setup

Open a second terminal from the repository root:

```bash
cd frontend
npm install
```

Create `frontend/.env` from `frontend/.env.example`:

- **Windows (PowerShell):** `copy .env.example .env`
- **macOS / Linux:** `cp .env.example .env`

`frontend/.env.example`:

```env
VITE_API_BASE_URL=http://localhost:8000
```

Start the Vite dev server:

```bash
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Automated Tests & Evaluation

### Backend Tests & Dataset Evaluation

```bash
cd backend
.\.venv\Scripts\pytest.exe -v          # Windows
# or: pytest -v                        # macOS / Linux
python -m tests.eval_dataset
```

### Frontend Tests & Production Build

```bash
cd frontend
npm test
npm run build
```

---

## Production Deployment

### Frontend (Vercel)
- **Root Directory:** `frontend`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Rewrites (`frontend/vercel.json`):** Proxies `/api/:path*` same-origin to the Render backend (`https://briefready-api-a0dp.onrender.com/api/:path*`) and routes `/(.*)` to `/index.html` for SPA navigation.

### Backend (Render)
- Configured via `backend/render.yaml`:
  - **Root Directory:** `backend`
  - **Build Command:** `pip install -r requirements.txt`
  - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - **Health Check Path:** `/api/health`
  - **Required Env Vars:** `GEMINI_API_KEY`, `GEMINI_MODEL`, `FRONTEND_ORIGIN`, `DATABASE_URL`, `RATE_LIMIT_PER_MINUTE`, `AI_TIMEOUT_SECONDS`.

---

## Known Limitations

1. **Render Free-Tier Cold Starts & Ephemeral SQLite Storage:** Render free-tier web services sleep after inactivity (causing a cold-start delay on the first request) and reset local SQLite files (`briefready.db`) on redeploy/restart. Browser `localStorage` retains client history locally, and `DATABASE_URL` supports managed PostgreSQL for durable server persistence.
2. **Upstream Gemini Latency / High-Demand `503`s:** When Google Gemini endpoints experience transient load spikes, retries across fallback models may occasionally exceed the `45s` request budget and return `504 AI_TIMEOUT` or `503 AI_SERVICE_UNAVAILABLE`. Users can retry or run **Deterministic Demo Mode** from the error banner.
3. **Single-Process Rate Limiter:** `SlidingWindowRateLimiter` tracks request counts in memory per worker process rather than a shared Redis store.
4. **No Multi-User Authentication:** BriefReady intentionally runs as an open workspace without user accounts; anyone with access to the public demo shares the same server-side history list unless isolated by browser `localStorage` or later authenticated.
5. **AI Provider Scope:** Only Google Gemini (`google-genai`) and deterministic Demo Mode are implemented; Groq integration is not included.
