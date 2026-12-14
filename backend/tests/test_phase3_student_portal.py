import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.auth import get_password_hash, hash_setup_token
from app.database import Base, get_db
from app.main import app
from app.models import Department, User

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.abspath(os.path.join(BACKEND_DIR, "..", "frontend"))


@pytest.fixture()
def student_portal_client(tmp_path):
    db_file = tmp_path / "test_phase3.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    dept = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=48)
    dept_it = Department(id=2, name="IT Team", code="IT", handles_category="IT Support", deadline_hours=24)
    db.add_all([dept, dept_it])
    db.flush()

    admin = User(
        id=1, name="Admin", email="admin@uni.edu", username="admin",
        hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
    )
    auth = User(
        id=101, name="Hostel Warden", email="warden@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    migrated = User(
        id=1001, name="Legacy Student", email="legacy@uni.edu", admission_number="2024LEG01",
        hashed_password=None, password_setup_required=True, role="student", is_active=True,
    )
    db.add_all([admin, auth, migrated])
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


def test_student_registration_login_and_session_me(student_portal_client):
    client, _ = student_portal_client

    r_reg = client.post(
        "/api/users/student/register",
        json={
            "name": "Neha Kapoor",
            "email": "neha@uni.edu",
            "admission_number": "2024CS055",
            "password": "Student123",
        },
    )
    assert r_reg.status_code == 201
    tok = r_reg.json()["access_token"]

    r_me = client.get("/api/users/me", headers={"Authorization": f"Bearer {tok}"})
    assert r_me.status_code == 200
    assert r_me.json()["role"] == "student"
    assert r_me.json()["admission_number"] == "2024CS055"

    # Login via email and via admission_number (both using identifier field as frontend does)
    r_em = client.post("/api/users/student/login", json={"identifier": "neha@uni.edu", "password": "Student123"})
    assert r_em.status_code == 200
    r_ad = client.post("/api/users/student/login", json={"identifier": "2024CS055", "password": "Student123"})
    assert r_ad.status_code == 200

    # Invalid password rejected
    assert client.post("/api/users/student/login", json={"identifier": "neha@uni.edu", "password": "Wrong999"}).status_code == 401

    # Unauthenticated /me rejected (logout clears token client-side)
    assert client.get("/api/users/me").status_code in (401, 403)


def test_migrated_student_setup_token_edge_cases(student_portal_client):
    client, SessionLocal = student_portal_client

    # Blocked before setup
    r_pre = client.post("/api/users/student/login", json={"identifier": "2024LEG01", "password": "Password1"})
    assert r_pre.status_code == 403
    assert "setup" in r_pre.json()["detail"].lower()

    # Invalid token fails
    assert client.post(
        "/api/users/student/setup-password",
        json={"token": "nonexistent-invalid-token-1234", "new_password": "Password1"},
    ).status_code == 400

    # Admin issues token
    admin_tok = client.post("/api/users/admin/login", json={"username": "admin", "password": "AdminPass1"}).json()["access_token"]
    raw_tok = client.post(
        "/api/users/student/1001/setup-token",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()["setup_token"]

    # Setup succeeds
    r_ok = client.post("/api/users/student/setup-password", json={"token": raw_tok, "new_password": "LegacyPass1"})
    assert r_ok.status_code == 200
    assert r_ok.json()["user_role"] == "student"

    # Reused token fails
    assert client.post("/api/users/student/setup-password", json={"token": raw_tok, "new_password": "LegacyPass2"}).status_code == 400

    # Expired token fails
    db = SessionLocal()
    u = db.query(User).filter(User.id == 1001).first()
    u.setup_token_hash = hash_setup_token("expired-token-1234567890")
    u.setup_token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    db.close()
    assert client.post(
        "/api/users/student/setup-password",
        json={"token": "expired-token-1234567890", "new_password": "LegacyPass3"},
    ).status_code == 400


def test_student_complaints_notifications_privacy_and_reopen(student_portal_client):
    client, _ = student_portal_client

    tok1 = client.post(
        "/api/users/student/register",
        json={"name": "Student One", "email": "s1@uni.edu", "admission_number": "2024S101", "password": "Password1"},
    ).json()["access_token"]
    tok2 = client.post(
        "/api/users/student/register",
        json={"name": "Student Two", "email": "s2@uni.edu", "admission_number": "2024S102", "password": "Password1"},
    ).json()["access_token"]
    warden_tok = client.post("/api/users/staff/login", json={"email": "warden@uni.edu", "password": "AuthPass1"}).json()["access_token"]

    # Student 1 submits anonymous complaint; Student 2 submits standard complaint
    c1 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {tok1}"},
        json={
            "title": "Anonymous hostel drinking water alert",
            "description": "Water cooler on 3rd floor has rust contamination.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    ).json()
    c2 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {tok2}"},
        json={
            "title": "Hostel room door hinge broken",
            "description": "Door hinge in room 105 needs immediate repair.",
            "category": "Hostel",
            "is_anonymous": False,
        },
    ).json()

    # Ownership: Student 1 sees only c1; Student 2 sees only c2
    list1 = client.get("/api/complaints/", headers={"Authorization": f"Bearer {tok1}"}).json()
    list2 = client.get("/api/complaints/", headers={"Authorization": f"Bearer {tok2}"}).json()
    assert [x["complaint_id"] for x in list1] == [c1["complaint_id"]]
    assert [x["complaint_id"] for x in list2] == [c2["complaint_id"]]

    # Notifications scoped strictly to each student and mask anonymous name
    notifs1 = client.get("/api/notifications/", headers={"Authorization": f"Bearer {tok1}"}).json()
    notifs2 = client.get("/api/notifications/", headers={"Authorization": f"Bearer {tok2}"}).json()
    assert all(n["complaint_id"] == c1["complaint_id"] for n in notifs1)
    assert all(n["complaint_id"] == c2["complaint_id"] for n in notifs2)
    assert all("Student One" not in n["message"] for n in notifs1)

    # Authority sees c1 masked and posts internal note + resolves
    auth_c1 = client.get(f"/api/complaints/{c1['complaint_id']}", headers={"Authorization": f"Bearer {warden_tok}"}).json()
    assert auth_c1["student_name"] == "Anonymous Student"
    assert auth_c1["admission_number"] == "ANONYMOUS"

    client.put(
        f"/api/complaints/{c1['complaint_id']}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "admin_remarks": "Filter replaced.", "internal_notes": "Secret internal note"},
    )

    # Student 1 sees resolution_remarks, never internal_notes, and can reopen
    s1_c1 = client.get(f"/api/complaints/{c1['complaint_id']}", headers={"Authorization": f"Bearer {tok1}"}).json()
    assert s1_c1["resolution_remarks"] == "Filter replaced."
    assert s1_c1["internal_notes"] is None

    reopened = client.post(
        f"/api/complaints/{c1['complaint_id']}/reopen",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"reason": "Water still tastes metallic after filter replacement."},
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "Pending"


def test_student_portal_frontend_markup_and_security():
    with open(os.path.join(FRONTEND_DIR, "student-login.html"), encoding="utf-8") as f:
        login_html = f.read()
    with open(os.path.join(FRONTEND_DIR, "student-dashboard.html"), encoding="utf-8") as f:
        dash_html = f.read()
    with open(os.path.join(FRONTEND_DIR, "script.js"), encoding="utf-8") as f:
        js = f.read()

    # Required Student Portal UI elements
    for marker in ['id="studentLoginForm"', 'id="studentRegisterForm"', 'id="studentSetupForm"', 'id="setupTokenInput"']:
        assert marker in login_html
    assert "guestAccess" not in login_html
    assert "onrender.com" not in login_html

    for marker in ['id="complaintForm"', 'id="complaintAnonymous"', 'id="reopenSection"', 'id="reopenReasonText"']:
        assert marker in dash_html
    assert "onrender.com" not in dash_html

    # Security checks in script.js
    assert "api/users/student/register" in js
    assert "api/users/student/setup-password" in js
    assert "submitReopenComplaint" in js
    assert "escapeHtml" in js
    assert not re.search(r"console\.(log|error|warn)\([^)]*setupToken", js, re.IGNORECASE)
