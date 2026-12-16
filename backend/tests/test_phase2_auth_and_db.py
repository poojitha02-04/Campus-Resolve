import hashlib
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import crud
from app.auth import get_password_hash, hash_setup_token
from app.database import Base, get_db
from app.main import app
from app.models import Complaint, ComplaintStatusHistory, Department, User

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
LEGACY_DB = os.path.join(ROOT_DIR, "database", "grievease.db")
BACKUP_DB = os.path.abspath(os.path.join(ROOT_DIR, "..", "backup_original", "database", "grievease.db"))
MIGRATED_DB = os.path.join(BACKEND_DIR, "grievease.db")

EXPECTED_LEGACY_SHA256 = "fc038604933f9ec94d3093ab6411b41c70acba246fab5f22c3842204a3d5b37e"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture()
def test_client(tmp_path):
    db_file = tmp_path / "test_phase2.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    # Seed minimal fixtures
    db = TestingSessionLocal()
    dept_hostel = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=48)
    dept_it = Department(id=2, name="IT Team", code="IT", handles_category="IT Support", deadline_hours=24)
    db.add_all([dept_hostel, dept_it])
    db.flush()

    admin = User(
        id=1,
        name="Admin User",
        email="admin@uni.edu",
        username="admin",
        hashed_password=get_password_hash("AdminPass1"),
        role="admin",
        is_active=True,
    )
    auth_hostel = User(
        id=101,
        name="Hostel Authority",
        email="hostel@uni.edu",
        hashed_password=get_password_hash("AuthPass1"),
        role="authority",
        department_id=1,
        is_active=True,
    )
    auth_it = User(
        id=102,
        name="IT Authority",
        email="it@uni.edu",
        hashed_password=get_password_hash("AuthPass1"),
        role="authority",
        department_id=2,
        is_active=True,
    )
    hod_hostel = User(
        id=103,
        name="Hostel HOD",
        email="hod.hostel@uni.edu",
        hashed_password=get_password_hash("HodPass12"),
        role="hod",
        department_id=1,
        is_active=True,
    )
    principal = User(
        id=104,
        name="Campus Principal",
        email="principal@uni.edu",
        hashed_password=get_password_hash("PrinPass1"),
        role="principal",
        is_active=True,
    )
    migrated_student = User(
        id=1001,
        name="Migrated Student",
        email="migrated@uni.edu",
        admission_number="2024MIG001",
        hashed_password=None,
        password_setup_required=True,
        role="student",
        is_active=True,
    )
    db.add_all([admin, auth_hostel, auth_it, hod_hostel, principal, migrated_student])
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


import migrate_legacy_db


def test_source_and_backup_databases_untouched():
    if not (os.path.exists(LEGACY_DB) and os.path.exists(BACKUP_DB)):
        pytest.skip("Local legacy/backup DB files are gitignored and not present in this checkout.")
    assert sha256_file(LEGACY_DB) == EXPECTED_LEGACY_SHA256
    assert sha256_file(BACKUP_DB) == EXPECTED_LEGACY_SHA256


def test_migrated_database_schema_counts_and_fks(tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_source.db"
    target_db = tmp_path / "migrated_target.db"
    report_md = tmp_path / "migration_report.md"

    # Build an isolated legacy SQLite database matching the legacy 9-table schema
    src = sqlite3.connect(str(legacy_db))
    src.executescript(
        """
        CREATE TABLE departments (
            id INTEGER PRIMARY KEY, name TEXT, code TEXT, handles_category TEXT,
            head_name TEXT, head_email TEXT, is_active INTEGER, created_at TEXT
        );
        CREATE TABLE admins (
            id INTEGER PRIMARY KEY, name TEXT, email TEXT, username TEXT,
            hashed_password TEXT, is_active INTEGER, created_at TEXT
        );
        CREATE TABLE staff (
            id INTEGER PRIMARY KEY, name TEXT, email TEXT, hashed_password TEXT,
            role TEXT, department_id INTEGER, department TEXT, designation TEXT,
            phone TEXT, is_active INTEGER, created_at TEXT
        );
        CREATE TABLE students (
            id INTEGER PRIMARY KEY, name TEXT, email TEXT, admission_number TEXT,
            phone TEXT, semester INTEGER, is_active INTEGER, created_at TEXT
        );
        CREATE TABLE complaints (
            id INTEGER PRIMARY KEY, complaint_id TEXT, admission_number TEXT,
            title TEXT, description TEXT, category TEXT, subcategory TEXT,
            priority TEXT, status TEXT, assigned_department TEXT,
            assigned_staff_id INTEGER, admin_remarks TEXT, internal_notes TEXT,
            file_path TEXT, rating INTEGER, rating_feedback TEXT,
            sla_deadline TEXT, sla_breached INTEGER, escalation_level INTEGER,
            escalated_at TEXT, created_at TEXT, updated_at TEXT, resolved_at TEXT
        );
        CREATE TABLE complaint_timeline (
            id INTEGER PRIMARY KEY, complaint_db_id INTEGER, event TEXT,
            description TEXT, performed_by TEXT, performed_by_role TEXT, created_at TEXT
        );
        CREATE TABLE complaint_comments (id INTEGER PRIMARY KEY);
        CREATE TABLE notifications (id INTEGER PRIMARY KEY);
        CREATE TABLE audit_logs (id INTEGER PRIMARY KEY);
        """
    )
    now_iso = "2026-12-01T10:00:00"
    src.execute(
        "INSERT INTO departments VALUES (1, 'Hostel Management', 'HSTL', 'Hostel', 'HOD', 'hod@uni.edu', 1, ?)",
        (now_iso,),
    )
    src.execute(
        "INSERT INTO departments VALUES (2, 'Transport Management', 'TRANS', 'Transport', 'TO', 'to@uni.edu', 1, ?)",
        (now_iso,),
    )
    src.execute(
        "INSERT INTO admins VALUES (1, 'Legacy Admin', 'admin@uni.edu', 'admin', ?, 1, ?)",
        (get_password_hash("AdminPass1"), now_iso),
    )
    src.execute(
        "INSERT INTO staff VALUES (1, 'Warden One', 'w1@uni.edu', ?, 'staff', 1, 'Hostel Management', 'Warden', '999', 1, ?)",
        (get_password_hash("AuthPass1"), now_iso),
    )
    src.execute(
        "INSERT INTO staff VALUES (2, 'Hostel HOD', 'hod@uni.edu', ?, 'department_head', 1, 'Hostel Management', 'HOD', '998', 1, ?)",
        (get_password_hash("HodPass12"), now_iso),
    )
    src.execute(
        "INSERT INTO students VALUES (1, 'Student One', 's1@uni.edu', '2024S1', '111', 3, 1, ?)",
        (now_iso,),
    )
    src.execute(
        "INSERT INTO students VALUES (2, 'Student Two', 's2@uni.edu', '2024S2', '222', 5, 1, ?)",
        (now_iso,),
    )
    src.execute(
        """
        INSERT INTO complaints VALUES
        (1, 'GE-2026-001', '2024S1', 'Hostel leak', 'Water leak in room 101', 'Hostel', NULL, 'High', 'Assigned', 'Hostel Management', 1, NULL, NULL, NULL, NULL, NULL, ?, 0, 0, NULL, ?, NULL, NULL),
        (2, 'GE-2026-002', '2024S2', 'Bus delay', 'Morning bus delayed', 'Transport', NULL, 'Medium', 'Resolved', 'Transport Management', NULL, 'Fixed schedule', NULL, NULL, 5, 'Good', ?, 0, 0, NULL, ?, NULL, ?)
        """,
        (now_iso, now_iso, now_iso, now_iso, now_iso),
    )
    src.execute(
        "INSERT INTO complaint_timeline VALUES (1, 1, 'Submitted', 'Submitted by Student One', 'Student One', 'student', ?)",
        (now_iso,),
    )
    src.execute(
        "INSERT INTO complaint_timeline VALUES (2, 2, 'Resolved', 'Fixed schedule', 'Legacy Admin', 'admin', ?)",
        (now_iso,),
    )
    src.commit()
    src.close()

    iso_engine = create_engine(f"sqlite:///{target_db}", connect_args={"check_same_thread": False})

    @event.listens_for(iso_engine, "connect")
    def set_iso_pragma(dbapi_conn, _):
        c = dbapi_conn.cursor()
        c.execute("PRAGMA foreign_keys=ON")
        c.close()

    IsoSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=iso_engine)

    monkeypatch.setattr(migrate_legacy_db, "LEGACY_DB_PATH", str(legacy_db))
    monkeypatch.setattr(migrate_legacy_db, "BACKUP_DB_PATH", str(tmp_path / "no_backup.db"))
    monkeypatch.setattr(migrate_legacy_db, "TARGET_DB_PATH", str(target_db))
    monkeypatch.setattr(migrate_legacy_db, "REPORT_PATH", str(report_md))
    monkeypatch.setattr(migrate_legacy_db, "engine", iso_engine)
    monkeypatch.setattr(migrate_legacy_db, "SessionLocal", IsoSessionLocal)

    report = migrate_legacy_db.run_migration()
    iso_engine.dispose()

    assert report["fk_violations"] == 0

    conn = sqlite3.connect(f"file:{target_db}?mode=ro", uri=True)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")
    assert cur.execute("PRAGMA foreign_key_check;").fetchall() == []

    tables = {
        r[0]
        for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    }
    assert tables == {"departments", "users", "complaints", "complaint_status_history"}

    assert cur.execute("SELECT COUNT(*) FROM departments").fetchone()[0] == 2
    assert cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 5
    assert cur.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0] == 2
    assert cur.execute("SELECT COUNT(*) FROM users WHERE role='student' AND hashed_password IS NULL AND password_setup_required=1").fetchone()[0] == 2
    assert cur.execute("SELECT COUNT(*) FROM users WHERE role='hod'").fetchone()[0] == 1
    assert cur.execute("SELECT COUNT(*) FROM complaints").fetchone()[0] == 2
    assert cur.execute("SELECT COUNT(*) FROM complaint_status_history").fetchone()[0] == 2

    statuses = dict(cur.execute("SELECT status, COUNT(*) FROM complaints GROUP BY status").fetchall())
    assert statuses == {"Assigned": 1, "Resolved": 1}
    conn.close()


def test_foreign_key_constraints_enforced(test_client):
    _, SessionLocal = test_client
    db = SessionLocal()
    try:
        bad_complaint = Complaint(
            complaint_id="GE-BAD-1",
            student_id=999999,
            title="Invalid student FK",
            description="Testing FK enforcement on complaints",
            category="Hostel",
            priority="Low",
            status="Pending",
        )
        db.add(bad_complaint)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_student_registration_and_password_rules(test_client):
    client, _ = test_client
    # Weak password rejected
    r_weak = client.post(
        "/api/users/student/register",
        json={
            "name": "Alice",
            "email": "alice@uni.edu",
            "admission_number": "2024CS100",
            "password": "short",
        },
    )
    assert r_weak.status_code == 422

    # Valid registration succeeds
    r_ok = client.post(
        "/api/users/student/register",
        json={
            "name": "Alice",
            "email": "alice@uni.edu",
            "admission_number": "2024CS100",
            "password": "Password1",
        },
    )
    assert r_ok.status_code == 201
    assert r_ok.json()["user_role"] == "student"

    # Duplicate admission_number returns clean 400
    r_dup = client.post(
        "/api/users/student/register",
        json={
            "name": "Alice Two",
            "email": "alice2@uni.edu",
            "admission_number": "2024CS100",
            "password": "Password1",
        },
    )
    assert r_dup.status_code == 400

    # Login with wrong password fails; valid succeeds
    assert client.post("/api/users/student/login", json={"email": "alice@uni.edu", "password": "Wrong123"}).status_code == 401
    r_login = client.post("/api/users/student/login", json={"admission_number": "2024CS100", "password": "Password1"})
    assert r_login.status_code == 200


def test_migrated_student_setup_token_single_use_and_expiry(test_client):
    client, SessionLocal = test_client

    # Migrated student cannot login before setup
    r_blocked = client.post("/api/users/student/login", json={"email": "migrated@uni.edu", "password": "Anything1"})
    assert r_blocked.status_code == 403

    # Non-admin cannot issue setup token
    assert client.post("/api/users/student/1001/setup-token").status_code in (401, 403)

    # Admin logs in and issues single-use token
    admin_tok = client.post("/api/users/admin/login", json={"username": "admin", "password": "AdminPass1"}).json()["access_token"]
    r_tok = client.post(
        "/api/users/student/1001/setup-token",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_tok.status_code == 200
    raw_token = r_tok.json()["setup_token"]

    # Token is stored hashed, not plaintext
    db = SessionLocal()
    u = db.query(User).filter(User.id == 1001).first()
    assert u.setup_token_hash == hash_setup_token(raw_token)
    assert u.setup_token_hash != raw_token
    db.close()

    # Complete setup succeeds
    r_setup = client.post(
        "/api/users/student/setup-password",
        json={"token": raw_token, "new_password": "NewPass123"},
    )
    assert r_setup.status_code == 200

    # Single-use: reusing same token fails
    r_reuse = client.post(
        "/api/users/student/setup-password",
        json={"token": raw_token, "new_password": "NewPass456"},
    )
    assert r_reuse.status_code == 400

    # Student can now login with new password
    r_login = client.post("/api/users/student/login", json={"email": "migrated@uni.edu", "password": "NewPass123"})
    assert r_login.status_code == 200

    # Expired token fails
    db = SessionLocal()
    u = db.query(User).filter(User.id == 1001).first()
    u.setup_token_hash = hash_setup_token("expired-token-value-12345")
    u.setup_token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    db.close()
    assert (
        client.post(
            "/api/users/student/setup-password",
            json={"token": "expired-token-value-12345", "new_password": "NewPass999"},
        ).status_code
        == 400
    )


def test_inactive_user_rejected_and_escalation_protected(test_client):
    client, SessionLocal = test_client
    auth_tok = client.post("/api/users/staff/login", json={"email": "hostel@uni.edu", "password": "AuthPass1"}).json()["access_token"]

    # Escalation endpoint requires hod/principal/admin
    assert client.post("/api/admin/run-escalation").status_code in (401, 403)
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {auth_tok}"}).status_code == 403

    hod_tok = client.post("/api/users/authority/login", json={"email": "hod.hostel@uni.edu", "password": "HodPass12"}).json()["access_token"]
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {hod_tok}"}).status_code == 200

    # Deactivate authority and verify existing JWT is rejected immediately
    db = SessionLocal()
    db.query(User).filter(User.id == 101).update({"is_active": False})
    db.commit()
    db.close()
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {auth_tok}"}).status_code == 403


def test_ownership_anonymous_privacy_and_resolution_rules(test_client):
    client, _ = test_client

    # Register two students
    tok_a = client.post(
        "/api/users/student/register",
        json={"name": "Student A", "email": "a@uni.edu", "admission_number": "2024A001", "password": "Password1"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/users/student/register",
        json={"name": "Student B", "email": "b@uni.edu", "admission_number": "2024B001", "password": "Password1"},
    ).json()["access_token"]

    # Student A submits an anonymous Hostel complaint
    r_sub = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "title": "Water leakage in hostel wing",
            "description": "Continuous pipe leakage on 2nd floor causing slippery corridor.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    )
    assert r_sub.status_code == 200
    cid = r_sub.json()["complaint_id"]
    assert r_sub.json()["student_name"] == "Student A"  # Owner sees own name

    # Student B cannot view complaint, comments, or timeline
    assert client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 403
    assert client.get(f"/api/complaints/{cid}/comments", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 403
    assert client.post(
        f"/api/complaints/{cid}/comments",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"comment_text": "Sneaking in", "is_internal": False},
    ).status_code == 403
    assert client.get(f"/api/complaints/{cid}/timeline", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 403

    # IT authority (different dept) cannot access Hostel complaint
    it_tok = client.post("/api/users/staff/login", json={"email": "it@uni.edu", "password": "AuthPass1"}).json()["access_token"]
    assert client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {it_tok}"}).status_code == 403

    # Hostel authority CAN access, but anonymous identity MUST be hidden
    hostel_tok = client.post("/api/users/staff/login", json={"email": "hostel@uni.edu", "password": "AuthPass1"}).json()["access_token"]
    r_auth_view = client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {hostel_tok}"})
    assert r_auth_view.status_code == 200
    assert r_auth_view.json()["student_name"] == "Anonymous Student"
    assert r_auth_view.json()["admission_number"] == "ANONYMOUS"
    assert r_auth_view.json()["student_email"] == "anonymous@hidden.local"

    # HOD also sees masked identity
    hod_tok = client.post("/api/users/staff/login", json={"email": "hod.hostel@uni.edu", "password": "HodPass12"}).json()["access_token"]
    r_hod_view = client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {hod_tok}"})
    assert r_hod_view.status_code == 200
    assert r_hod_view.json()["student_name"] == "Anonymous Student"

    # Authority posts internal note; student cannot see internal notes
    client.post(
        f"/api/complaints/{cid}/comments",
        headers={"Authorization": f"Bearer {hostel_tok}"},
        json={"comment_text": "Plumber scheduled internally", "is_internal": True},
    )
    stud_comments = client.get(f"/api/complaints/{cid}/comments", headers={"Authorization": f"Bearer {tok_a}"}).json()
    assert stud_comments == []

    # Resolving without resolution remarks fails
    r_no_rem = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hostel_tok}"},
        json={"status": "Resolved", "admin_remarks": "   "},
    )
    assert r_no_rem.status_code == 400

    # Resolving with remarks succeeds, and Student A can reopen with a reason
    r_res = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hostel_tok}"},
        json={"status": "Resolved", "admin_remarks": "Pipe joint replaced and tested."},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "Resolved"

    r_reopen = client.post(
        f"/api/complaints/{cid}/reopen",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"reason": "Leakage started again after 2 hours."},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["status"] == "Pending"
    assert r_reopen.json()["reopen_reason"] == "Leakage started again after 2 hours."


def test_manual_escalation_sync_and_principal_access(test_client):
    client, SessionLocal = test_client

    s_tok = client.post(
        "/api/users/student/register",
        json={"name": "Esc Student", "email": "esc@uni.edu", "admission_number": "2024ESC1", "password": "Password1"},
    ).json()["access_token"]
    admin_tok = client.post("/api/users/admin/login", json={"username": "admin", "password": "AdminPass1"}).json()["access_token"]
    prin_tok = client.post("/api/users/authority/login", json={"email": "principal@uni.edu", "password": "PrinPass1"}).json()["access_token"]
    hostel_tok = client.post("/api/users/staff/login", json={"email": "hostel@uni.edu", "password": "AuthPass1"}).json()["access_token"]

    # Create a non-escalated anonymous complaint
    c1 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Broken hostel main gate lock",
            "description": "Main entrance lock is jammed and unsafe at night.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    ).json()
    cid = c1["complaint_id"]

    # Principal rejected for non-escalated complaint
    assert client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403
    assert all(x["complaint_id"] != cid for x in client.get("/api/complaints/", headers={"Authorization": f"Bearer {prin_tok}"}).json())

    # Normal status update (In Progress) does NOT mark as escalated
    r_prog = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hostel_tok}"},
        json={"status": "In Progress", "admin_remarks": "Technician inspected lock."},
    )
    assert r_prog.status_code == 200
    prog_data = r_prog.json()
    assert prog_data["status"] == "In Progress"
    assert prog_data["is_escalated"] is False
    assert prog_data["escalation_level"] == 0
    assert prog_data["escalated_at"] is None
    assert client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403

    # Manual escalation through PUT synchronizes status, is_escalated, escalation_level, escalated_at, and history
    r_esc = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"status": "Escalated", "admin_remarks": "Escalating unresolved safety issue."},
    )
    assert r_esc.status_code == 200
    esc_data = r_esc.json()
    assert esc_data["status"] == "Escalated"
    assert esc_data["is_escalated"] is True
    assert esc_data["escalation_level"] == 2
    assert esc_data["escalated_at"] is not None
    assert any(
        h["event"] == "Escalated" and h["status"] == "Escalated" and h["escalation_level"] == 2
        for h in esc_data["timeline"]
    )

    # Principal can now view complaint & list it, with anonymous identity still masked
    r_prin = client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {prin_tok}"})
    assert r_prin.status_code == 200
    assert r_prin.json()["student_name"] == "Anonymous Student"
    assert r_prin.json()["admission_number"] == "ANONYMOUS"
    assert any(x["complaint_id"] == cid for x in client.get("/api/complaints/", headers={"Authorization": f"Bearer {prin_tok}"}).json())

    # Normal resolution after escalation does NOT erase existing escalation metadata unnecessarily
    r_res = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {prin_tok}"},
        json={"status": "Resolved", "admin_remarks": "New lock installed by maintenance."},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "Resolved"
    assert r_res.json()["is_escalated"] is True
    assert r_res.json()["escalation_level"] == 2
    assert r_res.json()["escalated_at"] == esc_data["escalated_at"]


def test_manual_escalation_preserves_higher_level_and_auto_escalate_works(test_client):
    client, SessionLocal = test_client

    s_tok = client.post(
        "/api/users/student/register",
        json={"name": "Esc Two", "email": "esc2@uni.edu", "admission_number": "2024ESC2", "password": "Password1"},
    ).json()["access_token"]
    admin_tok = client.post("/api/users/admin/login", json={"username": "admin", "password": "AdminPass1"}).json()["access_token"]
    prin_tok = client.post("/api/users/authority/login", json={"email": "principal@uni.edu", "password": "PrinPass1"}).json()["access_token"]

    cid = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Lab router outage in hostel study room",
            "description": "Study room WiFi router has been down for four days.",
            "category": "Hostel",
        },
    ).json()["complaint_id"]

    # Existing crud.escalate_complaint behavior
    db = SessionLocal()
    crud.escalate_complaint(db, cid, 3, "System")
    c_db = crud.get_complaint_by_id(db, cid)
    assert c_db.status == "Escalated"
    assert c_db.is_escalated is True
    assert c_db.escalation_level == 3
    assert c_db.sla_breached is True
    assert c_db.escalated_at is not None
    orig_escalated_at = c_db.escalated_at
    db.close()

    assert client.get(f"/api/complaints/{cid}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 200

    # Manual PUT to Escalated does NOT downgrade existing escalation_level (3 -> stays 3) or overwrite escalated_at
    r_put = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"status": "Escalated", "admin_remarks": "Admin follow-up note."},
    )
    assert r_put.status_code == 200
    assert r_put.json()["escalation_level"] == 3
    assert r_put.json()["is_escalated"] is True
    assert r_put.json()["escalated_at"] is not None
    db = SessionLocal()
    c_after = crud.get_complaint_by_id(db, cid)
    assert c_after.escalated_at == orig_escalated_at
    db.close()
