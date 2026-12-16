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
    if current_staff.role == "principal":
        analytics = crud.get_analytics(db)
        queue = crud.get_complaints_for_authority(db, current_staff)
        scope = "university"
        dept_label = "All Departments (University-Wide)"
        extra = {"escalated_queue_count": len(queue)}
    elif current_staff.role == "hod":
        if current_staff.department_id is not None:
            analytics = crud.get_analytics(db, department_id=current_staff.department_id)
        else:
            analytics = crud.get_analytics(db, assigned_authority_id=current_staff.id)
        scope = "department"
        dept_label = current_staff.department_rel.name if current_staff.department_rel else "Department"
        extra = {}
    else:
        # Authority: primary statistics reflect complaints assigned directly to them
        analytics = crud.get_analytics(db, assigned_authority_id=current_staff.id)
        queue = crud.get_complaints_for_authority(db, current_staff)
        queue_metrics = crud.compute_complaint_metrics(queue)
        scope = "assigned"
        dept_label = current_staff.department_rel.name if current_staff.department_rel else "Assigned Queue"
        extra = {
            "department_queue_stats": {
                "total": queue_metrics["total"],
                "pending": queue_metrics["pending"],
                "in_progress": queue_metrics["in_progress"],
                "resolved": queue_metrics["resolved"],
                "reopened": queue_metrics["reopened"],
                "overdue": queue_metrics["overdue"],
            }
        }

    return {
        "staff_name": current_staff.name,
        "role": current_staff.role,
        "scope": scope,
        "department": dept_label,
        "department_id": current_staff.department_id,
        "stats": {
            "total": analytics["total"],
            "pending": analytics["pending"],
            "in_progress": analytics["in_progress"],
            "resolved": analytics["resolved"],
            "reopened": analytics["reopened"],
            "total_reopened": analytics["total_reopened"],
            "escalated": analytics["escalated"],
            "closed": analytics["closed"],
            "overdue": analytics["overdue"],
            "resolution_percentage": analytics["resolution_percentage"],
            "resolution_rate": analytics["resolution_rate"],
            "avg_resolution_hours": analytics["avg_resolution_hours"],
            "avg_resolution_days": analytics["avg_resolution_days"],
        },
        "by_status": {row["status"]: row["count"] for row in analytics["by_status"]},
        "by_priority": {row["priority"]: row["count"] for row in analytics["by_priority"]},
        "by_category": {row["category"]: row["count"] for row in analytics["by_category"]},
        "monthly_trend": analytics["monthly_trend"],
        "department_performance": analytics["department_performance"],
        "staff_performance": analytics["staff_performance"],
        **extra,
    }


@router.get("/dashboard/complaints", response_model=List[ComplaintResponse])
def staff_assigned_complaints(
    assigned_only: bool = False,
    current_staff: User = Depends(get_current_authority),
    db: Session = Depends(get_db),
):
    complaints = crud.get_complaints_for_authority(db, current_staff)
    if assigned_only:
        complaints = [c for c in complaints if c.assigned_authority_id == current_staff.id]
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
