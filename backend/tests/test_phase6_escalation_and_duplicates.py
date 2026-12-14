from datetime import timedelta
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import crud
from app.auth import get_password_hash
from app.database import Base, get_db
from app.main import app
from app.models import Complaint, ComplaintStatusHistory, Department, User
from app.services.escalation_service import run_escalation


@pytest.fixture()
def phase6_client(tmp_path):
    db_file = tmp_path / "test_phase6.db"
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
        id=1, name="Admin", email="admin@uni.edu", username="admin",
        hashed_password=get_password_hash("AdminPass1"), role="admin", is_active=True,
    )
    auth_hostel = User(
        id=101, name="Hostel Warden", email="warden@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=1, is_active=True,
    )
    hod_hostel = User(
        id=102, name="Hostel HOD", email="hod.hostel@uni.edu",
        hashed_password=get_password_hash("HodPass12"), role="hod", department_id=1, is_active=True,
    )
    auth_trans = User(
        id=103, name="Transport Officer", email="trans@uni.edu",
        hashed_password=get_password_hash("AuthPass1"), role="authority", department_id=2, is_active=True,
    )
    principal = User(
        id=104, name="Principal", email="principal@uni.edu",
        hashed_password=get_password_hash("PrinPass1"), role="principal", is_active=True,
    )
    s1 = User(
        id=1001, name="Student One", email="s1@uni.edu", admission_number="2024S1",
        hashed_password=get_password_hash("Password1"), role="student", is_active=True,
    )
    s2 = User(
        id=1002, name="Student Two", email="s2@uni.edu", admission_number="2024S2",
        hashed_password=get_password_hash("Password1"), role="student", is_active=True,
    )
    db.add_all([admin, auth_hostel, hod_hostel, auth_trans, principal, s1, s2])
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


def _tok(client, url, payload):
    r = client.post(url, json=payload)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_department_sla_deadline_and_repeated_escalation_safety(phase6_client):
    client, SessionLocal = phase6_client
    s1_tok = _tok(client, "/api/users/student/login", {"email": "s1@uni.edu", "password": "Password1"})
    warden_tok = _tok(client, "/api/users/authority/login", {"email": "warden@uni.edu", "password": "AuthPass1"})
    hod_tok = _tok(client, "/api/users/authority/login", {"email": "hod.hostel@uni.edu", "password": "HodPass12"})
    prin_tok = _tok(client, "/api/users/authority/login", {"email": "principal@uni.edu", "password": "PrinPass1"})

    # Submit Hostel (12h SLA) and Transport (36h SLA)
    c_hostel = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "No water in hostel block B",
            "description": "Tap water supply stopped completely in hostel block B.",
            "category": "Hostel",
        },
    ).json()
    c_trans = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Bus route 5 delay",
            "description": "Bus route 5 arrives 30 minutes late every morning.",
            "category": "Transport",
        },
    ).json()

    # Check department-specific SLA calculation (Hostel=12h, Transport=36h)
    db = SessionLocal()
    h_obj = crud.get_complaint_by_id(db, c_hostel["complaint_id"])
    t_obj = crud.get_complaint_by_id(db, c_trans["complaint_id"])
    h_hours = (crud._as_utc(h_obj.deadline_at) - crud._as_utc(h_obj.created_at)).total_seconds() / 3600
    t_hours = (crud._as_utc(t_obj.deadline_at) - crud._as_utc(t_obj.created_at)).total_seconds() / 3600
    assert 11.5 <= h_hours <= 12.5
    assert 35.5 <= t_hours <= 36.5

    # Not overdue yet -> 0 escalated
    res0 = run_escalation(db)
    assert res0["total_escalated"] == 0

    # Make hostel complaint 3 hours overdue -> Level 1 (HOD)
    h_obj.deadline_at = crud.utcnow() - timedelta(hours=3)
    db.commit()
    res1 = run_escalation(db)
    assert res1["total_escalated"] == 1
    assert res1["by_level"][1] == 1

    # Repeated run at same overdue time creates NO duplicate escalation events
    res1_repeat = run_escalation(db)
    assert res1_repeat["total_escalated"] == 0
    db.refresh(h_obj)
    esc_events_1 = [h for h in h_obj.history if h.event == "Escalated"]
    assert len(esc_events_1) == 1
    assert h_obj.escalation_level == 1
    db.close()

    # Principal does NOT see Level 1 yet, HOD sees it & receives escalation notification
    assert client.get(f"/api/complaints/{c_hostel['complaint_id']}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 403
    hod_notifs = client.get("/api/notifications/", headers={"Authorization": f"Bearer {hod_tok}"}).json()
    assert any(n["complaint_id"] == c_hostel["complaint_id"] and "escalated" in n["event_type"] for n in hod_notifs)

    # Student and regular Authority cannot trigger escalation endpoint
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {s1_tok}"}).status_code == 403
    assert client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {warden_tok}"}).status_code == 403

    # Make hostel complaint 30 hours overdue (>= 24h past deadline) -> Level 2 (Principal)
    db = SessionLocal()
    h_obj = crud.get_complaint_by_id(db, c_hostel["complaint_id"])
    h_obj.deadline_at = crud.utcnow() - timedelta(hours=30)
    db.commit()
    db.close()

    r_run2 = client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {hod_tok}"})
    assert r_run2.status_code == 200
    assert r_run2.json()["by_level"]["2"] == 1

    # Repeated API run creates 0 duplicate escalations
    r_run2_rep = client.post("/api/admin/run-escalation", headers={"Authorization": f"Bearer {prin_tok}"})
    assert r_run2_rep.json()["total_escalated"] == 0

    # Principal can now view complaint and escalation notification
    assert client.get(f"/api/complaints/{c_hostel['complaint_id']}", headers={"Authorization": f"Bearer {prin_tok}"}).status_code == 200
    prin_notifs = client.get("/api/notifications/", headers={"Authorization": f"Bearer {prin_tok}"}).json()
    assert any(n["complaint_id"] == c_hostel["complaint_id"] and "escalated" in n["event_type"] for n in prin_notifs)


def test_duplicate_detection_reject_merge_isolation_and_privacy(phase6_client):
    client, _ = phase6_client
    s1_tok = _tok(client, "/api/users/student/login", {"email": "s1@uni.edu", "password": "Password1"})
    s2_tok = _tok(client, "/api/users/student/login", {"email": "s2@uni.edu", "password": "Password1"})
    warden_tok = _tok(client, "/api/users/authority/login", {"email": "warden@uni.edu", "password": "AuthPass1"})
    trans_tok = _tok(client, "/api/users/authority/login", {"email": "trans@uni.edu", "password": "AuthPass1"})

    # Two similar Hostel complaints (one anonymous!) + one unrelated Hostel complaint
    c_orig = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s1_tok}"},
        json={
            "title": "Water leakage on hostel second floor bathroom pipe",
            "description": "Bathroom pipe leaking continuously on hostel second floor corridor.",
            "category": "Hostel",
            "is_anonymous": True,
        },
    ).json()
    c_dup = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={
            "title": "Second floor hostel bathroom pipe water leakage",
            "description": "Continuous water leakage from pipe in second floor hostel bathroom.",
            "category": "Hostel",
            "is_anonymous": False,
        },
    ).json()
    c_diff = client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={
            "title": "Broken study desk in hostel room 102",
            "description": "Wooden chair and study desk leg damaged inside room 102.",
            "category": "Hostel",
        },
    ).json()

    # Neither was auto-merged or blocked on submission
    assert c_dup["merged_into_id"] is None
    assert c_orig["merged_into_id"] is None

    # Student cannot access duplicate suggestions, reject, or merge endpoints
    assert client.get(f"/api/complaints/{c_dup['complaint_id']}/duplicates", headers={"Authorization": f"Bearer {s2_tok}"}).status_code == 403
    assert client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/reject",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={"candidate_complaint_id": c_orig["complaint_id"]},
    ).status_code == 403
    assert client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {s2_tok}"},
        json={"primary_complaint_id": c_orig["complaint_id"]},
    ).status_code == 403

    # Transport authority (different dept) cannot access or merge Hostel duplicates
    assert client.get(f"/api/complaints/{c_dup['complaint_id']}/duplicates", headers={"Authorization": f"Bearer {trans_tok}"}).status_code == 403
    assert client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {trans_tok}"},
        json={"primary_complaint_id": c_orig["complaint_id"]},
    ).status_code == 403

    # Hostel authority sees c_orig as duplicate suggestion with anonymous identity masked
    dups = client.get(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates",
        headers={"Authorization": f"Bearer {warden_tok}"},
    ).json()
    assert any(d["complaint_id"] == c_orig["complaint_id"] and d["similarity_score"] >= 0.45 for d in dups)
    assert all(d["complaint_id"] != c_diff["complaint_id"] for d in dups)
    orig_match = next(d for d in dups if d["complaint_id"] == c_orig["complaint_id"])
    assert orig_match["student_name"] == "Anonymous Student"
    assert orig_match["admission_number"] == "ANONYMOUS"

    # High threshold filters out suggestions cleanly
    dups_strict = client.get(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates",
        params={"threshold": 0.99},
        headers={"Authorization": f"Bearer {warden_tok}"},
    ).json()
    assert dups_strict == []

    # Reject suggestion removes it from future duplicate checks and stays hidden from students
    r_rej = client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/reject",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"candidate_complaint_id": c_orig["complaint_id"]},
    )
    assert r_rej.status_code == 200
    assert client.get(f"/api/complaints/{c_dup['complaint_id']}/duplicates", headers={"Authorization": f"Bearer {warden_tok}"}).json() == []
    student_tl = client.get(f"/api/complaints/{c_dup['complaint_id']}/timeline", headers={"Authorization": f"Bearer {s2_tok}"}).json()
    assert all(e["event"] != "Duplicate Rejected" for e in student_tl)

    # Cannot merge complaint into itself
    assert client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"primary_complaint_id": c_dup["complaint_id"]},
    ).status_code == 400

    # Explicit merge confirms & preserves original description/audit trail
    r_merge = client.post(
        f"/api/complaints/{c_dup['complaint_id']}/duplicates/merge",
        headers={"Authorization": f"Bearer {warden_tok}"},
        json={"primary_complaint_id": c_orig["complaint_id"], "remarks": "Same 2nd floor bathroom leak"},
    )
    assert r_merge.status_code == 200
    merged = r_merge.json()
    assert merged["status"] == "Closed"
    assert merged["merged_into_id"] == c_orig["id"]
    assert merged["title"] == "Second floor hostel bathroom pipe water leakage"
    assert any(t["event"] == "Duplicate Merged" for t in merged["timeline"])
