
# Campus Resolve – AI-Assisted University Grievance Management System

Campus Resolve is an AI-assisted university grievance management system designed to simplify the submission, tracking, and resolution of student complaints. It connects students, department authorities, Heads of Departments (HODs), principals, and administrators through a centralized platform.

Machine learning assists with complaint category classification and priority prediction. The system also supports department routing, complaint lifecycle tracking, SLA monitoring, and escalation workflows.

## Features

- **Centralized grievance management:** Submit, manage, track, and resolve student complaints through a single platform.
- **AI-assisted classification:** Machine learning suggests complaint categories and priority levels from complaint text.
- **Automatic department routing:** Complaints are routed to the relevant department based on their category.
- **Complaint tracking:** Status history, timelines, comments, and resolution tracking provide visibility into complaint progress.
- **Duplicate detection:** Similarity analysis identifies potentially duplicate complaints for staff review.
- **SLA monitoring and escalation:** Deadline tracking supports escalation from HOD to Principal.
- **Role-based dashboards:** Separate student, staff, and admin experiences provide role-specific workflows.
- **Administration and reporting:** User and department management, analytics dashboards, audit logs, and data exports.
- **In-app notifications:** Complaint status updates are surfaced through notifications polled by the frontend.

## System Architecture

The application follows a client-server architecture. The frontend communicates with the FastAPI backend through REST APIs. The backend coordinates authentication, grievance processing, machine learning, workflow management, and data persistence.

```mermaid
flowchart TB
    subgraph USERS["USER ROLES"]
        S["Student"]
        A["Authority"]
        H["HOD"]
        P["Principal"]
        AD["Admin"]
    end

    subgraph FRONTEND["FRONTEND - HTML, CSS, JavaScript"]
        UI["Student Portal | Staff Portal | Admin Portal"]
    end

    subgraph BACKEND["BACKEND - FASTAPI"]
        API["REST API"]
        AUTH["Authentication and RBAC"]
        CM["Complaint Management"]
        ML["Machine Learning Services"]
        WF["Workflow and SLA Management"]
        AN["Analytics and Audit Logs"]
        NT["In-App Notifications"]
    end

    subgraph MACHINE_LEARNING["MACHINE LEARNING"]
        C["Category Classification"]
        PR["Priority Prediction"]
        D["Duplicate Detection"]
    end

    subgraph STORAGE["DATABASE AND FILE STORAGE"]
        DB[("SQLite Database")]
        FS["Complaint Attachments"]
        MODEL["Trained ML Models"]
    end

    S --> UI
    A --> UI
    H --> UI
    P --> UI
    AD --> UI

    UI <--> API

    API --> AUTH
    API --> CM
    API --> ML
    API --> WF
    API --> AN
    API --> NT

    ML --> C
    ML --> PR
    ML --> D

    C --> MODEL
    PR --> MODEL

    AUTH <--> DB
    CM <--> DB
    WF <--> DB
    AN <--> DB
    NT --> DB

    CM --> FS
    CM --> WF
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
| **Testing** | Pytest, HTTPX, FastAPI TestClient |
| **Version Control** | Git, GitHub |

## User Roles

The application supports five roles across three portal experiences:

| Portal | Roles |
|---|---|
| **Student Portal** | Student |
| **Staff Portal** | Authority, HOD, Principal |
| **Admin Portal** | Admin |

Role-based access control ensures that users can access only the operations and information permitted for their role.

## Machine Learning Models

Campus Resolve uses two Logistic Regression models with TF-IDF text features.

### 1. Complaint Category Classification

- **Algorithm:** Logistic Regression
- **Number of categories:** 6
- **Training samples:** 536
- **Held-out test accuracy:** 85.58%

### 2. Complaint Priority Prediction

- **Algorithm:** Logistic Regression
- **Number of priority classes:** 3
- **Training samples:** 75
- **Held-out test accuracy:** 93.33%

### Additional ML Capabilities

- TF-IDF text feature extraction.
- StratifiedGroupKFold-based model evaluation.
- Confidence thresholds for prediction suggestions.
- Top-factor explainability for model predictions.
- TF-IDF cosine similarity for duplicate complaint detection.

*The reported accuracy values are from the project's held-out evaluation results.*

## Complaint Workflow and Escalation

1. A student submits a grievance through the Student Portal.
2. The ML models suggest a complaint category and priority.
3. The system routes the complaint to the relevant department and authority.
4. Staff review the complaint and update its status.
5. Complaint updates are recorded in the status history and made available to the student.
6. SLA deadlines are monitored, with escalation to the HOD and then the Principal when required.
7. After resolution, the student can rate the complaint.

SLA escalation checks are triggered at application startup or manually. A periodic background escalation scheduler is not currently implemented.

## Database and Data Management

The application uses SQLite with SQLAlchemy. Its data includes:

- User accounts and role information.
- Department information.
- Complaint records and attachment references.
- Complaint status history.
- Public comments and internal notes.
- SLA deadlines and escalation information.
- Audit records.

## Project Structure

```text
Campus-Resolve/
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
│   ├── tests/
│   ├── migrate_lifecycle_columns.py
│   ├── requirements.txt
│   └── .env.example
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
├── .gitignore
└── README.md
```

## Testing

The automated test suite covers authentication, database operations, complaint workflows, lifecycle management, analytics, and unified authentication.

- **Tests passed:** 36
- **Tests failed:** 0
- **Testing framework:** Pytest

## How to Run the Project

### Prerequisites

- Python installed with compatibility for the project's dependencies.
- Git.
- A modern web browser.
- VS Code Live Server or another static frontend server.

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

Create a local `.env` file using `.env.example` as a reference and configure the required environment variables.

Start the FastAPI server:

```bash
uvicorn app.main:app --reload
```

- **Backend URL:** http://127.0.0.1:8000
- **API Documentation:** http://127.0.0.1:8000/docs

### 3. Frontend Setup

Open a second terminal and navigate to the frontend directory:

```powershell
cd frontend
```

Open the frontend using VS Code Live Server or another static file server. Use the local URL provided by that server.

## Security and Configuration

- Application secrets and configuration are stored in environment variables.
- Passwords are hashed using bcrypt.
- JWT is used for authentication.
- Role-based access control protects role-specific operations.
- Local environment files, database files, backups, and uploaded files should remain excluded from the public repository.

## GitHub Repository

**Repository:** https://github.com/poojitha02-04/Campus-Resolve

---

Campus Resolve combines machine learning-assisted complaint processing with centralized grievance management, role-based access, analytics, and structured escalation workflows to support more organized and transparent university grievance handling.
```
