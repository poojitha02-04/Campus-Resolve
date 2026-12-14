from datetime import timedelta
from sqlalchemy.orm import Session, joinedload

from app import crud
from app.config import settings
from app.models import Complaint


def run_escalation(db: Session) -> dict:
    """
    Deadline-based escalation:
    - Level 1 (HOD): complaint is open and past its department/SLA deadline_at
    - Level 2 (Principal): complaint remains open >= ESCALATION_PRINCIPAL_OVERDUE_HOURS past deadline_at
    Prevents duplicate escalation events by escalating only when target_level > current escalation_level.
    """
    now = crud.utcnow()
    eligible_statuses = ("Pending", "Assigned", "In Progress", "Escalated")

    complaints = (
        db.query(Complaint)
        .options(joinedload(Complaint.department_rel))
        .filter(
            Complaint.status.in_(eligible_statuses),
            Complaint.merged_into_id == None,
        )
        .all()
    )

    counts = {1: 0, 2: 0}

    for c in complaints:
        deadline = crud._as_utc(c.deadline_at)
        if not deadline:
            created = crud._as_utc(c.created_at)
            if not created:
                continue
            dept_hours = (
                c.department_rel.deadline_hours
                if c.department_rel and c.department_rel.deadline_hours
                else crud.SLA_DAYS.get(c.category, 3) * 24
            )
            deadline = created + timedelta(hours=dept_hours)
            c.deadline_at = deadline

        if now <= deadline:
            continue

        overdue_hours = (now - deadline).total_seconds() / 3600.0
        current_level = c.escalation_level or 0

        if overdue_hours >= settings.ESCALATION_PRINCIPAL_OVERDUE_HOURS:
            target_level = 2
        else:
            target_level = 1

        if target_level > current_level:
            crud.escalate_complaint(db, c.complaint_id, target_level, "System (Deadline Escalation)")
            counts[target_level] += 1

    total = sum(counts.values())
    return {"total_escalated": total, "by_level": counts, "run_at": now.isoformat()}
