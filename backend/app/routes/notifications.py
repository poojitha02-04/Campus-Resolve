from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session, joinedload

from app.auth import AUTHORITY_ROLES, get_current_user
from app.database import get_db
from app.models import Complaint, ComplaintStatusHistory, User
from app.schemas import NotificationResponse

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _scoped_history(db: Session, current_user: User, limit: int = 30):
    q = (
        db.query(ComplaintStatusHistory, Complaint)
        .join(Complaint, ComplaintStatusHistory.complaint_id == Complaint.id)
        .options(joinedload(ComplaintStatusHistory.complaint))
        .filter(ComplaintStatusHistory.event != "Internal Note")
    )
    if current_user.role == "student":
        q = q.filter(
            Complaint.student_id == current_user.id,
            ComplaintStatusHistory.event != "Duplicate Rejected",
        )
    elif current_user.role == "principal":
        q = q.filter(
            or_(
                Complaint.escalation_level >= 2,
                Complaint.assigned_authority_id == current_user.id,
            )
        )
    elif current_user.role in AUTHORITY_ROLES:
        q = q.filter(
            or_(
                Complaint.assigned_authority_id == current_user.id,
                Complaint.department_id == current_user.department_id,
            )
        )
    return q.order_by(desc(ComplaintStatusHistory.created_at)).limit(limit).all()


@router.get("/", response_model=List[NotificationResponse])
def get_notifications(
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = _scoped_history(db, current_user)
    return [
        NotificationResponse(
            id=h.id,
            title=f"Complaint {h.event}",
            message=h.remarks or f"{c.complaint_id}: {h.event}",
            event_type=h.event.lower().replace(" ", "_"),
            complaint_id=c.complaint_id,
            is_read=False if h.event == "Escalated" else True,
            created_at=h.created_at,
        )
        for h, c in rows
    ]


@router.get("/unread-count")
def unread_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = _scoped_history(db, current_user, limit=50)
    esc_count = sum(1 for h, _ in rows if h.event == "Escalated")
    return {"count": esc_count}


@router.post("/mark-read")
def mark_read(current_user: User = Depends(get_current_user)):
    return {"message": "Notifications acknowledged"}
