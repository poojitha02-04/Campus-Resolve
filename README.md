# Campus Resolve

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111.0-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)](https://www.sqlalchemy.org/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.5.2-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Campus Resolve** is a role-based university grievance management system built with **FastAPI**, **SQLAlchemy**, **SQLite**, **scikit-learn**, and **vanilla HTML/CSS/JavaScript**. It provides dedicated authentication and dashboard workflows for students, department authorities, Heads of Departments (HODs), the Campus Principal, and system administrators, combining machine-learning-based complaint classification with rule-based department routing, SLA tracking, escalation, and duplicate complaint review.

**Repository:** [https://github.com/poojitha02-04/Campus-Resolve](https://github.com/poojitha02-04/Campus-Resolve)

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Key Implemented Features](#key-implemented-features)
- [User Portals & Role-Based Access Control](#user-portals--role-based-access-control)
- [AI/ML & Similarity Implementation](#aiml--similarity-implementation)
- [Technology Stack](#technology-stack)
- [Project Folder Structure](#project-folder-structure)
- [Installation & Setup](#installation--setup)
- [Environment Variable Configuration](#environment-variable-configuration)
- [Important API Endpoints](#important-api-endpoints)
- [Screenshots](#screenshots)
- [Testing](#testing)
- [Known Limitations](#known-limitations)
- [Future Improvements](#future-improvements)
- [License](#license)

---

## Problem Statement

Campus grievance handling often relies on fragmented emails, paper forms, or unindexed spreadsheets, leading to:
- **Delayed triage:** Complaints must be read manually before being forwarded to the responsible department.
- **Lack of accountability:** Without explicit SLA deadlines and escalation paths, overdue grievances can stall unnoticed.
- **Privacy concerns:** Students may hesitate to report sensitive issues if their identity is exposed to department staff.
- **Duplicate tickets:** Multiple complaints describing the same campus issue create redundant work for authorities.

Campus Resolve addresses these challenges with a centralized REST API and multi-portal web interface backed by a normalized 4-table SQLite database (`departments`, `users`, `complaints`, `complaint_status_history`).

---

## Key Implemented Features

### Rule-Based Workflow & Operations
- **Unified Authentication & Role-Based JWT:** A common login endpoint (`POST /api/users/login`) and shared login page (`frontend/login.html`) authenticate users by email, admission number, or admin username using bcrypt (`passlib`), issue stateless HS256 JWT tokens (`python-jose`), and redirect each role (`student`, `authority`, `hod`, `principal`, `admin`) to its authorized portal. Role-specific login endpoints remain intact for backward compatibility.
- **Migrated Student Onboarding:** Single-use, SHA-256-hashed, expiring setup tokens issued by an admin (`POST /api/users/student/{user_id}/setup-token`) so migrated students without passwords can securely set their own credentials.
- **Department Routing & Auto-Assignment:** Newly submitted complaints map from category to an active department via `handles_category` / `CATEGORY_DEPARTMENT_MAP` and auto-assign to the first active `authority` or `hod` in that department (otherwise remaining `Pending`).
- **Complaint Lifecycle, Transition Guards & Resolution Time:** Enforces valid status transitions (`ALLOWED_STATUS_TRANSITIONS`), rejects invalid or duplicate no-op status changes (`400`), tracks `resolution_time_seconds` / `resolution_time_hours` strictly on `Resolved` complaints, and supports student reopening (`is_reopened`, `reopen_count`, `reopened_at`).
- **Real-Time Database Statistics & Role-Scoped Dashboards:** Computes `total`, `pending`, `in_progress`, `resolved` (strictly `status == "Resolved"`, excluding merged/closed duplicates), `reopened`, `overdue`, `resolution_percentage`, `avg_resolution_hours`, monthly trends, and department-wise resolution rates directly from SQLite records.
- **Anonymous Complaint Privacy:** When `is_anonymous` is enabled, student name, email, and admission number are masked (`"Anonymous Student"`, `"anonymous@hidden.local"`, `"ANONYMOUS"`) in non-owner views, timelines, comments, duplicate suggestions, and audit logs.
- **File Attachments:** Optional multipart upload supporting `.jpg`, `.jpeg`, `.png`, `.pdf`, `.doc`, and `.docx` up to `MAX_FILE_SIZE_MB` (default `5` MB), stored locally under `UPLOAD_DIR` and served at `/uploads`.
- **SLA Deadlines & Two-Level Escalation:** Each complaint receives a `deadline_at` timestamp from its department's `deadline_hours` (or category `SLA_DAYS` fallback). `run_escalation()` promotes overdue open complaints to **Level 1 (HOD)** once past `deadline_at` and **Level 2 (Principal)** once overdue by at least `ESCALATION_PRINCIPAL_OVERDUE_HOURS` (default `24` hours). Escalation runs on API startup and on demand via `POST /api/admin/run-escalation`.
- **Full Audit Trail & Comments:** Status changes, reassignments, escalations, duplicate actions, public comments, and staff/admin-only `Internal Note` entries are persisted in `complaint_status_history`.
- **Reopening & Star Ratings:** Students can reopen `Resolved` complaints with a reason (`POST /api/complaints/{complaint_id}/reopen`, reversing resolved/pending/reopened counts) and rate `Resolved` or `Closed` complaints (`1–5` stars with optional feedback).
- **Analytics, CSV/JSON Exports & Backup:** Admin endpoints provide aggregate KPIs, Chart.js data series, department performance tables, CSV complaint exports, JSON analytics exports, and a secret-scrubbed JSON database backup.

### ML & Text Similarity Features
- **ML Category Prediction (6 classes):** Predicts `Hostel`, `Infrastructure`, `Academics`, `Transport`, `Canteen`, or `Other` with a confidence score and low-confidence fallback.
- **ML Priority Prediction (3 classes):** Predicts `Low`, `Medium`, or `High` with confidence scoring, low-confidence fallback, and linear TF-IDF term explainability (`top_factors`).
- **TF-IDF Cosine-Similarity Duplicate Detection:** Compares a complaint against up to 200 recent non-merged complaints in the same category or department, allowing authorities/admins to confirm a merge (`merged_into_id`) or reject false positives.

---

## User Portals & Role-Based Access Control

The frontend exposes a unified sign-in page (`frontend/login.html`) plus three portal flows (`student-*`, `staff-*`, `admin-*`) that enforce five backend RBAC roles (`student`, `authority`, `hod`, `principal`, `admin`).

| Portal | Entry Pages | Backend Roles Served | Verified Capabilities |
|---|---|---|---|
| **Unified Login** | `frontend/login.html` | All 5 roles | • Single sign-in form accepting email, student admission number, or admin username + password (`POST /api/users/login`), redirecting automatically to the user's dashboard |
| **Student Portal** | `frontend/student-login.html`<br>`frontend/student-dashboard.html` | `student` | • Register new account, sign in (email or admission number), or complete password setup with an admin-issued token<br>• Live debounced ML category & priority suggestion while typing, with manual category/subcategory override<br>• Submit complaints (JSON or multipart with file attachment) and optional anonymous toggle<br>• View own real-time statistics (`Total`, `Pending`, `In Progress`, `Resolved`, `Reopened`, `Resolution Rate`), SLA countdown tags, resolution duration, timeline, and public comments (internal notes hidden)<br>• Post comments, rate `Resolved`/`Closed` complaints (`1–5` stars), and reopen `Resolved` complaints with a reason<br>• Poll in-app notification counts derived from complaint history |
| **Authority / HOD / Principal Portal** | `frontend/staff-login.html`<br>`frontend/staff-dashboard.html` | `authority`, `hod`, `principal` | • Unified login (with `staff-login.html` fallback) that adapts dashboard scope and statistics dynamically by role:<br>&nbsp;&nbsp;– **Department Authority (`authority`):** View assigned-to-me statistics (`Assigned to Me` / `All Department` queue filter), update status/remarks/internal notes, and review, merge, or reject duplicate suggestions<br>&nbsp;&nbsp;– **HOD (`hod`):** Department-level statistics, department performance & resolution rate table, monthly trends, reassignment to authorities within the same department, and manual escalation trigger (`⚡ Run Escalation`)<br>&nbsp;&nbsp;– **Principal (`principal`):** University-wide aggregate statistics, department-wise resolution table, and monthly trends across all departments while keeping the actionable queue scoped to `escalation_level >= 2` or directly assigned complaints, plus manual escalation trigger |
| **Admin Panel** | `frontend/admin-login.html`<br>`frontend/admin-dashboard.html` | `admin` | • Overall system metrics (`Total`, `Pending`, `In Progress`, `Resolved`, `Reopened`, `Overdue`, `Escalated`, `Closed`, `Resolution Rate`, `Avg Resolution Time`), individual or bulk status updates<br>• Manage all users (filter by role, activate/deactivate accounts, issue single-use student password setup tokens)<br>• Create, update, and deactivate `authority`, `hod`, and `principal` accounts<br>• Create and configure departments and department SLA `deadline_hours`<br>• View 6 Chart.js analytics visualizations, department-wise resolution rates table, audit logs, duplicate suggestions, and trigger escalation<br>• Export complaints CSV, analytics JSON, or full JSON backup (excluding password hashes and token hashes); toggle dark mode |

> **Note on Role Naming:** The `staff` route prefix (`/api/staff/*`) and `staff-*.html` filenames are preserved for backward compatibility; in the database and auth layer, departmental reviewers use the `authority`, `hod`, and `principal` roles (`"staff"` is normalized to `"authority"` on creation/update).

---

## AI/ML & Similarity Implementation

Campus Resolve separates **supervised machine learning** (category and priority prediction), **TF-IDF cosine similarity** (duplicate detection), and **deterministic rules** (department routing and SLA escalation).

### 1. Complaint Category Classification (ML)
- **Implementation:** `backend/app/ml/train.py`, `backend/app/ml/datasets.py`, `backend/app/nlp.py`
- **Target Classes (6):** `Hostel`, `Infrastructure`, `Academics`, `Transport`, `Canteen`, `Other`
- **Dataset:** `536` deduplicated samples (`432` train / `104` test) combining `database/sample_data.csv` (when present locally; excluded from Git via `.gitignore`) and curated `EXTRA_CATEGORY_SAMPLES`.
- **Leakage Prevention:** Samples are grouped by normalized `template_signature()` and split using 5-fold `StratifiedGroupKFold` (`random_state=42`) so template clones never span train and test folds.
- **Feature Extraction:** `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, max_features=5000, stop_words="english")` after `preprocess_text()` (lowercasing, URL/email removal, special-character cleanup). Vocabulary size: `2,357`.
- **Candidate Models Evaluated (`backend/app/ml/evaluation_report.json`):**

| Algorithm | Held-Out Accuracy | Macro Precision | Macro Recall | Macro F1 | Weighted F1 |
|---|---:|---:|---:|---:|---:|
| **LogisticRegression** *(Selected)* | **0.8558** | **0.8377** | **0.8131** | **0.8103** | **0.8546** |
| CalibratedLinearSVC (`cv=3`) | 0.8558 | 0.8377 | 0.8131 | 0.8103 | 0.8546 |
| MultinomialNB (`alpha=0.5`) | 0.6923 | 0.7737 | 0.5472 | 0.5856 | 0.6743 |

- **Fallback Safeguard:** Inputs failing `is_meaningful_text()` or falling below `CATEGORY_CONFIDENCE_THRESHOLD` (`0.35`) fall back to `"Other"` with `low_confidence: true`.

### 2. Complaint Priority Prediction (ML)
- **Implementation:** `backend/app/ml/train.py`, `backend/app/ml/datasets.py`, `backend/app/nlp.py`
- **Target Classes (3):** `Low`, `Medium`, `High` *(Note: `Critical` can be assigned manually by authorities/admins on update, but is not a trained ML class.)*
- **Dataset:** `75` curated, balanced samples (`25` per class; `60` train / `15` test) split with `StratifiedGroupKFold`.
- **Feature Extraction:** Same `TfidfVectorizer` pipeline (`ngram_range=(1, 2)`, `sublinear_tf=True`, English stop words). Vocabulary size: `736`.
- **Selected Algorithm & Metrics:** `LogisticRegression` (`C=2.0`, `class_weight="balanced"`, `max_iter=1000`) — held-out accuracy `0.9333`, macro F1 `0.9327`, weighted F1 `0.9327` (matching `MultinomialNB` and `CalibratedLinearSVC` on the 15-sample test split).
- **Explainability & Fallback:** `_extract_top_factors()` multiplies TF-IDF weights by linear model coefficients to surface up to 4 contributing terms (`top_factors`). Predictions below `PRIORITY_CONFIDENCE_THRESHOLD` (`0.42`) or on non-meaningful text fall back to `"Medium"`.

### 3. Duplicate Complaint Detection (TF-IDF Cosine Similarity)
- **Implementation:** `backend/app/duplicate_detector.py`
- **Algorithm:** Unsupervised TF-IDF vectorization (`ngram_range=(1, 2)`, `sublinear_tf=True`, `stop_words="english"`) followed by pairwise `cosine_similarity` between the target complaint and up to `200` recent non-merged complaints sharing the same category or department.
- **Controls:** Results are filtered by the viewer's RBAC access scope (`can_access_complaint`), exclude previously rejected candidates logged in `ComplaintStatusHistory`, mask anonymous student identities, and filter by `DUPLICATE_SIMILARITY_THRESHOLD` (default `0.45`, returning up to 10 top matches).

### 4. Routing & Escalation (Rule-Based)
- **Department Routing:** Deterministic lookup against `departments.handles_category` and `CATEGORY_DEPARTMENT_MAP` (if no department explicitly handles `Canteen`, it maps to `Administration Office`).
- **Escalation:** Rule-based deadline comparison against `deadline_at` (`escalation_service.py`) executed at server startup and when triggered via `POST /api/admin/run-escalation`.

---

## Technology Stack

| Layer | Technologies Used |
|---|---|
| **Backend Framework** | Python 3.11+ (tested on Python 3.13.14), FastAPI `0.111.0`, Uvicorn `0.29.0`, Pydantic `2.10.6` |
| **Database & ORM** | SQLite (with WAL mode & foreign keys enforced), SQLAlchemy `2.0.59` |
| **Authentication & Security** | JWT via `python-jose[cryptography]` `3.3.0`, bcrypt via `passlib[bcrypt]` `1.7.4` & `bcrypt` `4.0.1`, SHA-256 setup tokens |
| **Machine Learning & NLP** | `scikit-learn` `1.5.2`, `joblib` `1.4.2`, `numpy` `2.2.6` |
| **Frontend** | Semantic HTML5, CSS3, Vanilla JavaScript (`fetch` API), Chart.js `4.4.0` (via CDN on admin dashboard) |
| **Testing & HTTP Client** | `pytest` `8.3.5`, `httpx` `0.27.0`, FastAPI `TestClient` |

---

## Project Folder Structure

```text
grievease-main/
├── .github/
│   └── ISSUE_TEMPLATE/
│       └── bug_report.md
├── .gitignore
├── LICENSE
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── runtime.txt                         # Python 3.11.0 runtime specifier
│   ├── migrate_legacy_db.py                # Non-destructive 4-table SQLite migration script
│   ├── migrate_lifecycle_columns.py        # Non-destructive migration for lifecycle & stats columns
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                         # FastAPI app, lifespan startup, CORS, /uploads mount
│   │   ├── config.py                       # Environment-backed Settings class
│   │   ├── database.py                     # SQLAlchemy engine, SQLite PRAGMAs & schema migrations
│   │   ├── models.py                       # ORM models: Department, User, Complaint, ComplaintStatusHistory
│   │   ├── schemas.py                      # Pydantic request/response schemas & password rules
│   │   ├── auth.py                         # Password hashing, setup tokens, unified & role JWT auth
│   │   ├── crud.py                         # DB queries, lifecycle guards, real-time stats & analytics
│   │   ├── nlp.py                          # ML model loader, preprocessing, inference & explainability
│   │   ├── duplicate_detector.py           # TF-IDF cosine-similarity duplicate finder
│   │   ├── ml/
│   │   │   ├── __init__.py
│   │   │   ├── datasets.py                 # Curated category & priority datasets + template grouping
│   │   │   ├── train.py                    # StratifiedGroupKFold training & model selection script
│   │   │   ├── evaluation_report.json      # Saved training/evaluation metrics & confusion matrices
│   │   │   ├── category_model.pkl          # Trained LogisticRegression category classifier
│   │   │   ├── category_vectorizer.pkl     # Fitted TF-IDF category vectorizer
│   │   │   ├── priority_model.pkl          # Trained LogisticRegression priority classifier
│   │   │   └── priority_vectorizer.pkl     # Fitted TF-IDF priority vectorizer
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── users.py                    # Unified /login, role auth, setup tokens, /me, /health
│   │   │   ├── complaints.py               # CRUD, /my-stats, ML prediction, comments, duplicates, reopen, rate
│   │   │   ├── staff.py                    # Role-scoped Authority/HOD/Principal dashboards & staff CRUD
│   │   │   ├── notifications.py            # History-derived notifications & escalation unread count
│   │   │   └── admin_extra.py              # Users, departments, audit logs, CSV/JSON export, backup
│   │   └── services/
│   │       ├── __init__.py
│   │       └── escalation_service.py       # Deadline-based Level 1 (HOD) & Level 2 (Principal) escalation
│   ├── tests/
│   │   ├── test_phase2_auth_and_db.py
│   │   ├── test_phase3_student_portal.py
│   │   ├── test_phase4_portals.py
│   │   ├── test_phase5_ml.py
│   │   ├── test_phase6_escalation_and_duplicates.py
│   │   ├── test_phase7_e2e.py
│   │   ├── test_phase8_lifecycle_and_stats.py
│   │   └── test_phase9_unified_auth.py
│   └── uploads/
│       └── .gitkeep
├── docs/
│   ├── .gitkeep
│   └── phase2_migration_report.md          # Verification report from legacy DB migration
└── frontend/
    ├── index.html                          # Public landing page with live aggregate stats
    ├── login.html                          # Unified portal login page with role-based redirect
    ├── student-login.html                  # Student login, registration & token password setup
    ├── student-dashboard.html              # Student complaint submission, stats, tracking, rating & reopen
    ├── staff-login.html                    # Authority / HOD / Principal fallback login
    ├── staff-dashboard.html                # Authority / HOD / Principal scoped stats & update modal
    ├── admin-login.html                    # Administrator fallback login
    ├── admin-dashboard.html                # Admin control center, Chart.js analytics & dept metrics
    ├── script.js                           # Shared frontend API client, unified login & portal logic
    └── style.css                           # Shared styles and dark-mode rules
```

---

## Installation & Setup

### Prerequisites
- **Python 3.11+** (`backend/runtime.txt` specifies `python-3.11.0`; tested locally with Python `3.13.14`)
- `pip` and `venv`
- Any modern web browser (and optionally a static file server such as VS Code Live Server or `python -m http.server`)

### 1. Clone the Repository

```bash
git clone https://github.com/poojitha02-04/Campus-Resolve.git
cd Campus-Resolve
```

### 2. Configure and Run the Backend

```bash
cd backend
python -m venv venv
```

Activate the virtual environment:
- **Windows (PowerShell):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  ```
- **macOS / Linux:**
  ```bash
  source venv/bin/activate
  ```

Install dependencies and configure environment variables:

```bash
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` with your own `SECRET_KEY`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD` (see [Environment Variable Configuration](#environment-variable-configuration)), then start the FastAPI server from the `backend/` directory:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

On startup, the backend initializes the SQLite schema (`backend/grievease.db` by default), seeds the initial admin user (if none exists) and 10 default departments (if empty), ensures `UPLOAD_DIR` exists, and runs an initial deadline escalation pass.

- **API Base URL:** `http://127.0.0.1:8000`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

### 3. Serve the Frontend

Open a second terminal in the `frontend/` directory and serve static files (for example on port `5500`):

```bash
cd frontend
python -m http.server 5500
```

Then open `http://127.0.0.1:5500/index.html` (or sign in directly at `http://127.0.0.1:5500/login.html`). By default, `frontend/script.js` points to `http://127.0.0.1:8000` unless `window.__API_BASE__` is defined.

### 4. Optional: Re-train ML Models or Run Database Migrations

Pre-trained model artifacts (`*.pkl`) and `evaluation_report.json` are already committed in `backend/app/ml/`, so re-training is optional. Lifecycle columns on `complaints` are also migrated automatically on startup via `init_db()`. Run from `backend/` with the virtual environment activated:

```bash
# Re-train category and priority models and regenerate backend/app/ml/evaluation_report.json
python -m app.ml.train

# Optional: manually apply non-destructive lifecycle/stats column migrations to an existing DB
python migrate_lifecycle_columns.py

# Optional: recreate backend/grievease.db from a local database/grievease.db (overwrites backend/grievease.db)
python migrate_legacy_db.py
```

- **If `database/sample_data.csv` is unavailable** (it is excluded from Git via `.gitignore`), `python -m app.ml.train` still runs using the built-in `EXTRA_CATEGORY_SAMPLES` and `PRIORITY_SAMPLES` in `backend/app/ml/datasets.py`, though the category sample count and evaluation metrics will differ from the committed `evaluation_report.json` unless you provide `database/sample_data.csv` locally.
- `migrate_legacy_db.py` requires a local `database/grievease.db` file (also excluded from Git).

---

## Environment Variable Configuration

Create `backend/.env` based on `backend/.env.example`. All settings below are read in `backend/app/config.py`:

| Variable | Description | Default / Example |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database URL (configured for SQLite by default) | `sqlite:///./grievease.db` |
| `SECRET_KEY` | Secret key used to sign JWT access tokens — **set a strong random value** | `<your-secret-key-min-32-chars>` |
| `ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT expiration window in minutes | `10080` (7 days) |
| `ADMIN_USERNAME` | Username for the initial admin account seeded on startup | `<your-admin-username>` |
| `ADMIN_PASSWORD` | Password for the initial admin account seeded on startup | `<your-strong-admin-password>` |
| `APP_NAME` | Application title exposed in FastAPI & health endpoints | `Campus Resolve` |
| `APP_VERSION` | Application version string | `1.0.0` |
| `DEBUG` | Enables Uvicorn reload when running `app/main.py` directly | `False` |
| `FRONTEND_URL` | Additional allowed CORS origin for a hosted frontend | *(empty)* |
| `UPLOAD_DIR` | Directory where complaint attachments are saved | `uploads` |
| `MAX_FILE_SIZE_MB` | Maximum attachment file size in megabytes | `5` |
| `ESCALATION_PRINCIPAL_OVERDUE_HOURS` | Hours past `deadline_at` before escalating from Level 1 (HOD) to Level 2 (Principal) | `24` |
| `DUPLICATE_SIMILARITY_THRESHOLD` | Minimum TF-IDF cosine similarity (`0.0–1.0`) for duplicate suggestions | `0.45` |

---

## Important API Endpoints

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

### Health & Authentication (`/api/users`)

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/health` | Public | Service health and version check |
| `GET` | `/api/users/health` | Public | Users router health check |
| `POST` | `/api/users/login` | Public | Unified login (email, admission number, or admin username) returning JWT & `redirect_url` |
| `POST` | `/api/users/student/register` | Public | Register a new student account (`name`, `email`, `admission_number`, `password`) |
| `POST` | `/api/users/student/login` | Public | Backward-compatible student login (`identifier` / `email` / `admission_number` + `password`) |
| `POST` | `/api/users/student/{user_id}/setup-token` | Admin | Issue a single-use expiring password setup token (`1–72` hours) |
| `POST` | `/api/users/student/setup-password` | Public (Token) | Complete password setup/reset using a valid setup token |
| `POST` | `/api/users/authority/login` | Public | Backward-compatible login for `authority`, `hod`, and `principal` (aliased at `/api/users/staff/login`) |
| `POST` | `/api/users/admin/login` | Public | Backward-compatible administrator login (`username` or `email` + `password`) |
| `GET` | `/api/users/me` | Authenticated | Return current user's profile, role, and department |

### Complaints, ML Prediction & Duplicates (`/api/complaints`)

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/complaints/stats` | Public | Real-time aggregate counts (`total`, `pending`, `in_progress`, `resolved`, `reopened`, `overdue`, `resolution_percentage`, etc.; no PII) |
| `GET` | `/api/complaints/my-stats` | Student | Real-time complaint statistics scoped to the authenticated student |
| `GET` | `/api/complaints/predict-category` | Authenticated | Predict category, priority, confidence scores, and priority `top_factors` for `text` |
| `POST` | `/api/complaints/json` | Student / Admin | Submit a complaint via JSON with ML category/priority fallback and auto-assignment |
| `POST` | `/api/complaints/` | Student / Admin | Submit a complaint via multipart form with optional file attachment |
| `GET` | `/api/complaints/` | Authenticated | List complaints scoped to role (plus `potential_duplicate_count` for non-students) |
| `GET` | `/api/complaints/{complaint_id}` | Owner / Scoped Authority / Admin | Fetch complaint details with anonymous masking for non-owners |
| `PUT` | `/api/complaints/{complaint_id}` | Scoped Authority / Admin | Update status, priority, assignee, department, resolution remarks, and internal notes |
| `PATCH` | `/api/complaints/{complaint_id}/edit` | Owner Student | Edit title/description while status is `Pending` or `Assigned` |
| `POST` | `/api/complaints/{complaint_id}/reopen` | Owner Student | Reopen a `Resolved` complaint with a reason (`min_length=5`) |
| `POST` | `/api/complaints/{complaint_id}/rate` | Owner Student | Submit `1–5` star rating and optional feedback on `Resolved`/`Closed` complaints |
| `GET` / `POST` | `/api/complaints/{complaint_id}/comments` | Owner / Scoped Authority / Admin | View or post comments (`is_internal` restricted to non-students) |
| `GET` | `/api/complaints/{complaint_id}/timeline` | Owner / Scoped Authority / Admin | Retrieve lifecycle & escalation history |
| `GET` | `/api/complaints/{complaint_id}/duplicates` | Scoped Authority / Admin | Get TF-IDF cosine-similarity duplicate suggestions |
| `POST` | `/api/complaints/{complaint_id}/duplicates/reject` | Scoped Authority / Admin | Dismiss a candidate complaint ID so it is no longer suggested |
| `POST` | `/api/complaints/{complaint_id}/duplicates/merge` | Scoped Authority / Admin | Close duplicate complaint and link `merged_into_id` to primary complaint |
| `GET` | `/api/complaints/analytics` | Admin | Full analytics payload (monthly trends, department & staff metrics, SLA breaches, avg rating) |
| `POST` | `/api/complaints/bulk-update` | Admin | Bulk-update statuses across multiple complaint IDs |
| `DELETE` | `/api/complaints/clear-all` | Admin | Delete all complaints and complaint status history |

### Authority/Staff, Notifications & Admin Operations

| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/staff/dashboard/me` | Authority / HOD / Principal | Role-scoped statistics (`assigned` for Authority, `department` for HOD, `university` for Principal), trends & department performance |
| `GET` | `/api/staff/dashboard/complaints` | Authority / HOD / Principal | Scoped complaint queue (supports `?assigned_only=true`) with `potential_duplicate_count` |
| `GET` / `POST` | `/api/staff/` | Admin / HOD (`GET`), Admin (`POST`) | List department/all authorities or create an `authority`/`hod`/`principal` user |
| `PUT` / `DELETE` | `/api/staff/{staff_id}` | Admin | Update or deactivate an authority/HOD/principal account |
| `GET` | `/api/notifications/` | Authenticated | History-derived notification feed scoped by role |
| `GET` | `/api/notifications/unread-count` | Authenticated | Count of recent `Escalated` events visible to the user |
| `POST` | `/api/notifications/mark-read` | Authenticated | Stateless acknowledgment endpoint |
| `POST` | `/api/admin/run-escalation` | HOD / Principal / Admin | Run deadline-based Level 1 / Level 2 escalation check on demand |
| `GET` / `PATCH` | `/api/admin/users`, `/api/admin/users/{user_id}/status` | Admin | List users by role and activate/deactivate accounts |
| `GET` / `POST` / `PUT` | `/api/admin/departments`, `/api/admin/departments/{dept_id}` | Admin | List, create, or update departments and SLA `deadline_hours` |
| `GET` | `/api/admin/audit-logs` | Admin | Derived audit log of complaint history events |
| `GET` | `/api/admin/reports/complaints/csv` | Admin | Download filtered complaints as CSV |
| `GET` | `/api/admin/reports/analytics/json` | Admin | Download analytics summary as JSON |
| `GET` | `/api/admin/backup` | Admin | Export 4-table database state as JSON (password/token hashes excluded) |
| `GET` | `/api/admin/system/stats` | Admin | Total students, active authorities, departments, and analytics |

---

## Screenshots

> Add captured screenshots to a `docs/screenshots/` folder and update the image paths below before publishing.

| View | Preview |
|---|---|
| Landing Page | `![Landing Page Placeholder](docs/screenshots/landing-page.png)` |
| Student Dashboard | `![Student Dashboard Placeholder](docs/screenshots/student-dashboard.png)` |
| Authority / HOD / Principal Portal | `![Authority Portal Placeholder](docs/screenshots/authority-portal.png)` |
| Admin Analytics & Control Center | `![Admin Dashboard Placeholder](docs/screenshots/admin-dashboard.png)` |

---

## Testing

The repository includes 8 `pytest` test suites under `backend/tests/` (`36` test functions total):

| Test File | Scope |
|---|---|
| `backend/tests/test_phase2_auth_and_db.py` | Isolated legacy-to-4-table DB migration & FK enforcement, student registration/password rules, setup tokens, ownership & anonymous privacy, escalation levels |
| `backend/tests/test_phase3_student_portal.py` | Student registration/login/`/me`, setup token edge cases, student notifications, reopen workflow, student frontend markup checks |
| `backend/tests/test_phase4_portals.py` | Authority/HOD/Principal isolation & reassignment rules, admin user management & account toggle, portal frontend markup checks |
| `backend/tests/test_phase5_ml.py` | Clean model loading without `InconsistentVersionWarning`, 6-category & 3-priority predictions, fallbacks, evaluation report integrity, FastAPI ML integration |
| `backend/tests/test_phase6_escalation_and_duplicates.py` | Department SLA deadlines, repeated escalation idempotency, TF-IDF duplicate suggestions, reject/merge isolation & anonymous masking |
| `backend/tests/test_phase7_e2e.py` | End-to-end 5-role workflow, duplicate audit trail, and live Uvicorn check verifying no background periodic scheduler auto-escalates without `run-escalation` |
| `backend/tests/test_phase8_lifecycle_and_stats.py` | Non-destructive lifecycle column migration, real-time DB counting & reopen reversal, strict `Resolved` vs `Closed`, transition guards, role-scoped dashboard stats & markup |
| `backend/tests/test_phase9_unified_auth.py` | Unified `POST /api/users/login` across all 5 roles, admission-number & case-insensitive email login, `redirect_url`, RBAC isolation, backward compatibility & `login.html` wiring |

### Running Tests

Run from the `backend/` directory so `app` is on Python's module search path:

```bash
cd backend
python -m pytest -v
```

### Verified Local Test Run

When `python -m pytest -v` was executed against the repository in `backend/`:
- **36 passed, 0 failed** (all 36 collected tests across Phases 2–9 passed; `test_source_and_backup_databases_untouched` automatically skips on fresh checkouts where gitignored local `.db` files are absent).

---

## Known Limitations

- **No Periodic Background Escalation Scheduler:** Deadline escalation (`run_escalation`) runs only on FastAPI server startup (`lifespan`) and when manually triggered via `POST /api/admin/run-escalation`. An always-running server will not automatically escalate newly overdue complaints without an external cron job or manual trigger.
- **Polling-Based Notifications Without Persistent Read State:** Notifications are derived on the fly from `ComplaintStatusHistory` and polled every 30 seconds by the frontend; there are no WebSockets or email/SMTP notifications, and `POST /api/notifications/mark-read` does not persist per-user read status in the database.
- **SQLite-Focused Configuration:** While SQLAlchemy is used, `backend/requirements.txt` does not include PostgreSQL/MySQL drivers, and `get_analytics()` uses SQLite-specific `func.strftime("%Y-%m", ...)`. No cloud deployment manifests (`render.yaml`, `vercel.json`, `Procfile`) exist in the active project directory.
- **Small ML Priority Dataset:** The category classifier is trained on `536` deduplicated samples and the priority classifier on `75` curated samples (`25` per class), so real-world edge-case phrasing may trigger low-confidence fallbacks.
- **Unwired UI / Legacy Copy Gaps:**
  - `PATCH /api/complaints/{complaint_id}/edit` is implemented in the backend, but no edit UI is currently wired in `frontend/student-dashboard.html`.
  - The Admin Dashboard **"Sample Data"** button (`loadSampleData()` in `frontend/script.js`) attempts to submit complaints as an admin for admission numbers that do not exist unless those student accounts have already been created.

---

## Future Improvements

- Add an optional scheduled background task (e.g., APScheduler or external cron trigger) for continuous SLA escalation checks.
- Store per-user notification read states in the database and add optional WebSocket or email delivery channels.
- Wire the student complaint edit flow (`PATCH /api/complaints/{complaint_id}/edit`) into `student-dashboard.html`.
- Expand the labeled training dataset for both category and priority models using real anonymized campus tickets.
- Add database-agnostic date aggregation and production deployment manifests (Docker / PostgreSQL driver support) if hosting outside local SQLite.
- Fix `loadSampleData()` in `frontend/script.js` or seed matching student accounts before demo submission.

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
