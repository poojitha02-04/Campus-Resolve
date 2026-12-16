from datetime import datetime
import os
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app import crud
from app.auth import (
    AUTHORITY_ROLES,
    get_authority_or_admin,
    get_current_admin,
    get_current_student,
    get_current_user,
)
from app.config import settings
from app.database import get_db
from app.duplicate_detector import count_duplicate_suggestions_batch, find_duplicate_suggestions
from app.models import User
from app.nlp import predict_category_details, predict_priority_details
from app.schemas import (
    BulkUpdateRequest,
    CommentCreate,
    CommentResponse,
    ComplaintCreate,
    ComplaintEdit,
    ComplaintRating,
    ComplaintReopen,
    ComplaintResponse,
    ComplaintStats,
    ComplaintUpdate,
    DuplicateMergeRequest,
    DuplicateRejectRequest,
    DuplicateSuggestion,
)

router = APIRouter(prefix="/api/complaints", tags=["complaints"])

UPLOAD_DIR = settings.UPLOAD_DIR
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {f".{ext}" for ext in settings.ALLOWED_EXTENSIONS}
MAX_FILE_SIZE = settings.MAX_FILE_SIZE_MB * 1024 * 1024


def _resolve_submitter(current_user: User, admission_number: Optional[str], db: Session) -> User:
    if current_user.role == "student":
        if admission_number and admission_number.strip() != current_user.admission_number:
            raise HTTPException(status_code=403, detail="You can only submit for your own account")
        return current_user
    if current_user.role == "admin" and admission_number:
        target = crud.get_student_by_admission(db, admission_number.strip())
        if not target:
            raise HTTPException(status_code=404, detail="Target student account not found")
        return target
    raise HTTPException(status_code=403, detail="Student account required to submit complaints")


@router.get("/stats", response_model=ComplaintStats)
def get_stats(db: Session = Depends(get_db)):
    """Public aggregate counters — contains no personal information."""
    return crud.get_complaint_statistics(db)


@router.get("/my-stats", response_model=ComplaintStats)
def get_my_stats(
    current_student: User = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """Real-time statistics scoped to the logged-in student's own complaints."""
    return crud.get_complaint_statistics(db, student_id=current_student.id)


@router.get("/analytics")
def get_analytics(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return crud.get_analytics(db)


@router.get("/predict-category")
def predict_complaint_category(
    text: Optional[str] = Query(""),
    current_user: User = Depends(get_current_user),
):
    cat_res = predict_category_details(text)
    pri_res = predict_priority_details(text)
    return {
        "predicted_category": cat_res["predicted_category"],
        "raw_predicted_category": cat_res["raw_prediction"],
        "confidence": cat_res["confidence"],
        "category_low_confidence": cat_res["low_confidence"],
        "category_used_fallback": cat_res["used_fallback"],
        "predicted_priority": pri_res["predicted_priority"],
        "raw_predicted_priority": pri_res["raw_prediction"],
        "priority_confidence": pri_res["confidence"],
        "priority_low_confidence": pri_res["low_confidence"],
        "priority_used_fallback": pri_res["used_fallback"],
        "top_factors": pri_res["top_factors"],
    }


@router.post("/bulk-update")
def bulk_update(
    payload: BulkUpdateRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        count = crud.bulk_update_complaints(
            db, payload.complaint_ids, payload.new_status, payload.admin_remarks, current_admin
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"updated": count, "status": payload.new_status}


@router.post("/json", response_model=ComplaintResponse)
def submit_complaint_json(
    complaint: ComplaintCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    submitter = _resolve_submitter(current_user, complaint.admission_number, db)

    text = f"{complaint.title} {complaint.description}"
    predicted_category = predict_category_details(text)["predicted_category"]
    predicted_priority = predict_priority_details(text)["predicted_priority"]
    db_complaint = crud.create_complaint(
        db, complaint, submitter, predicted_category, predicted_priority=predicted_priority
    )
    return crud.serialize_complaint(db_complaint, viewer=current_user)


@router.delete("/clear-all")
def clear_all(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    crud.delete_all_complaints(db)
    return {"message": "All complaints deleted"}


@router.get("/", response_model=List[ComplaintResponse])
def get_complaints(
    skip: int = 0,
    limit: int = 200,
    status_filter: Optional[str] = Query(None, alias="status"),
    category_filter: Optional[str] = Query(None, alias="category"),
    priority_filter: Optional[str] = Query(None, alias="priority"),
    department_filter: Optional[str] = Query(None, alias="department"),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == "admin":
        rows = crud.get_complaints_filtered(
            db, status_filter, category_filter, priority_filter,
            department_filter, None, date_from, date_to, skip, limit,
        )
    elif current_user.role in AUTHORITY_ROLES:
        rows = crud.get_complaints_for_authority(db, current_user, skip, limit)
    elif current_user.role == "student":
        rows = crud.get_complaints_by_student(db, current_user.id, skip, limit)
    else:
        raise HTTPException(status_code=403, detail="Forbidden")

    dup_counts = (
        count_duplicate_suggestions_batch(db, rows, current_user, crud.can_access_complaint)
        if current_user.role != "student"
        else {}
    )
    result = []
    for c in rows:
        item = crud.serialize_complaint(c, viewer=current_user)
        if current_user.role != "student":
            item["potential_duplicate_count"] = dup_counts.get(c.complaint_id, 0)
        result.append(item)
    return result


@router.post("/", response_model=ComplaintResponse)
async def submit_complaint_multipart(
    title: str = Form(...),
    description: str = Form(...),
    student_name: Optional[str] = Form(None),
    student_email: Optional[str] = Form(None),
    admission_number: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    subcategory: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    is_anonymous: bool = Form(False),
    file: Optional[UploadFile] = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    submitter = _resolve_submitter(current_user, admission_number, db)

    file_path = None
    if file and file.filename:
        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"File type {ext} not allowed.")
        content = await file.read()
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(status_code=400, detail=f"File too large. Max {settings.MAX_FILE_SIZE_MB}MB.")
        unique_name = f"{uuid.uuid4()}{ext}"
        save_path = os.path.join(UPLOAD_DIR, unique_name)
        with open(save_path, "wb") as f_out:
            f_out.write(content)
        file_path = save_path

    text = f"{title} {description}"
    predicted_category = predict_category_details(text)["predicted_category"]
    predicted_priority = predict_priority_details(text)["predicted_priority"]
    complaint_data = ComplaintCreate(
        title=title,
        description=description,
        category=category or None,
        subcategory=subcategory,
        priority=priority,
        is_anonymous=is_anonymous,
    )
    db_complaint = crud.create_complaint(
        db,
        complaint_data,
        submitter,
        predicted_category,
        file_path=file_path,
        predicted_priority=predicted_priority,
    )
    return crud.serialize_complaint(db_complaint, viewer=current_user)


@router.get("/{complaint_id}", response_model=ComplaintResponse)
def get_single_complaint(
    complaint_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_access_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to access this complaint")
    return crud.serialize_complaint(complaint, viewer=current_user)


@router.put("/{complaint_id}", response_model=ComplaintResponse)
def update_complaint(
    complaint_id: str,
    update_data: ComplaintUpdate,
    request: Request,
    current_user: User = Depends(get_authority_or_admin),
    db: Session = Depends(get_db),
):
    c = crud.get_complaint_by_id(db, complaint_id)
    if not c:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_modify_complaint(current_user, c):
        raise HTTPException(status_code=403, detail="Not authorized to update this complaint")

    try:
        complaint = crud.update_complaint_status(db, complaint_id, update_data, current_user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return crud.serialize_complaint(complaint, viewer=current_user)


@router.patch("/{complaint_id}/edit", response_model=ComplaintResponse)
def edit_complaint(
    complaint_id: str,
    edit_data: ComplaintEdit,
    current_student: User = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    complaint = crud.edit_complaint(db, complaint_id, edit_data, current_student.id)
    if not complaint:
        raise HTTPException(status_code=400, detail="Cannot edit: not found, not yours, or not Pending/Assigned")
    return crud.serialize_complaint(complaint, viewer=current_student)


@router.post("/{complaint_id}/reopen", response_model=ComplaintResponse)
def reopen_complaint(
    complaint_id: str,
    payload: ComplaintReopen,
    current_student: User = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    complaint = crud.reopen_complaint(db, complaint_id, payload.reason, current_student)
    if not complaint:
        raise HTTPException(status_code=400, detail="Cannot reopen: complaint not found, not yours, or not Resolved")
    return crud.serialize_complaint(complaint, viewer=current_student)


@router.post("/{complaint_id}/rate", response_model=ComplaintResponse)
def rate_complaint(
    complaint_id: str,
    rating_data: ComplaintRating,
    current_student: User = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    complaint = crud.rate_complaint(db, complaint_id, rating_data, current_student.id)
    if not complaint:
        raise HTTPException(status_code=400, detail="Cannot rate: not resolved yet")
    return crud.serialize_complaint(complaint, viewer=current_student)


@router.get("/{complaint_id}/comments", response_model=List[CommentResponse])
def get_comments(
    complaint_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_access_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to view comments")

    include_internal = current_user.role in (*AUTHORITY_ROLES, "admin")
    rows = crud.get_comments(db, complaint_id, include_internal)
    return [crud.serialize_comment_entry(h, complaint, current_user) for h in rows]


@router.post("/{complaint_id}/comments", response_model=CommentResponse)
def add_comment(
    complaint_id: str,
    comment: CommentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_access_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to comment on this complaint")

    entry = crud.add_comment(db, complaint_id, comment, current_user)
    return crud.serialize_comment_entry(entry, complaint, current_user)


@router.get("/{complaint_id}/timeline")
def get_timeline(
    complaint_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_access_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to view timeline")

    include_internal = current_user.role in (*AUTHORITY_ROLES, "admin")
    timeline = crud.get_complaint_timeline(db, complaint_id, include_internal=include_internal)
    result = []
    for t in timeline:
        item = crud.serialize_timeline_entry(t, complaint, current_user)
        item["created_at"] = item["created_at"].isoformat() if item["created_at"] else None
        result.append(item)
    return result


@router.get("/{complaint_id}/duplicates", response_model=List[DuplicateSuggestion])
def get_duplicate_suggestions(
    complaint_id: str,
    threshold: Optional[float] = Query(None, ge=0.1, le=1.0),
    current_user: User = Depends(get_authority_or_admin),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_access_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to view duplicate suggestions")
    return find_duplicate_suggestions(
        db, complaint, threshold=threshold, viewer=current_user, can_access_fn=crud.can_access_complaint
    )


@router.post("/{complaint_id}/duplicates/reject")
def reject_duplicate_suggestion(
    complaint_id: str,
    payload: DuplicateRejectRequest,
    current_user: User = Depends(get_authority_or_admin),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_modify_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to review duplicates")
    candidate = crud.get_complaint_by_id(db, payload.candidate_complaint_id)
    if not candidate or not crud.can_access_complaint(current_user, candidate):
        raise HTTPException(status_code=404, detail="Candidate complaint not accessible")

    entry = crud.reject_duplicate_suggestion(db, complaint_id, payload.candidate_complaint_id, current_user)
    if not entry:
        raise HTTPException(status_code=400, detail="Could not reject duplicate suggestion")
    return {"message": "Duplicate suggestion rejected", "candidate_complaint_id": payload.candidate_complaint_id}


@router.post("/{complaint_id}/duplicates/merge", response_model=ComplaintResponse)
def merge_duplicate(
    complaint_id: str,
    payload: DuplicateMergeRequest,
    current_user: User = Depends(get_authority_or_admin),
    db: Session = Depends(get_db),
):
    complaint = crud.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if not crud.can_modify_complaint(current_user, complaint):
        raise HTTPException(status_code=403, detail="Not authorized to merge this complaint")

    primary = crud.get_complaint_by_id(db, payload.primary_complaint_id)
    if not primary or not crud.can_access_complaint(current_user, primary):
        raise HTTPException(status_code=403, detail="Not authorized to merge into target complaint")

    try:
        merged = crud.merge_duplicate_complaints(
            db, complaint_id, payload.primary_complaint_id, current_user, payload.remarks
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return crud.serialize_complaint(merged, viewer=current_user)
