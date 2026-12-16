from datetime import datetime, timedelta, timezone
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import crud
from app.auth import get_password_hash
from app.database import Base, ensure_schema_migrations, get_db
from app.main import app
from app.models import Complaint, Department, User


@pytest.fixture()
def lifecycle_client(tmp_path):
    db_file = tmp_path / "test_phase8.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)

    db = TestingSessionLocal()
    d_hostel = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=24)
    d_trans = Department(id=2, name="Transport Management", code="TRANS", handles_category="Transport", deadline_hours=48)
    db.add_all([d_hostel, d_trans])
    db.flush()

    admin = User(
        id=1, name="System Admin", email="admin@uni.edu", username="admin",
        hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
    )
    warden1 = User(
        id=101, name="Hostel Warden 1", email="warden1@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    warden2 = User(
        id=102, name="Hostel Warden 2", email="warden2@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    hod_hostel = User(
        id=103, name="Hostel HOD", email="hod.hostel@uni.edu",
        hashed_password=get_password_hash("HodPass12"), role="hod", department_id=1, is_active=True,
    )
    trans_officer = User(
        id=104, name="Transport Officer", email="trans@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=2, is_active=True,
    )
    principal = User(
        id=105, name="Campus Principal", email="principal@uni.edu",
        hashed_password=get_password_hash("PrinPass1"), role="principal", is_active=True,
    )
    db.add_all([admin, warden1, warden2, hod_hostel, trans_officer, principal])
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


def test_non_destructive_schema_migration_preserves_data(tmp_path):
    db_file = tmp_path / "legacy_complaints.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, code TEXT, handles_category TEXT, deadline_hours INTEGER DEFAULT 72, is_active BOOLEAN DEFAULT 1)")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, role TEXT)")
    conn.execute(
        """
        CREATE TABLE complaints (
            id INTEGER PRIMARY KEY,
            complaint_id TEXT NOT NULL,
            student_id INTEGER NOT NULL,
            is_anonymous BOOLEAN NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'Medium',
            status TEXT NOT NULL DEFAULT 'Pending',
            reopen_reason TEXT,
            created_at DATETIME,
            resolved_at DATETIME
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE complaint_status_history (
            id INTEGER PRIMARY KEY,
            complaint_id INTEGER NOT NULL,
            event TEXT NOT NULL,
            status TEXT,
            created_at DATETIME
        )
        """
    )
    conn.execute("INSERT INTO departments (id, name, code, handles_category) VALUES (1, 'Hostel Management', 'HSTL', 'Hostel')")
    conn.execute("INSERT INTO users (id, name, email, role) VALUES (10, 'Stu', 's@uni.edu', 'student')")
    conn.execute(
        "INSERT INTO complaints (id, complaint_id, student_id, title, description, category, status, reopen_reason, created_at, resolved_at) "
        "VALUES (1, 'GE-100', 10, 'Resolved leak', 'Pipe fixed', 'Hostel', 'Resolved', NULL, '2026-12-01T10:00:00+00:00', '2026-12-01T14:30:00+00:00')"
    )
    conn.execute(
        "INSERT INTO complaints (id, complaint_id, student_id, title, description, category, status, reopen_reason, created_at, resolved_at) "
        "VALUES (2, 'GE-101', 10, 'Reopened fan', 'Still broken', 'Hostel', 'Pending', 'Not fixed properly', '2026-12-02T10:00:00+00:00', NULL)"
    )
    conn.execute(
        "INSERT INTO complaint_status_history (id, complaint_id, event, status, created_at) "
        "VALUES (1, 2, 'Reopened', 'Pending', '2026-12-02T12:00:00+00:00')"
    )
    conn.commit()
    conn.close()

    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    res = ensure_schema_migrations(eng)
    assert set(res["added_columns"]) == {"is_reopened", "reopen_count", "reopened_at", "resolution_time_seconds"}
    # Idempotent second run adds nothing and preserves rows
    res2 = ensure_schema_migrations(eng)
    assert res2["added_columns"] == []
    eng.dispose()

    conn = sqlite3.connect(db_file)
    rows = conn.execute("SELECT id, is_reopened, reopen_count, resolution_time_seconds FROM complaints ORDER BY id").fetchall()
    conn.close()
    assert len(rows) == 2
    assert rows[0] == (1, 0, 0, 4 * 3600 + 30 * 60)
    assert rows[1] == (2, 1, 1, None)


def test_realtime_counts_reopen_reversal_and_closed_not_resolved(lifecycle_client):
    client, SessionLocal = lifecycle_client

    s1_tok = _login(
        client, "/api/users/student/register",
        {"name": "Student One", "email": "s1@uni.edu", "admission_number": "2024S1", "password": "Password1"},
        expected=(201,),
    )
    warden_tok = _login(client, "/api/users/authority/login", {"email": "warden1@uni.edu", "password": "AuthPass1"})
    admin_tok = _login(client, "/api/users/admin/login", {"username": "admin", "password": "AdminPass1"})

    # Initial DB counts are zero
    s0 = client.get("/api/complaints/stats").json()
    assert s0["total"] == 0 and s0["pending"] == 0 and s0["resolved"] == 0 and s0["reopened"] == 0

    # 1. New complaint -> total=1, pending=1
    c1 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Water purifier broken in hostel block A",
            "description": "Purifier tap in block A ground floor stopped dispensing water.",
            "category": "Hostel",
        },
    ).json()
    cid1 = c1["complaint_id"]
    s1 = client.get("/api/complaints/stats").json()
    assert s1["total"] == 1
    assert s1["pending"] == 1
    assert s1["in_progress"] == 0
    assert s1["resolved"] == 0
    assert s1["reopened"] == 0
    assert s1["resolution_percentage"] == 0.0

    # 2. Move to In Progress -> pending decreases, in_progress increases, total unchanged
    r_prog = client.put(
        f"/api/complaints/{cid1}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "In Progress", "resolution_remarks": "Technician inspecting."},
    )
    assert r_prog.status_code == 200
    s2 = client.get("/api/complaints/stats").json()
    assert s2["total"] == 1 and s2["pending"] == 0 and s2["in_progress"] == 1 and s2["resolved"] == 0

    # 3. Resolve -> in_progress=0, resolved=1, resolution_percentage=100.0, resolution_time_seconds recorded
    r_res = client.put(
        f"/api/complaints/{cid1}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Filter cartridge replaced."},
    )
    assert r_res.status_code == 200
    assert r_res.json()["resolution_time_seconds"] is not None
    assert r_res.json()["resolution_time_seconds"] >= 0
    s3 = client.get("/api/complaints/stats").json()
    assert s3["total"] == 1 and s3["pending"] == 0 and s3["in_progress"] == 0 and s3["resolved"] == 1
    assert s3["resolution_percentage"] == 100.0

    # 4. Reopen -> reverses resolved (1->0), increases pending (0->1) & reopened (0->1), total stays 1
    r_reopen = client.post(
        f"/api/complaints/{cid1}/reopen",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={"reason": "Water still leaking from bottom valve."},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["status"] == "Pending"
    assert r_reopen.json()["is_reopened"] is True
    assert r_reopen.json()["reopen_count"] == 1
    assert r_reopen.json()["resolution_time_seconds"] is None

    s4 = client.get("/api/complaints/stats").json()
    assert s4["total"] == 1
    assert s4["pending"] == 1
    assert s4["resolved"] == 0
    assert s4["reopened"] == 1
    assert s4["total_reopened"] == 1
    assert s4["resolution_percentage"] == 0.0

    # 5. Re-resolve -> resolved=1, reopened=0 (total_reopened still 1), pending=0
    r_res2 = client.put(
        f"/api/complaints/{cid1}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Valve seal replaced and verified."},
    )
    assert r_res2.status_code == 200
    assert r_res2.json()["is_reopened"] is False
    assert r_res2.json()["reopen_count"] == 1
    s5 = client.get("/api/complaints/stats").json()
    assert s5["total"] == 1 and s5["pending"] == 0 and s5["resolved"] == 1 and s5["reopened"] == 0 and s5["total_reopened"] == 1

    # 6. A Closed (merged duplicate) complaint must NOT count as Resolved
    c_dup = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Water purifier leaking in hostel block A",
            "description": "Duplicate report for purifier leak in block A.",
            "category": "Hostel",
        },
    ).json()
    r_merge = client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"primary_complaint_id": cid1},
    )
    assert r_merge.status_code == 200 and r_merge.json()["status"] == "Closed"

    s6 = client.get("/api/complaints/stats").json()
    assert s6["total"] == 2
    assert s6["resolved"] == 1
    assert s6["closed"] == 1
    assert s6["resolution_percentage"] == 50.0


def test_lifecycle_transition_guards_and_history_audit(lifecycle_client):
    client, _ = lifecycle_client
    s_tok = _login(
        client, "/api/users/student/register",
        {"name": "Stu Two", "email": "s2@uni.edu", "admission_number": "2024S2", "password": "Password1"},
        expected=(201,),
    )
    warden_tok = _login(client, "/api/users/authority/login", {"email": "warden1@uni.edu", "password": "AuthPass1"})
    hod_tok = _login(client, "/api/users/authority/login", {"email": "hod.hostel@uni.edu", "password": "HodPass12"})

    c = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s_tok}"},
        json={
            "title": "Broken corridor switchboard",
            "description": "Switchboard cover is loose on hostel 2nd floor.",
            "category": "Hostel",
        },
    ).json()
    cid = c["complaint_id"]

    # Duplicate no-op status transition (Assigned -> Assigned with no metadata change) rejected
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Assigned"},
    ).status_code == 400

    # Valid HOD reassignment (Assigned -> Assigned with new assignee) succeeds and records Reassigned
    r_reassign = client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Assigned", "assigned_authority_id": 102},
    )
    assert r_reassign.status_code == 200
    assert any(t["event"] == "Reassigned" and t["performed_by"] == "Hostel HOD" for t in r_reassign.json()["timeline"])

    # Move to In Progress -> duplicate In Progress without changes rejected
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "In Progress"},
    ).status_code == 200
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "In Progress"},
    ).status_code == 400

    # Resolve -> cannot jump back to In Progress via PUT or duplicate Resolved -> Resolved
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Replaced switchboard cover."},
    ).status_code == 200
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "In Progress"},
    ).status_code == 400
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Trying duplicate resolve."},
    ).status_code == 400

    # Close -> terminal state, further transitions rejected
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Closed"},
    ).status_code == 200
    assert client.put(
        f"/api/complaints/{cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Invalid reopen from Closed."},
    ).status_code == 400


def test_role_based_dashboard_statistics_and_department_metrics(lifecycle_client):
    client, SessionLocal = lifecycle_client

    s1_tok = _login(
        client, "/api/users/student/register",
        {"name": "Stu A", "email": "sa@uni.edu", "admission_number": "2024SA", "password": "Password1"},
        expected=(201,),
    )
    s2_tok = _login(
        client, "/api/users/student/register",
        {"name": "Stu B", "email": "sb@uni.edu", "admission_number": "2024SB", "password": "Password1"},
        expected=(201,),
    )
    warden1_tok = _login(client, "/api/users/authority/login", {"email": "warden1@uni.edu", "password": "AuthPass1"})
    warden2_tok = _login(client, "/api/users/authority/login", {"email": "warden2@uni.edu", "password": "AuthPass1"})
    hod_tok = _login(client, "/api/users/authority/login", {"email": "hod.hostel@uni.edu", "password": "HodPass12"})
    prin_tok = _login(client, "/api/users/authority/login", {"email": "principal@uni.edu", "password": "PrinPass1"})
    admin_tok = _login(client, "/api/users/admin/login", {"username": "admin", "password": "AdminPass1"})

    # Student 1 creates 2 Hostel complaints (both auto-assigned to warden1); reassign 1 to warden2
    h1 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={"title": "Hostel room 101 fan issue", "description": "Ceiling fan speed regulator faulty.", "category": "Hostel"},
    ).json()
    h2 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={"title": "Hostel room 102 window mesh", "description": "Window mosquito mesh torn.", "category": "Hostel"},
    ).json()
    client.put(
        f"/api/complaints/{h2['complaint_id']}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "Assigned", "assigned_authority_id": 102},
    )
    client.put(
        f"/api/complaints/{h1['complaint_id']}",
        headers={"Authorization": f"Bearer {warden1_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Regulator replaced."},
    )

    # Student 2 creates 1 overdue Transport complaint
    t1 = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={"title": "Bus route 2 late", "description": "College bus arrives 35 minutes late daily.", "category": "Transport"},
    ).json()
    db = SessionLocal()
    t1_obj = crud.get_complaint_by_id(db, t1["complaint_id"])
    t1_obj.deadline_at = datetime.now(timezone.utc) - timedelta(hours=4)
    db.commit()
    db.close()

    # Student stats are scoped strictly to each student
    s1_stats = client.get("/api/complaints/my-stats", headers={"Authorization": f"Bearer {s1_tok}"}).json()
    s2_stats = client.get("/api/complaints/my-stats", headers={"Authorization": f"Bearer {s2_tok}"}).json()
    assert s1_stats["total"] == 2 and s1_stats["resolved"] == 1 and s1_stats["resolution_percentage"] == 50.0
    assert s2_stats["total"] == 1 and s2_stats["overdue"] == 1 and s2_stats["resolved"] == 0

    # Authority stats reflect complaints assigned directly to them
    w1_dash = client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {warden1_tok}"}).json()
    w2_dash = client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {warden2_tok}"}).json()
    assert w1_dash["scope"] == "assigned"
    assert w1_dash["stats"]["total"] == 1 and w1_dash["stats"]["resolved"] == 1
    assert w2_dash["stats"]["total"] == 1 and w2_dash["stats"]["pending"] == 1
    w1_assigned = client.get("/api/staff/dashboard/complaints?assigned_only=true", headers={"Authorization": f"Bearer {warden1_tok}"}).json()
    assert [c["complaint_id"] for c in w1_assigned] == [h1["complaint_id"]]

    # HOD sees department-level statistics (2 Hostel complaints, 1 resolved -> 50%)
    hod_dash = client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {hod_tok}"}).json()
    assert hod_dash["scope"] == "department"
    assert hod_dash["stats"]["total"] == 2
    assert hod_dash["stats"]["resolved"] == 1
    assert hod_dash["stats"]["pending"] == 1
    assert hod_dash["stats"]["resolution_percentage"] == 50.0
    assert len(hod_dash["department_performance"]) == 1
    assert hod_dash["department_performance"][0]["department"] == "Hostel Management"

    # Principal sees university-wide statistics (3 total, 1 resolved, 1 overdue, both departments)
    # while actionable queue stays empty until escalated >= 2
    prin_dash = client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {prin_tok}"}).json()
    assert prin_dash["scope"] == "university"
    assert prin_dash["stats"]["total"] == 3
    assert prin_dash["stats"]["resolved"] == 1
    assert prin_dash["stats"]["overdue"] == 1
    assert prin_dash["stats"]["resolution_percentage"] == 33.3
    assert len(prin_dash["department_performance"]) == 2
    assert prin_dash["escalated_queue_count"] == 0
    assert client.get("/api/staff/dashboard/complaints", headers={"Authorization": f"Bearer {prin_tok}"}).json() == []

    # Admin analytics returns overall system + per-department + monthly trends
    admin_an = client.get("/api/complaints/analytics", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    assert admin_an["total"] == 3
    assert admin_an["resolved"] == 1
    assert admin_an["overdue"] == 1
    assert admin_an["resolution_percentage"] == 33.3
    assert len(admin_an["monthly_trend"]) >= 1
    dept_map = {d["department"]: d for d in admin_an["department_performance"]}
    assert dept_map["Hostel Management"]["resolution_rate"] == 50.0
    assert dept_map["Transport Management"]["overdue"] == 1
    assert dept_map["Transport Management"]["resolution_rate"] == 0.0


def test_dashboard_markup_and_realtime_stats_wiring():
    frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
    with open(os.path.join(frontend_dir, "student-dashboard.html"), encoding="utf-8") as f:
        stu_html = f.read()
    with open(os.path.join(frontend_dir, "staff-dashboard.html"), encoding="utf-8") as f:
        staff_html = f.read()
    with open(os.path.join(frontend_dir, "admin-dashboard.html"), encoding="utf-8") as f:
        adm_html = f.read()
    with open(os.path.join(frontend_dir, "script.js"), encoding="utf-8") as f:
        js = f.read()

    for marker in ['id="inProgressComplaintsCard"', 'id="reopenedComplaintsCard"', 'id="studentResolutionRateCard"']:
        assert marker in stu_html
    for marker in [
        'id="staffReopened"', 'id="staffOverdue"', 'id="staffResolutionRate"',
        'id="staffAvgResolution"', 'id="staffFilterScope"',
        'id="authorityDeptTableBody"', 'id="authorityMonthlyBody"',
    ]:
        assert marker in staff_html
    for marker in ['id="reopenedComplaintsAdmin"', 'id="overdueComplaintsAdmin"', 'id="adminDeptPerfTable"']:
        assert marker in adm_html
    assert "/api/complaints/my-stats" in js
    assert "fmtDurationHours" in js
