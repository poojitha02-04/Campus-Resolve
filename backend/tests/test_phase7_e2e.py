from datetime import timedelta
import os
import subprocess
import sys
import time
import urllib.request
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import crud
from app.auth import get_password_hash
from app.database import Base, get_db
from app.main import app
from app.models import Complaint, Department, User


@pytest.fixture()
def e2e_client(tmp_path):
    db_file = tmp_path / "test_phase7_e2e.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    d_hostel = Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=12)
    d_trans = Department(id=2, name="Transport Management", code="TRANS", handles_category="Transport", deadline_hours=36)
    db.add_all([d_hostel, d_trans])
    db.flush()

    admin = User(
        id=1, name="System Admin", email="admin@uni.edu", username="admin",
        hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
    )
    auth_hostel = User(
        id=101, name="Hostel Warden", email="warden@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    auth_hostel_2 = User(
        id=102, name="Assistant Warden", email="asst.warden@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    hod_hostel = User(
        id=103, name="Hostel HOD", email="hod.hostel@uni.edu",
        hashed_password=get_password_hash("HodPass12"), role="hod", department_id=1, is_active=True,
    )
    auth_trans = User(
        id=104, name="Transport Officer", email="trans@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=2, is_active=True,
    )
    principal = User(
        id=105, name="Campus Principal", email="principal@uni.edu",
        hashed_password=get_password_hash("PrinPass1"), role="principal", is_active=True,
    )
    migrated = User(
        id=1001, name="Migrated Student", email="migrated@uni.edu", admission_number="2024MIG01",
        hashed_password=None, password_setup_required=True, role="student", is_active=True,
    )
    db.add_all([admin, auth_hostel, auth_hostel_2, hod_hostel, auth_trans, principal, migrated])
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


def _login(client, url, payload):
    r = client.post(url, json=payload)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_full_five_portal_workflow_auth_privacy_and_isolation(e2e_client):
    client, SessionLocal = e2e_client
    admin_tok = _login(client, "/api/users/admin/login", {"username": "admin", "password": "AdminPass1"})
    warden_tok = _login(client, "/api/users/authority/login", {"email": "warden@uni.edu", "password": "AuthPass1"})
    hod_tok = _login(client, "/api/users/authority/login", {"email": "hod.hostel@uni.edu", "password": "HodPass12"})
    trans_tok = _login(client, "/api/users/authority/login", {"email": "trans@uni.edu", "password": "AuthPass1"})
    prin_tok = _login(client, "/api/users/authority/login", {"email": "principal@uni.edu", "password": "PrinPass1"})

    # 1. Student registration + migrated student onboarding token
    r_reg = client.post(
        "/api/users/student/register",
        json={
            "name": "Asha Rao",
            "email": "asha@uni.edu",
            "admission_number": "2024E2E01",
            "password": "Student123",
        },
    )
    assert r_reg.status_code == 201
    s1_tok = r_reg.json()["access_token"]

    r_tok_issue = client.post(
        "/api/users/student/1001/setup-token",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"expires_hours": 24},
    )
    assert r_tok_issue.status_code == 200
    setup_token = r_tok_issue.json()["setup_token"]

    r_setup = client.post(
        "/api/users/student/setup-password",
        json={"token": setup_token, "new_password": "Migrated99"},
    )
    assert r_setup.status_code == 200
    s2_tok = r_setup.json()["access_token"]

    # 2. Student submits anonymous Hostel complaint and public Transport complaint
    anon_res = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Broken ceiling fan and wiring sparks in hostel room 204",
            "description": "Electrical sparks from ceiling fan regulator in hostel block A room 204 urgent.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    )
    assert anon_res.status_code == 200
    anon_cid = anon_res.json()["complaint_id"]
    assert anon_res.json()["student_name"] == "Asha Rao"  # Owner sees own name

    trans_res = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={
            "title": "College shuttle bus missed morning stop",
            "description": "Shuttle bus route 3 skipped campus gate stop on Monday morning.",
            "category": "Transport",
            "is_anonymous": False,
        },
    )
    assert trans_res.status_code == 200
    trans_cid = trans_res.json()["complaint_id"]

    # Student ownership isolation
    assert client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {s2_tok}"}).status_code == 403
    assert client.get(f"/api/complaints/{trans_cid}", headers={"Authorization": f"Bearer {s1_tok}"}).status_code == 403

    # 3. Authority department isolation & anonymous masking & internal notes protection
    assert client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {trans_tok}"}).status_code == 403
    w_view = client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {warden_tok}"})
    assert w_view.status_code == 200
    assert w_view.json()["student_name"] == "Anonymous Student"
    assert w_view.json()["admission_number"] == "ANONYMOUS"
    assert w_view.json()["student_email"] == "anonymous@hidden.local"

    # Admin also sees anonymous identity masked
    a_view = client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {admin_tok}"})
    assert a_view.status_code == 200
    assert a_view.json()["student_name"] == "Anonymous Student"

    # Add internal note -> staff sees it, student must NOT
    r_note = client.post(
        f"/api/complaints/{anon_cid}/comments",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"comment_text": "Electrician scheduled silently", "is_internal": True},
    )
    assert r_note.status_code == 200
    s1_comments = client.get(f"/api/complaints/{anon_cid}/comments", headers={"Authorization": f"Bearer {s1_tok}"}).json()
    assert all(not c["is_internal"] for c in s1_comments)

    # 4. HOD reassignment & resolution remarks enforcement
    r_reassign = client.put(
        f"/api/complaints/{anon_cid}",
        headers={"Authorization": f"Bearer {hod_tok}"},
        json={"status": "In Progress", "assigned_authority_id": 102, "admin_remarks": "Reassigned to Asst Warden"},
    )
    assert r_reassign.status_code == 200
    assert r_reassign.json()["assigned_staff_id"] == 102

    # Resolving a complaint with no remarks rejected (400)
    no_rem_res = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Water cooler leak on hostel ground floor",
            "description": "Drinking water cooler near hostel ground floor lobby is leaking continuously.",
            "category": "Hostel",
        },
    ).json()
    assert client.put(
        f"/api/complaints/{no_rem_res['complaint_id']}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved"},
    ).status_code == 400

    # Resolve with remarks -> student reopens with reason
    assert client.put(
        f"/api/complaints/{anon_cid}",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"status": "Resolved", "resolution_remarks": "Regulator replaced and tested"},
    ).status_code == 200
    r_reopen = client.post(
        f"/api/complaints/{anon_cid}/reopen",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={"reason": "Fan still wobbles at high speed"},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["status"] == "Pending"

    # 5. Principal blocked before Level 2, granted at Level 2, and admin account deactivation
    assert client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403
    db = SessionLocal()
    c_obj = crud.get_complaint_by_id(db, anon_cid)
    c_obj.deadline_at = crud.utcnow() - timedelta(hours=30)
    db.commit()
    db.close()

    r_esc = client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {hod_tok}"})
    assert r_esc.status_code == 200 and r_esc.json()["by_level"]["2"] == 1
    p_view = client.get(f"/api/complaints/{anon_cid}", headers={"Authorization": f"Bearer {prin_tok}"})
    assert p_view.status_code == 200
    assert p_view.json()["student_name"] == "Anonymous Student"

    # Deactivate user blocks subsequent API call
    assert client.patch(
        "/api/admin/users/101/status",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"is_active": False},
    ).status_code == 200
    assert client.get("/api/staff/dashboard/me", headers={"Authorization": f"Bearer {warden_tok}"}).status_code == 403


def test_admin_duplicates_audit_trail_and_reverse_rejection_behavior(e2e_client):
    client, _ = e2e_client
    admin_tok = _login(client, "/api/users/admin/login", {"username": "admin", "password": "AdminPass1"})
    s1_tok = _login(
        client,
        "/api/users/student/register",
        None,
    ) if False else None

    r_reg = client.post(
        "/api/users/student/register",
        json={
            "name": "Student Dup",
            "email": "sdup@uni.edu",
            "admission_number": "2024DUP01",
            "password": "Student123",
        },
    )
    assert r_reg.status_code == 201
    s1_tok = r_reg.json()["access_token"]

    c_primary = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Drinking water purifier broken in hostel block C",
            "description": "Hostel block C drinking water purifier tap is leaking and not dispensing clean water.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    ).json()
    c_dup = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Hostel block C drinking water purifier not working",
            "description": "Clean drinking water purifier in hostel block C is leaking and broken.",
            "category": "Hostel",
            "is_anonymous": False,
        },
    ).json()
    c_other = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Hostel block C drinking water purifier is leaking",
            "description": "Drinking water purifier broken in hostel block C corridor.",
            "category": "Hostel",
        },
    ).json()
    # Unrelated contrast complaint in Hostel so shared purifier tokens retain IDF weight
    client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Broken study desk and cupboard lock in room 105",
            "description": "Wooden study table hinge and steel wardrobe padlock damaged inside room 105.",
            "category": "Hostel",
        },
    )

    # Admin list shows potential_duplicate_count > 0
    admin_list = client.get("/api/complaints/", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    dup_row = next(r for r in admin_list if r["complaint_id"] == c_dup["complaint_id"])
    assert dup_row["potential_duplicate_count"] >= 1

    # Verify reverse rejection behavior explicitly:
    # Reject c_other from c_dup -> forward search on c_dup excludes c_other,
    # while reverse search on c_other still shows c_dup because rejection is one-directional.
    assert client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/reject",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"candidate_complaint_id": c_other["complaint_id"]},
    ).status_code == 200

    fwd_ids = [d["complaint_id"] for d in client.get(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()]
    rev_ids = [d["complaint_id"] for d in client.get(
        f"/api/complaints/{c_other['complaint_id']}/duplicates",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()]
    assert c_other["complaint_id"] not in fwd_ids
    assert c_primary["complaint_id"] in fwd_ids
    assert c_dup["complaint_id"] in rev_ids  # Documented one-directional limitation

    # Admin merges c_dup into c_primary -> verify audit history on BOTH complaints and admin audit-logs
    r_merge = client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"primary_complaint_id": c_primary["complaint_id"], "remarks": "Verified duplicate by admin"},
    )
    assert r_merge.status_code == 200
    merged = r_merge.json()
    assert merged["status"] == "Closed"
    assert merged["merged_into_id"] == c_primary["id"]
    assert merged["merged_into_complaint_id"] == c_primary["complaint_id"]
    assert any(t["event"] == "Duplicate Merged" for t in merged["timeline"])

    primary_after = client.get(
        f"/api/complaints/{c_primary['complaint_id']}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()
    assert primary_after["status"] != "Closed"
    assert any(t["event"] == "Duplicate Linked" and c_dup["complaint_id"] in (t["remarks"] or "") for t in primary_after["timeline"])

    audit_logs = client.get("/api/admin/audit-logs", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    actions_by_target = {(a["action"], a["target_id"]) for a in audit_logs}
    assert ("Duplicate Merged", c_dup["complaint_id"]) in actions_by_target
    assert ("Duplicate Linked", c_primary["complaint_id"]) in actions_by_target
    assert ("Duplicate Rejected", c_dup["complaint_id"]) in actions_by_target


def test_running_server_deadline_crossing_without_periodic_scheduler(tmp_path):
    """
    Start a real uvicorn server against an isolated SQLite DB, submit a complaint,
    push its deadline into the past while the server remains running, verify no
    background periodic scheduler auto-escalates it after waiting, and confirm
    calling POST /api/admin/run-escalation escalates it immediately.
    """
    db_file = tmp_path / "live_sched_check.db"
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    test_admin_user = "e2e_sched_admin"
    test_admin_pass = "SchedAdminPass1"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    env["PYTHONPATH"] = backend_dir
    env["ADMIN_USERNAME"] = test_admin_user
    env["ADMIN_PASSWORD"] = test_admin_pass
    env["SECRET_KEY"] = "e2e-isolated-test-secret-key-min-32-chars"

    port = 8765
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=backend_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{base}/api/health", timeout=1) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.3)
        else:
            pytest.fail("Uvicorn test server failed to become healthy")

        def req(path, method="GET", body=None, token=None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            r = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))

        _, adm = req(
            "/api/users/login",
            "POST",
            {"identifier": test_admin_user, "password": test_admin_pass},
        )
        adm_tok = adm["access_token"]
        _, reg = req(
            "/api/users/student/register",
            "POST",
            {"name": "Live Timer", "email": "timer@uni.edu", "admission_number": "2024TIM01", "password": "Password1"},
        )
        s_tok = reg["access_token"]

        _, comp = req(
            "/api/complaints/json",
            "POST",
            {"title": "Hostel corridor light broken", "description": "Corridor tube light fused in hostel wing D.", "category": "Hostel"},
            token=s_tok,
        )
        cid = comp["complaint_id"]

        # Backdate deadline directly in the live SQLite DB while server stays running
        import sqlite3
        conn = sqlite3.connect(str(db_file))
        conn.execute("UPDATE complaints SET deadline_at = '2020-01-01 00:00:00' WHERE complaint_id = ?", (cid,))
        conn.commit()
        conn.close()

        time.sleep(2.0)
        _, after_wait = req(f"/api/complaints/{cid}", token=adm_tok)
        # Absence of periodic scheduler: status has NOT changed automatically while server stayed up
        assert after_wait["status"] != "Escalated"
        assert after_wait["escalation_level"] == 0

        # Explicit escalation trigger works immediately
        _, esc_res = req("/api/admin/run-escalation", "POST", token=adm_tok)
        assert esc_res["total_escalated"] >= 1
        _, after_trigger = req(f"/api/complaints/{cid}", token=adm_tok)
        assert after_trigger["status"] == "Escalated"
        assert after_trigger["escalation_level"] == 2
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
