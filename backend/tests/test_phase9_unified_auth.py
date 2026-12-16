import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.auth import get_password_hash
from app.database import Base, get_db
from app.main import app
from app.models import Department, User


@pytest.fixture()
def unified_auth_client(tmp_path):
    db_file = tmp_path / "test_phase9.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    dept = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=24)
    db.add(dept)
    db.flush()

    db.add_all([
        User(
            id=1, name="System Admin", email="admin@uni.edu", username="admin",
            hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
        ),
        User(
            id=101, name="Hostel Warden", email="warden@uni.edu",
            hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
        ),
        User(
            id=102, name="Hostel HOD", email="hod@uni.edu",
            hashed_password=get_password_hash("HodPass12"), role="hod", department_id=1, is_active=True,
        ),
        User(
            id=103, name="Campus Principal", email="principal@uni.edu",
            hashed_password=get_password_hash("PrinPass1"), role="principal", is_active=True,
        ),
        User(
            id=104, name="Inactive Authority", email="inactive@uni.edu",
            hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=False,
        ),
        User(
            id=1001, name="Migrated Student", email="migrated@uni.edu", admission_number="2024MIG01",
            hashed_password=None, password_setup_required=True, role="student", is_active=True,
        ),
    ])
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
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def test_unified_login_redirects_all_roles_and_supports_admission_number(unified_auth_client):
    client = unified_auth_client

    # Register a new student
    r_reg = client.post(
        "/api/users/student/register",
        json={
            "name": "Priya Nair",
            "email": "priya@uni.edu",
            "admission_number": "2024UNI01",
            "password": "StudentPass1",
        },
    )
    assert r_reg.status_code == 201
    assert r_reg.json()["redirect_url"] == "student-dashboard.html"

    cases = [
        ("priya@uni.edu", "StudentPass1", "student", "student-dashboard.html"),
        ("PRIYA@UNI.EDU", "StudentPass1", "student", "student-dashboard.html"),
        ("2024UNI01", "StudentPass1", "student", "student-dashboard.html"),
        ("warden@uni.edu", "AuthPass1", "authority", "staff-dashboard.html"),
        ("hod@uni.edu", "HodPass12", "hod", "staff-dashboard.html"),
        ("principal@uni.edu", "PrinPass1", "principal", "staff-dashboard.html"),
        ("admin@uni.edu", "AdminPass1", "admin", "admin-dashboard.html"),
        ("admin", "AdminPass1", "admin", "admin-dashboard.html"),
    ]
    tokens = {}
    for ident, pw, expected_role, expected_url in cases:
        res = client.post("/api/users/login", json={"identifier": ident, "password": pw})
        assert res.status_code == 200, f"Failed for {ident}: {res.text}"
        body = res.json()
        assert body["user_role"] == expected_role
        assert body["redirect_url"] == expected_url
        me = client.get("/api/users/me", headers={"Authorization": f"Bearer {body['access_token']}"})
        assert me.status_code == 200 and me.json()["role"] == expected_role
        tokens[expected_role] = body["access_token"]

    # Role-based access restrictions still apply to unified tokens
    assert client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {tokens['student']}"}).status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['student']}"}).status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['authority']}"}).status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['principal']}"}).status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['admin']}"}).status_code == 200


def test_unified_login_validation_and_backward_compatibility(unified_auth_client):
    client = unified_auth_client

    # Empty identifier -> 400
    assert client.post("/api/users/login", json={"identifier": "  ", "password": "Password1"}).status_code == 400

    # Wrong password -> 401
    assert client.post("/api/users/login", json={"identifier": "warden@uni.edu", "password": "WrongPassword"}).status_code == 401

    # Inactive user -> 403
    r_inact = client.post("/api/users/login", json={"identifier": "inactive@uni.edu", "password": "AuthPass1"})
    assert r_inact.status_code == 403

    # Migrated student needing setup -> 403
    r_mig = client.post("/api/users/login", json={"identifier": "2024MIG01", "password": "AnyPassword1"})
    assert r_mig.status_code == 403
    assert "setup" in r_mig.json()["detail"].lower()

    # Legacy login endpoints remain functional
    assert client.post("/api/users/authority/login", json={"email": "warden@uni.edu", "password": "AuthPass1"}).status_code == 200
    assert client.post("/api/users/staff/login", json={"email": "hod@uni.edu", "password": "HodPass12"}).status_code == 200
    assert client.post("/api/users/admin/login", json={"username": "admin", "password": "AdminPass1"}).status_code == 200


def test_unified_frontend_login_wiring():
    frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
    with open(os.path.join(frontend_dir, "login.html"), encoding="utf-8") as f:
        login_html = f.read()
    with open(os.path.join(frontend_dir, "script.js"), encoding="utf-8") as f:
        js = f.read()

    assert 'id="unifiedLoginForm"' in login_html
    assert 'id="unifiedIdentifier"' in login_html
    assert 'id="unifiedPassword"' in login_html
    assert "/api/users/login" in js
    assert "performUnifiedLogin" in js
    assert "ROLE_REDIRECTS" in js
