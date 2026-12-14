from collections import Counter
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import crud
from app.auth import (
    get_current_admin,
    get_current_authority,
    get_staff_or_admin,
)
from app.database import get_db
from app.duplicate_detector import count_duplicate_suggestions_batch
from app.models import User
from app.schemas import ComplaintResponse, StaffCreate, StaffResponse, StaffUpdate

router = APIRouter(prefix="/api/staff", tags=["staff"])


@router.get("/dashboard/me")
def staff_dashboard(
    current_staff: User = Depends(get_current_authority),
    db: Session = Depends(get_db),
):
    complaints = crud.get_complaints_for_authority(db, current_staff)
    total = len(complaints)
    pending = sum(1 for c in complaints if c.status in ("Pending", "Assigned"))
    in_prog = sum(1 for c in complaints if c.status == "In Progress")
    resolved = sum(1 for c in complaints if c.status in ("Resolved", "Closed"))
    escalated = sum(1 for c in complaints if c.status == "Escalated" or c.is_escalated)
    return {
        "staff_name": current_staff.name,
        "role": current_staff.role,
        "department": current_staff.department_rel.name if current_staff.department_rel else "All Departments",
        "department_id": current_staff.department_id,
        "stats": {
            "total": total,
            "pending": pending,
            "in_progress": in_prog,
            "resolved": resolved,
            "escalated": escalated,
        },
        "by_status": dict(Counter(c.status for c in complaints)),
        "by_priority": dict(Counter(c.priority for c in complaints)),
        "by_category": dict(Counter(c.category for c in complaints)),
    }


@router.get("/dashboard/complaints", response_model=List[ComplaintResponse])
def staff_assigned_complaints(
    current_staff: User = Depends(get_current_authority),
    db: Session = Depends(get_db),
):
    complaints = crud.get_complaints_for_authority(db, current_staff)
    dup_counts = count_duplicate_suggestions_batch(db, complaints, current_staff, crud.can_access_complaint)
    result = []
    for c in complaints:
        item = crud.serialize_complaint(c, viewer=current_staff)
        item["potential_duplicate_count"] = dup_counts.get(c.complaint_id, 0)
        result.append(item)
    return result


@router.post("/", response_model=StaffResponse)
def create_staff(
    staff_data: StaffCreate,
    request: Request,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        staff = crud.create_staff(db, staff_data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return crud.serialize_staff(staff)


@router.get("/", response_model=List[StaffResponse])
def list_staff(
    active_only: bool = True,
    department: Optional[str] = None,
    current_user: User = Depends(get_staff_or_admin),
    db: Session = Depends(get_db),
):
    if current_user.role == "admin":
        if department:
            dept = crud.get_department_by_name(db, department)
            staff_list = crud.get_staff_by_department_id(db, dept.id) if dept else []
        else:
            staff_list = crud.get_all_staff(db, active_only=active_only)
    elif current_user.role == "hod":
        if not current_user.department_id:
            staff_list = []
        else:
            staff_list = crud.get_staff_by_department_id(db, current_user.department_id)
    else:
        raise HTTPException(status_code=403, detail="Admin or HOD access required")
    return [crud.serialize_staff(s) for s in staff_list]


@router.get("/{staff_id}", response_model=StaffResponse)
def get_staff_detail(
    staff_id: int,
    current_user: User = Depends(get_staff_or_admin),
    db: Session = Depends(get_db),
):
    if current_user.role != "admin" and current_user.id != staff_id:
        raise HTTPException(status_code=403, detail="Not authorized to view other authority profiles")
    staff = crud.get_staff_by_id(db, staff_id)
    if not staff:
        raise HTTPException(status_code=404, detail="Authority user not found")
    return crud.serialize_staff(staff)


@router.put("/{staff_id}", response_model=StaffResponse)
def update_staff(
    staff_id: int,
    data: StaffUpdate,
    request: Request,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    staff = crud.update_staff(db, staff_id, data)
    if not staff:
        raise HTTPException(status_code=404, detail="Authority user not found")
    return crud.serialize_staff(staff)


@router.delete("/{staff_id}")
def deactivate_staff(
    staff_id: int,
    request: Request,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    staff = crud.update_staff(db, staff_id, StaffUpdate(is_active=False))
    if not staff:
        raise HTTPException(status_code=404, detail="Authority user not found")
    return {"message": f"Authority {staff.name} deactivated"}
