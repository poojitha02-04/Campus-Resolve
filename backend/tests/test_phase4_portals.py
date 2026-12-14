import os
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import crud
from app.auth import get_password_hash
from app.database import Base, get_db
from app.main import app
from app.models import Department, User

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.abspath(os.path.join(BACKEND_DIR, "..", "frontend"))


@pytest.fixture()
def portal_client(tmp_path):
    db_file = tmp_path / "test_phase4.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    d_hostel = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=48)
    d_it = Department(id=2, name="IT Team", code="IT", handles_category="IT Support", deadline_hours=24)
    db.add_all([d_hostel, d_it])
    db.flush()

    admin = User(
        id=1, name="System Admin", email="admin@uni.edu", username="admin",
        hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
    )
    auth_hostel_1 = User(
        id=101, name="Hostel Warden 1", email="warden1@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    auth_hostel_2 = User(
        id=102, name="Hostel Warden 2", email="warden2@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    auth_it = User(
        id=103, name="IT Officer", email="it@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=2, is_active=True,
    )
    hod_hostel = User(
        id=104, name="Hostel HOD", email="hod.hostel@uni.edu",
        hashed_password=get_password_hash("HodPass12"), role="hod", department_id=1, is_active=True,
    )
    principal = User(
        id=105, name="Campus Principal", email="principal@uni.edu",
        hashed_password=get_password_hash("PrinPass1"), role="principal", is_active=True,
    )
    migrated_student = User(
        id=1001, name="Migrated Student", email="mig@uni.edu", admission_number="2024MIG99",
        hashed_password=None, password_setup_required=True, role="student", is_active=True,
    )
    db.add_all([admin, auth_hostel_1, auth_hostel_2, auth_it, hod_hostel, principal, migrated_student])
    db.commit()
    db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _login(client, url, payload, expected=(200,)):
    r = client.post(url, json=payload)
    assert r.status_code in expected, r.text
    return r.json()["access_token"]


def test_authority_hod_principal_isolation_and_permissions(portal_client):
    client, _ = portal_client

    # Register student and submit one anonymous Hostel complaint & one IT complaint
    s_tok = _login(
        client, "/api/users/student/register",
        {"name": "Riya Sen", "email": "riya@uni.edu", "admission_number": "2024RS01", "password": "Password1"},
        expected=(201,),
    )
    hostel_cid = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Broken hostel corridor lights",
            "description": "Corridor lights on floor 3 have not worked for a week.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    ).json()["complaint_id"]
    it_cid = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Campus portal password error",
            "description": "Student ERP portal fails to load grades page.",
            "category": "IT Support",
            "is_anonymous": False,
        },
    ).json()["complaint_id"]

    warden1_tok = _login(client, "/api/users/authority/login", {"email": "warden1@uni.edu", "password": "AuthPass1"})
    it_tok = _login(client, "/api/users/authority/login", {"email": "it@uni.edu", "password": "AuthPass1"})
    hod_tok = _login(client, "/api/users/authority/login", {"email": "hod.hostel@uni.edu", "password": "HodPass12"})
    prin_tok = _login(client, "/api/users/authority/login", {"email": "principal@uni.edu", "password": "PrinPass1"})

    # Authority department isolation
    w1_list = [c["complaint_id"] for c in client.get("/api/staff/dashboard/complaints", headers={"Authorization": f"Bearer {warden1_tok}"}).json()]
    assert hostel_cid in w1_list and it_cid not in w1_list
    assert client.get(f"/api/complaints/{it_cid}", headers={"Authorization": f"Bearer {warden1_tok}"}).status_code == 403
    assert client.get("/api/staff/", headers={"Authorization": f"Bearer {warden1_tok}"}).status_code == 403
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {warden1_tok}"}).status_code == 403

    # Authority notifications scoped to own department
    w1_notifs = client.get("/api/notifications/", headers={"Authorization": f"Bearer {warden1_tok}"}).json()
    assert all(n["complaint_id"] != it_cid for n in w1_notifs)

    # HOD sees department dashboard breakdown & ONLY own department authorities
    hod_dash = client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {hod_tok}"}).json()
    assert hod_dash["role"] == "hod"
    assert "by_status" in hod_dash and "by_priority" in hod_dash
    hod_staff = client.get("/api/staff/", headers={"Authorization": f"Bearer {hod_tok}"}).json()
    assert {s["id"] for s in hod_staff}.issubset({101, 102, 104})
    assert all(s["department"] == "Hostel Management" for s in hod_staff)

    # HOD can assign within own department, CANNOT assign to IT department
    assert client.put(
        f"/api/complaints/{hostel_cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Assigned", "assigned_authority_id": 103},
    ).status_code == 400
    r_assign = client.put(
        f"/api/complaints/{hostel_cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Assigned", "assigned_authority_id": 102, "resolution_remarks": "Assigned to Warden 2"},
    )
    assert r_assign.status_code == 200
    assert r_assign.json()["assigned_staff_id"] == 102

    # HOD can trigger escalation endpoint
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {hod_tok}"}).status_code == 200

    # Principal sees NO non-escalated complaints initially
    assert client.get(f"/api/complaints/{hostel_cid}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403
    assert client.get("/api/staff/dashboard/complaints", headers={"Authorization": f"Bearer {prin_tok}"}).json() == []

    # Escalate hostel complaint -> Principal can now view & update, with anonymous identity still masked
    client.put(
        f"/api/complaints/{hostel_cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Escalated", "resolution_remarks": "Escalating overdue hostel lighting issue."},
    )
    p_view = client.get(f"/api/complaints/{hostel_cid}", headers={"Authorization": f"Bearer {prin_tok}"})
    assert p_view.status_code == 200
    assert p_view.json()["student_name"] == "Anonymous Student"
    assert p_view.json()["admission_number"] == "ANONYMOUS"
    assert p_view.json()["student_email"] == "anonymous@hidden.local"

    # Authority posts internal note -> visible to Principal/HOD/Authority, hidden from Student
    client.post(
        f"/api/complaints/{hostel_cid}/comments",
        headers={"Authorization": f"Bearer {warden1_tok}"},
        json={"comment_text": "Vendor quoted Rs 1500 internally", "is_internal": True},
    )
    assert len(client.get(f"/api/complaints/{hostel_cid}/comments", headers={"Authorization": f"Bearer {prin_tok}"}).json()) == 1
    assert client.get(f"/api/complaints/{hostel_cid}/comments", headers={"Authorization": f"Bearer {s_tok}"}).json() == []

    # Principal cannot access admin-only user list
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403


def test_admin_user_management_tokens_and_account_toggle(portal_client):
    client, _ = portal_client

    admin_tok = _login(client, "/api/users/admin/login", {"username": "admin", "password": "AdminPass1"})
    warden_tok = _login(client, "/api/users/authority/login", {"email": "warden1@uni.edu", "password": "AuthPass1"})

    # Non-admin blocked from admin user-management endpoints
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {warden_tok}"}).status_code == 403
    assert client.patch(
        "/api/admin/users/1001/status",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"is_active": False},
    ).status_code == 403

    # Admin creates new Principal and new HOD
    r_new_hod = client.post(
        "/api/staff/",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "name": "IT HOD",
            "email": "hod.it@uni.edu",
            "password": "Password1",
            "role": "hod",
            "department": "IT Team",
        },
    )
    assert r_new_hod.status_code == 200
    assert r_new_hod.json()["role"] == "hod"

    r_new_prin = client.post(
        "/api/staff/",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "name": "Vice Principal",
            "email": "vp@uni.edu",
            "password": "Password1",
            "role": "principal",
        },
    )
    assert r_new_prin.status_code == 200
    assert r_new_prin.json()["role"] == "principal"

    # Admin lists all users
    users = client.get("/api/admin/users", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    assert any(u["email"] == "mig@uni.edu" and u["password_setup_required"] is True for u in users)

    # Admin cannot deactivate self
    assert client.patch(
        "/api/admin/users/1/status",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"is_active": False},
    ).status_code == 400

    # Admin deactivates warden1 -> existing JWT fails immediately; reactivating restores login
    assert client.patch(
        "/api/admin/users/101/status",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"is_active": False},
    ).status_code == 200
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {warden_tok}"}).status_code == 403

    assert client.patch(
        "/api/admin/users/101/status",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"is_active": True},
    ).status_code == 200
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {warden_tok}"}).status_code == 200

    # Admin issues single-use student setup token & student completes onboarding
    tok_res = client.post("/api/users/student/1001/setup-token", headers={"Authorization": f"Bearer {admin_tok}"})
    assert tok_res.status_code == 200
    raw_token = tok_res.json()["setup_token"]
    r_setup = client.post(
        "/api/users/student/setup-password",
        json={"token": raw_token, "new_password": "StudentPass9"},
    )
    assert r_setup.status_code == 200

    # Anonymous complaint identity stays masked in Admin CSV export too
    s_tok = r_setup.json()["access_token"]
    client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Anonymous IT room noise",
            "description": "Cooling fan in server room next to classroom is very loud.",
            "category": "IT Support",
            "is_anonymous": True,
        },
    )
    csv_res = client.get("/api/admin/reports/complaints/csv", headers={"Authorization": f"Bearer {admin_tok}"})
    assert csv_res.status_code == 200
    assert "Anonymous Student" in csv_res.text
    assert "mig@uni.edu" not in csv_res.text


def test_phase4_frontend_markup_and_token_safety():
    with open(os.path.join(FRONTEND_DIR, "staff-dashboard.html"), encoding="utf-8") as f:
        staff_html = f.read()
    with open(os.path.join(FRONTEND_DIR, "admin-dashboard.html"), encoding="utf-8") as f:
        admin_html = f.read()
    with open(os.path.join(FRONTEND_DIR, "script.js"), encoding="utf-8") as f:
        js = f.read()

    for marker in ['id="authorityRunEscalation"', 'id="staffAssignAuthority"', 'id="staffFilterEscalated"']:
        assert marker in staff_html
    assert "window.loadStaffComplaints" not in staff_html  # inline overrides removed

    for marker in ['id="usersTable"', 'id="setupTokenModal"', 'id="issuedSetupTokenValue"', 'id="newStaffRole"', 'id="addDeptModal"']:
        assert marker in admin_html

    # Setup tokens must never be persisted to storage or logged
    assert not re.search(r"(localStorage|sessionStorage)\.setItem\([^)]*setup_token", js, re.IGNORECASE)
    assert not re.search(r"console\.(log|error|warn)\([^)]*setup_token", js, re.IGNORECASE)
    assert "downloadWithAuth" in js
