# Campus Resolve – AI-Assisted University Grievance Management System

Campus Resolve is an AI-assisted university grievance management system designed to simplify and streamline the process of submitting, managing, tracking, and resolving student complaints. It provides a centralized platform connecting students, department authorities, Heads of Departments (HODs), principals, and administrators.

The system uses machine learning to assist with complaint classification and priority prediction, while automated department routing, complaint lifecycle management, SLA tracking, and escalation workflows help improve grievance handling and transparency.

## Features

### Student Portal
- Student self-registration and authentication.
- Login using email or admission number.
- Submit grievances with descriptions and file attachments.
- Anonymous complaint submission.
- ML-based complaint category and priority suggestions.
- View personal complaint statistics and complaint history.
- Track complaint status through a detailed timeline.
- Add public comments to complaints.
- Reopen resolved complaints with a reason.
- Rate resolved or closed complaints.

### Authority Portal
- Authority login and role-based access.
- View assigned complaints and department complaint queues.
- Update complaint status and priority.
- Add remarks and internal notes.
- Communicate through public and internal comments.
- Review potential duplicate complaints.
- Merge or reject duplicate suggestions within the permitted scope.
- View assigned complaint statistics.

### HOD Portal
- View department-level grievance statistics.
- Monitor monthly complaint trends and resolution rates.
- Reassign complaints within the department.
- Trigger manual complaint escalation.
- Monitor department complaint progress.

### Principal Portal
- View university-wide grievance statistics.
- Analyze department-wise complaint distribution and performance.
- Access complaints escalated to higher levels or directly assigned.
- Update complaint status and add internal notes.
- Trigger manual escalation.

### Admin Portal
- View overall system metrics and analytics.
- Monitor complaint statistics through six Chart.js charts.
- View department performance.
- Filter complaints and perform bulk status updates.
- Manage student accounts, activation status, and setup tokens.
- Create, update, and manage authority, HOD, and principal accounts.
- Manage departments and SLA deadlines.
- Access audit logs.
- Export complaint data in CSV format.
- Export analytics in JSON format.
- Generate database backups with sensitive secrets excluded.
- Switch between light and dark themes.

### Machine Learning and Complaint Management
- Automated complaint category classification.
- Automated complaint priority prediction.
- TF-IDF-based text feature extraction.
- Logistic Regression classification models.
- Confidence-based prediction thresholds.
- Top-factor explainability for model predictions.
- Cosine similarity-based duplicate complaint detection.
- Automatic department routing based on complaint category.
- Complaint assignment and lifecycle management.
- State-machine-based complaint status transition validation.
- Resolution time tracking.
- SLA deadline monitoring.
- Two-level escalation workflow: HOD followed by Principal.
- Complaint status history and audit tracking.

### Notification System
- In-app notifications derived from complaint status history.
- Notification updates polled by the frontend every 30 seconds.

## System Architecture

The system follows a client-server architecture. The frontend communicates with the FastAPI backend through REST APIs. The backend handles authentication, role-based access, complaint processing, machine learning predictions, database operations, and grievance workflows.

```mermaid
flowchart TD
    U[Users]
    U --> S[Student Portal]
    U --> A[Authority Portal]
    U --> H[HOD Portal]
    U --> P[Principal Portal]
    U --> AD[Admin Portal]

    S --> FE[Frontend - HTML, CSS, JavaScript]
    A --> FE
    H --> FE
    P --> FE
    AD --> FE

    FE --> API[FastAPI REST API]

    API --> AUTH[Authentication and RBAC]
    API --> CR[Complaint Management]
    API --> ML[Machine Learning Services]
    API --> WF[Workflow and SLA Management]
    API --> NOT[Notification and Audit Services]

    AUTH --> DB[(SQLite Database)]
    CR --> DB
    WF --> DB
    NOT --> DB

    ML --> CAT[Category Classification]
    ML --> PRI[Priority Prediction]
    ML --> DUP[Duplicate Detection]

    CR --> FILE[File Attachment Storage]
    CR --> ROUTE[Department Routing and Assignment]
    WF --> ESC[Escalation Management]
```

## Tech Stack

| Component | Technologies |
|---|---|
| **Frontend** | HTML5, CSS3, Vanilla JavaScript |
| **Backend** | Python, FastAPI, Uvicorn |
| **Database** | SQLite, SQLAlchemy |
| **Machine Learning** | Scikit-learn, Logistic Regression, TF-IDF |
| **Data Processing** | NumPy, Pandas |
| **Authentication** | JWT, bcrypt |
| **Data Visualization** | Chart.js |
| **API Testing** | Pytest, HTTPX, FastAPI TestClient |
| **Version Control** | Git, GitHub |

## User Roles

The application supports five distinct user roles across three main portal experiences.

| Role | Portal | Responsibilities |
|---|---|---|
| **Student** | Student Portal | Submit grievances, track progress, comment, and provide feedback |
| **Authority** | Staff Portal | Handle assigned complaints and update complaint progress |
| **HOD** | Staff Portal | Manage department grievances and escalations |
| **Principal** | Staff Portal | Monitor university-level grievances and higher-level escalations |
| **Admin** | Admin Portal | Manage users, departments, SLAs, complaints, and system analytics |

## Machine Learning Models

Campus Resolve uses machine learning to assist with complaint categorization and priority prediction.

### 1. Complaint Category Classification
- Algorithm: Logistic Regression.
- Feature extraction: TF-IDF.
- Number of categories: 6.
- Training samples: 536.
- Held-out test accuracy: 85.58%.

### 2. Complaint Priority Prediction
- Algorithm: Logistic Regression.
- Feature extraction: TF-IDF.
- Number of priority classes: 3.
- Training samples: 75.
- Held-out test accuracy: 93.33%.

### Additional ML Capabilities
- StratifiedGroupKFold-based model evaluation.
- Confidence thresholds for prediction suggestions.
- Top-factor explainability.
- TF-IDF cosine similarity for duplicate complaint detection.

*The reported accuracy values are from the project's held-out evaluation results.*

## Complaint Lifecycle and Escalation

The system manages complaints through a controlled lifecycle with validated status transitions.

1. A student submits a complaint through the student portal.
2. The ML service suggests a complaint category and priority.
3. The system routes the complaint to the appropriate department.
4. The complaint is assigned to the relevant authority.
5. The authority reviews the complaint and updates its status.
6. The complaint's progress is recorded in its status history.
7. SLA deadlines are monitored for overdue complaints.
8. Escalation can proceed to the HOD and then the Principal.
9. The complaint is resolved and the student can provide a rating.

The system supports startup-based and manually triggered SLA escalation checks. It does not currently run a periodic background escalation scheduler.

## Database and Data Management

The application uses SQLite with SQLAlchemy for database operations.

Key data areas include:
- User accounts and role information.
- Department information.
- Complaint records and attachments.
- Complaint status history.
- Complaint comments and internal notes.
- SLA and escalation information.
- Audit records.

## Project Structure

```text
Campus-Resolve/
│
├── backend/
│   ├── app/
│   │   ├── routes/
│   │   │   ├── complaints.py
│   │   │   ├── staff.py
│   │   │   └── users.py
│   │   ├── services/
│   │   ├── auth.py
│   │   ├── config.py
│   │   ├── crud.py
│   │   ├── database.py
│   │   ├── models.py
│   │   └── schemas.py
│   │
│   ├── tests/
│   ├── backups/
│   ├── migrate_lifecycle_columns.py
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/
│   ├── admin-dashboard.html
│   ├── admin-login.html
│   ├── index.html
│   ├── login.html
│   ├── staff-dashboard.html
│   ├── staff-login.html
│   ├── student-dashboard.html
│   ├── script.js
│   └── style.css
│
├── .gitignore
└── README.md
```

## Testing

The project includes automated tests covering authentication, database operations, complaint workflows, lifecycle management, analytics, and unified login.

**Latest verified test results:**
- Total tests passed: 36
- Failed tests: 0
- Test framework: Pytest

## How to Run the Project

### Prerequisites

- Python 3.10 or later (use a version compatible with the project's dependencies).
- Git.
- A modern web browser.

### 1. Clone the Repository

```bash
git clone https://github.com/poojitha02-04/Campus-Resolve.git
cd Campus-Resolve
```

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Create a local `.env` file using `.env.example` as a reference and configure the required application settings and database connection.

Start the FastAPI server:

```bash
uvicorn app.main:app --reload
```

- **Backend URL:** http://127.0.0.1:8000
- **API Documentation:** http://127.0.0.1:8000/docs

### 3. Frontend Setup

Open another terminal and navigate to the frontend directory:

```bash
cd frontend
```

Run the frontend using a local static development server, such as the VS Code Live Server extension.

Open the local frontend URL provided by the server.

## Security and Configuration

- Environment variables are used for application secrets and configuration.
- Passwords are stored using bcrypt hashing.
- JWT-based authentication is used for user sessions.
- Role-based access control restricts access to role-specific operations.
- Local database files, environment secrets, backups, and uploaded files should not be committed to the public repository.

## GitHub Repository

**Repository:** https://github.com/poojitha02-04/Campus-Resolve

---

Campus Resolve brings together machine learning-assisted complaint processing, centralized grievance management, role-based dashboards, and structured escalation workflows to make university grievance handling more organized, transparent, and efficient.
