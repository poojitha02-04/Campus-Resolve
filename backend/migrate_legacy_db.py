"""Non-destructive migration from legacy database/grievease.db to 4-table backend/grievease.db."""

import hashlib
import os
import sqlite3
from collections import defaultdict
from datetime import datetime

from sqlalchemy import text

from app.database import Base, SessionLocal, engine
from app.models import Complaint, ComplaintStatusHistory, Department, User

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LEGACY_DB_PATH = os.path.join(BASE_DIR, "database", "grievease.db")
BACKUP_DB_PATH = os.path.abspath(os.path.join(BASE_DIR, "..", "backup_original", "database", "grievease.db"))
TARGET_DB_PATH = os.path.join(os.path.dirname(__file__), "grievease.db")
REPORT_PATH = os.path.join(BASE_DIR, "docs", "phase2_migration_report.md")

SLA_DAYS = {
    "Academic": 5,
    "Administration": 3,
    "Examination": 5,
    "Fees": 3,
    "Hostel": 2,
    "IT Support": 1,
    "Infrastructure": 7,
    "Library": 3,
    "Security": 1,
    "Transport": 3,
}

KNOWN_STATUSES = {"Pending", "Assigned", "In Progress", "Escalated", "Resolved", "Closed"}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_dt(val):
    if val is None or isinstance(val, datetime):
        return val
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return datetime.fromisoformat(s)


def run_migration() -> dict:
    if not os.path.exists(LEGACY_DB_PATH):
        raise FileNotFoundError(f"Legacy database not found at {LEGACY_DB_PATH}")

    legacy_sha_before = sha256_file(LEGACY_DB_PATH)
    backup_sha_before = sha256_file(BACKUP_DB_PATH) if os.path.exists(BACKUP_DB_PATH) else None

    if os.path.exists(TARGET_DB_PATH):
        os.remove(TARGET_DB_PATH)

    Base.metadata.create_all(bind=engine)

    src = sqlite3.connect(f"file:{LEGACY_DB_PATH}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    cur = src.cursor()

    db = SessionLocal()
    discrepancies = []

    try:
        # 1. Migrate departments (preserve exact IDs 1..10)
        dept_rows = cur.execute("SELECT * FROM departments ORDER BY id").fetchall()
        dept_by_name = {}
        for r in dept_rows:
            deadline_hours = SLA_DAYS.get(r["handles_category"], 3) * 24
            dept = Department(
                id=r["id"],
                name=r["name"],
                code=r["code"],
                handles_category=r["handles_category"] or "Other",
                head_name=r["head_name"],
                head_email=r["head_email"],
                deadline_hours=deadline_hours,
                is_active=bool(r["is_active"]),
                created_at=parse_dt(r["created_at"]),
            )
            db.add(dept)
            dept_by_name[r["name"]] = r["id"]
        db.flush()

        # 2. Migrate users (admins -> id, staff -> 100+id, students -> 1000+id)
        name_role_index = defaultdict(list)

        admin_rows = cur.execute("SELECT * FROM admins ORDER BY id").fetchall()
        for r in admin_rows:
            u = User(
                id=r["id"],
                name=r["name"] or r["username"],
                email=r["email"] or f"{r['username']}@university.edu",
                username=r["username"],
                admission_number=None,
                hashed_password=r["hashed_password"],
                password_setup_required=False,
                role="admin",
                department_id=None,
                designation="System Administrator",
                is_active=bool(r["is_active"]),
                created_at=parse_dt(r["created_at"]),
            )
            db.add(u)
            name_role_index[(u.name, "admin")].append(u.id)

        staff_rows = cur.execute("SELECT * FROM staff ORDER BY id").fetchall()
        staff_id_map = {}
        for r in staff_rows:
            mapped_dept_id = r["department_id"] or dept_by_name.get(r["department"])
            if mapped_dept_id is None:
                discrepancies.append(f"Staff ID {r['id']} ({r['email']}) has unmapped department '{r['department']}'.")
            target_role = "hod" if r["role"] == "department_head" else "authority"
            new_uid = 100 + r["id"]
            u = User(
                id=new_uid,
                name=r["name"],
                email=r["email"],
                username=None,
                admission_number=None,
                hashed_password=r["hashed_password"],
                password_setup_required=False,
                role=target_role,
                department_id=mapped_dept_id,
                designation=r["designation"],
                phone=r["phone"],
                is_active=bool(r["is_active"]),
                created_at=parse_dt(r["created_at"]),
            )
            db.add(u)
            staff_id_map[r["id"]] = new_uid
            name_role_index[(u.name, "staff")].append(new_uid)

        student_rows = cur.execute("SELECT * FROM students ORDER BY id").fetchall()
        student_by_admn = {}
        for r in student_rows:
            new_uid = 1000 + r["id"]
            u = User(
                id=new_uid,
                name=r["name"],
                email=r["email"],
                username=None,
                admission_number=r["admission_number"],
                hashed_password=None,  # Never assign shared default password
                password_setup_required=True,
                setup_token_hash=None,
                setup_token_expires_at=None,
                role="student",
                department_id=None,
                phone=r["phone"],
                semester=r["semester"],
                is_active=bool(r["is_active"]),
                created_at=parse_dt(r["created_at"]),
            )
            db.add(u)
            student_by_admn[r["admission_number"]] = new_uid
            name_role_index[(u.name, "student")].append(new_uid)

        db.flush()

        # Check duplicate names in users for awareness
        for (uname, urole), uids in name_role_index.items():
            if len(uids) > 1:
                discrepancies.append(
                    f"Ambiguous user name '{uname}' for role '{urole}' (IDs {uids}); "
                    "timeline rows will not auto-link by name alone if ambiguous."
                )

        # 3. Migrate complaints (preserve exact IDs 1..31, complaint_id, and exact status)
        complaint_rows = cur.execute("SELECT * FROM complaints ORDER BY id").fetchall()
        for r in complaint_rows:
            student_id = student_by_admn.get(r["admission_number"])
            if student_id is None:
                raise ValueError(
                    f"Complaint {r['id']} ({r['complaint_id']}) references unknown admission_number '{r['admission_number']}'"
                )
            dept_id = dept_by_name.get(r["assigned_department"]) if r["assigned_department"] else None
            auth_id = staff_id_map.get(r["assigned_staff_id"]) if r["assigned_staff_id"] else None
            if r["assigned_staff_id"] and auth_id is None:
                discrepancies.append(f"Complaint {r['complaint_id']} staff_id={r['assigned_staff_id']} unmapped.")

            esc_level = r["escalation_level"] or 0
            c = Complaint(
                id=r["id"],
                complaint_id=r["complaint_id"],
                student_id=student_id,
                is_anonymous=False,
                title=r["title"],
                description=r["description"],
                category=r["category"],
                subcategory=r["subcategory"],
                predicted_category=r["category"],
                priority=r["priority"] or "Medium",
                predicted_priority=r["priority"] or "Medium",
                status=r["status"],  # Preserved verbatim!
                department_id=dept_id,
                assigned_authority_id=auth_id,
                resolution_remarks=r["admin_remarks"],
                internal_notes=r["internal_notes"],
                reopen_reason=None,
                file_path=r["file_path"],
                rating=r["rating"],
                rating_feedback=r["rating_feedback"],
                deadline_at=parse_dt(r["sla_deadline"]),
                sla_breached=bool(r["sla_breached"]),
                escalation_level=esc_level,
                is_escalated=(r["status"] == "Escalated" or esc_level > 0),
                escalated_at=parse_dt(r["escalated_at"]),
                merged_into_id=None,
                created_at=parse_dt(r["created_at"]),
                updated_at=parse_dt(r["updated_at"]),
                resolved_at=parse_dt(r["resolved_at"]),
            )
            db.add(c)
        db.flush()

        # 4. Migrate complaint_timeline -> complaint_status_history (preserve exact IDs 1..92)
        tl_rows = cur.execute("SELECT * FROM complaint_timeline ORDER BY id").fetchall()
        mapped_actor_count = 0
        unmapped_actor_count = 0
        for r in tl_rows:
            perf_name = r["performed_by"]
            perf_role = r["performed_by_role"]
            role_group = (
                "staff" if perf_role in ("staff", "authority", "hod", "principal")
                else "admin" if perf_role in ("admin", "super_admin")
                else "student" if perf_role == "student"
                else None
            )
            changed_by_id = None
            if perf_name and role_group:
                candidates = name_role_index.get((perf_name, role_group), [])
                if len(candidates) == 1:
                    changed_by_id = candidates[0]
                    mapped_actor_count += 1
                else:
                    unmapped_actor_count += 1
                    if len(candidates) > 1:
                        discrepancies.append(
                            f"Timeline {r['id']} performer '{perf_name}' ({perf_role}) matched multiple users {candidates}; left changed_by_id=NULL."
                        )
            else:
                unmapped_actor_count += 1

            status_snapshot = r["event"] if r["event"] in KNOWN_STATUSES else None
            h = ComplaintStatusHistory(
                id=r["id"],
                complaint_id=r["complaint_db_id"],
                event=r["event"],
                status=status_snapshot,
                escalation_level=2 if r["event"] == "Escalated" else 0,
                remarks=r["description"],
                changed_by_id=changed_by_id,
                performed_by_name=perf_name,
                performed_by_role=perf_role,
                created_at=parse_dt(r["created_at"]),
            )
            db.add(h)

        db.commit()

        # Verify FK integrity & counts on target DB
        fk_errors = db.execute(text("PRAGMA foreign_key_check")).fetchall()
        if fk_errors:
            raise RuntimeError(f"Foreign key violations detected in target DB: {fk_errors}")

        legacy_counts = {
            "departments": cur.execute("SELECT COUNT(*) FROM departments").fetchone()[0],
            "admins": cur.execute("SELECT COUNT(*) FROM admins").fetchone()[0],
            "staff": cur.execute("SELECT COUNT(*) FROM staff").fetchone()[0],
            "students": cur.execute("SELECT COUNT(*) FROM students").fetchone()[0],
            "complaints": cur.execute("SELECT COUNT(*) FROM complaints").fetchone()[0],
            "complaint_timeline": cur.execute("SELECT COUNT(*) FROM complaint_timeline").fetchone()[0],
            "complaint_comments": cur.execute("SELECT COUNT(*) FROM complaint_comments").fetchone()[0],
            "notifications": cur.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
            "audit_logs": cur.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
        }
        legacy_statuses = cur.execute(
            "SELECT status, COUNT(*) FROM complaints GROUP BY status ORDER BY status"
        ).fetchall()

        target_counts = {
            "departments": db.query(Department).count(),
            "users_total": db.query(User).count(),
            "users_admin": db.query(User).filter(User.role == "admin").count(),
            "users_authority": db.query(User).filter(User.role.in_(["authority", "hod", "principal"])).count(),
            "users_student": db.query(User).filter(User.role == "student").count(),
            "complaints": db.query(Complaint).count(),
            "complaint_status_history": db.query(ComplaintStatusHistory).count(),
        }
        target_statuses = db.execute(
            text("SELECT status, COUNT(*) FROM complaints GROUP BY status ORDER BY status")
        ).fetchall()

        assert target_counts["departments"] == legacy_counts["departments"]
        assert target_counts["users_admin"] == legacy_counts["admins"]
        assert target_counts["users_authority"] == legacy_counts["staff"]
        assert target_counts["users_student"] == legacy_counts["students"]
        assert target_counts["complaints"] == legacy_counts["complaints"]
        assert target_counts["complaint_status_history"] == legacy_counts["complaint_timeline"]
        assert [tuple(r) for r in legacy_statuses] == [tuple(r) for r in target_statuses]

        legacy_sha_after = sha256_file(LEGACY_DB_PATH)
        backup_sha_after = sha256_file(BACKUP_DB_PATH) if os.path.exists(BACKUP_DB_PATH) else None
        assert legacy_sha_before == legacy_sha_after, "Source database/grievease.db checksum changed!"
        if backup_sha_before:
            assert backup_sha_before == backup_sha_after, "Backup database checksum changed!"

        report = {
            "legacy_sha256": legacy_sha_after,
            "backup_sha256": backup_sha_after,
            "legacy_counts": legacy_counts,
            "target_counts": target_counts,
            "statuses": [tuple(r) for r in target_statuses],
            "mapped_actor_count": mapped_actor_count,
            "unmapped_actor_count": unmapped_actor_count,
            "fk_violations": len(fk_errors),
            "discrepancies": discrepancies,
        }
        _write_report(report)
        return report
    finally:
        db.close()
        src.close()


def _write_report(report: dict):
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    disc_lines = "\n".join(f"- {d}" for d in report["discrepancies"]) if report["discrepancies"] else "- None"
    status_lines = "\n".join(f"| `{s}` | {cnt} | {cnt} |" for s, cnt in report["statuses"])
    lc = report["legacy_counts"]
    tc = report["target_counts"]

    content = f"""# Phase 2 Migration & Verification Report

Generated: {datetime.now().isoformat(timespec="seconds")}

## 1. Source & Backup Integrity (SHA-256 Checksums)
- `database/grievease.db`: `{report['legacy_sha256']}` (unchanged before and after migration)
- `backup_original/database/grievease.db`: `{report['backup_sha256']}` (unchanged before and after migration)
- Target DB created separately at: `backend/grievease.db`
- `PRAGMA foreign_key_check` violations on `backend/grievease.db`: **{report['fk_violations']}**

## 2. Row Count Mapping Verification

| Source (`database/grievease.db`) | Source Rows | Target (`backend/grievease.db`) | Target Rows |
|---|---|---|---|
| `departments` | {lc['departments']} | `departments` (`id` 1..10) | {tc['departments']} |
| `admins` | {lc['admins']} | `users` (`role='admin'`, `id` 1) | {tc['users_admin']} |
| `staff` | {lc['staff']} | `users` (`role='authority'`, `id` 101..110) | {tc['users_authority']} |
| `students` | {lc['students']} | `users` (`role='student'`, `id` 1001..1014) | {tc['users_student']} |
| `complaints` | {lc['complaints']} | `complaints` (`id` 1..31) | {tc['complaints']} |
| `complaint_timeline` | {lc['complaint_timeline']} | `complaint_status_history` (`id` 1..92) | {tc['complaint_status_history']} |

## 3. Preserved Complaint Statuses

| Status | Legacy Count | Migrated Count |
|---|---|---|
{status_lines}

## 4. Timeline Performer Mapping
- Unambiguously linked to `users.id` (`changed_by_id` set): **{report['mapped_actor_count']}** rows
- Preserved with `performed_by_name` and `changed_by_id = NULL` (`System` or non-user actor): **{report['unmapped_actor_count']}** rows

## 5. Legacy Tables Not Migrated (Preserved in Original DB)
The following auxiliary tables remain untouched in `database/grievease.db` and are intentionally excluded from the simplified 4-table target schema:
- `complaint_comments` ({lc['complaint_comments']} rows)
- `notifications` ({lc['notifications']} rows)
- `audit_logs` ({lc['audit_logs']} rows)

## 6. Data Discrepancies & Observations
{disc_lines}
- Migrated students (`id` 1001..1014) have `hashed_password = NULL` and `password_setup_required = True` (no shared default password assigned).
"""
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write(content)


if __name__ == "__main__":
    result = run_migration()
    print("Migration succeeded:", result["target_counts"])
    print("FK violations:", result["fk_violations"])
    print("Report saved to:", REPORT_PATH)
