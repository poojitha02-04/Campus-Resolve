import csv
from datetime import datetime
import io
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app import crud
from app.auth import get_current_admin
from app.database import get_db
from app.models import Complaint, ComplaintStatusHistory, Department, User
from app.schemas import (
    AuditLogResponse,
    DepartmentCreate,
    DepartmentResponse,
    DepartmentUpdate,
    UserStatusUpdate,
    UserSummaryResponse,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users", response_model=List[UserSummaryResponse])
def list_users(
    role: Optional[str] = None,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    q = db.query(User).options(joinedload(User.department_rel))
    if role:
        q = q.filter(User.role == role)
    users = q.order_by(User.id).all()
    return [
        UserSummaryResponse(
            id=u.id,
            name=u.name,
            email=u.email,
            role=u.role,
            admission_number=u.admission_number,
            department_id=u.department_id,
            department=u.department_rel.name if u.department_rel else None,
            password_setup_required=bool(u.password_setup_required),
            is_active=bool(u.is_active),
            created_at=u.created_at,
        )
        for u in users
    ]


@router.patch("/users/{user_id}/status", response_model=UserSummaryResponse)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if user_id == current_admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="Admin cannot deactivate their own account")
    user = crud.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    user = crud.get_user_by_id(db, user_id)
    return UserSummaryResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        admission_number=user.admission_number,
        department_id=user.department_id,
        department=user.department_rel.name if user.department_rel else None,
        password_setup_required=bool(user.password_setup_required),
        is_active=bool(user.is_active),
        created_at=user.created_at,
    )


@router.get("/departments", response_model=List[DepartmentResponse])
def list_departments(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return crud.get_all_departments(db)


@router.post("/departments", response_model=DepartmentResponse)
def create_department(
    data: DepartmentCreate,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return crud.create_department(db, data)


@router.put("/departments/{dept_id}", response_model=DepartmentResponse)
def update_department(
    dept_id: int,
    data: DepartmentUpdate,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    dept = crud.update_department(db, dept_id, data)
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    return dept


@router.get("/audit-logs", response_model=List[AuditLogResponse])
def get_audit_logs(
    skip: int = 0,
    limit: int = 100,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ComplaintStatusHistory, Complaint)
        .join(Complaint, ComplaintStatusHistory.complaint_id == Complaint.id)
        .order_by(desc(ComplaintStatusHistory.created_at))
        .offset(skip)
        .limit(limit)
        .all()
    )
    result = []
    for h, c in rows:
        actor = h.performed_by_name or "System"
        if c.is_anonymous and h.performed_by_role == "student":
            actor = "Anonymous Student"
        result.append(
            AuditLogResponse(
                id=h.id,
                action=h.event,
                performed_by=actor,
                performed_by_role=h.performed_by_role or "system",
                target_type="complaint",
                target_id=c.complaint_id,
                details=h.remarks,
                created_at=h.created_at,
            )
        )
    return result


@router.get("/reports/complaints/csv")
def export_complaints_csv(
    status_filter: Optional[str] = Query(None, alias="status"),
    category_filter: Optional[str] = Query(None, alias="category"),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    complaints = crud.get_complaints_filtered(
        db, status_filter, category_filter, None, None, None, date_from, date_to, 0, 10000
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Complaint ID", "Student Name", "Admission Number", "Email",
        "Title", "Category", "Priority", "Status",
        "Assigned To", "Department", "Resolution Remarks",
        "SLA Breached", "Escalation Level", "Created At", "Resolved At",
    ])
    for c in complaints:
        s = crud.serialize_complaint(c, viewer=current_admin, include_nested=False)
        writer.writerow([
            s["complaint_id"],
            s["student_name"],
            s["admission_number"],
            s["student_email"],
            s["title"],
            s["category"],
            s["priority"],
            s["status"],
            s["assigned_to"] or "",
            s["assigned_department"] or "",
            s["resolution_remarks"] or "",
            "Yes" if s["sla_breached"] else "No",
            s["escalation_level"],
            s["created_at"].strftime("%Y-%m-%d %H:%M") if s["created_at"] else "",
            s["resolved_at"].strftime("%Y-%m-%d %H:%M") if s["resolved_at"] else "",
        ])

    output.seek(0)
    filename = f"grievease_complaints_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/reports/analytics/json")
def export_analytics_json(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    data = crud.get_analytics(db)
    data["exported_at"] = datetime.now().isoformat()
    output = json.dumps(data, indent=2, default=str)
    filename = f"grievease_analytics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    return StreamingResponse(
        iter([output]),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/backup")
def backup_database(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Export 4-table state safely as JSON (secrets/hashes excluded)."""
    def serialize(obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        return str(obj)

    excluded_user_cols = {"hashed_password", "setup_token_hash", "setup_token_expires_at"}
    data = {
        "backup_at": datetime.now().isoformat(),
        "users": [
            {
                k: getattr(row, k)
                for k in row.__table__.columns.keys()
                if k not in excluded_user_cols
            }
            for row in db.query(User).all()
        ],
        "departments": [
            {c: getattr(row, c) for c in row.__table__.columns.keys()}
            for row in db.query(Department).all()
        ],
        "complaints": [
            crud.serialize_complaint(row, viewer=current_admin, include_nested=False)
            for row in crud.get_complaints_filtered(db, limit=10000)
        ],
        "complaint_status_history": [
            {c: getattr(row, c) for c in row.__table__.columns.keys()}
            for row in db.query(ComplaintStatusHistory).all()
        ],
    }

    output = json.dumps(data, default=serialize, indent=2)
    filename = f"grievease_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    return StreamingResponse(
        iter([output]),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/system/stats")
def system_stats(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return {
        "total_students": db.query(User).filter(User.role == "student").count(),
        "total_authorities": db.query(User).filter(User.role.in_(["authority", "hod", "principal"]), User.is_active == True).count(),
        "total_departments": db.query(Department).count(),
        "analytics": crud.get_analytics(db),
    }
