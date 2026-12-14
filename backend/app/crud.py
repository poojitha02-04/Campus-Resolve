from collections import defaultdict
from datetime import datetime, timedelta, timezone
import random
from typing import List, Optional

from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session, joinedload

from app.auth import (
    generate_setup_token,
    get_password_hash,
    hash_setup_token,
)
from app.models import Complaint, ComplaintStatusHistory, Department, User
from app.nlp import predict_category_details, predict_priority_details
from app.schemas import (
    CommentCreate,
    ComplaintCreate,
    ComplaintEdit,
    ComplaintRating,
    ComplaintUpdate,
    DepartmentCreate,
    DepartmentUpdate,
    StaffCreate,
    StaffUpdate,
    StudentRegister,
)

# SLA (in days) per category
SLA_DAYS = {
    "Hostel": 2,
    "Infrastructure": 7,
    "Academics": 5,
    "Transport": 3,
    "Canteen": 2,
    "Other": 3,
    "Academic": 5,
    "Administration": 3,
    "Examination": 5,
    "Fees": 3,
    "IT Support": 1,
    "Library": 3,
    "Security": 1,
}

CATEGORY_DEPARTMENT_MAP = {
    "Hostel": "Hostel Management",
    "Infrastructure": "Maintenance Team",
    "Academics": "Academic Administration",
    "Transport": "Transport Management",
    "Canteen": "Canteen Management",
    "Other": "Administration Office",
    "Academic": "Academic Administration",
    "Administration": "Administration Office",
    "Examination": "Examination Cell",
    "Fees": "Accounts Department",
    "IT Support": "IT Team",
    "Library": "Library",
    "Security": "Security Office",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# ── Access Control Helpers ─────────────────────────────────────────────────────
def can_access_complaint(user: User, complaint: Complaint) -> bool:
    if user.role == "admin":
        return True
    if user.role == "student":
        return complaint.student_id == user.id
    if user.role == "principal":
        return (
            (complaint.escalation_level or 0) >= 2
            or complaint.assigned_authority_id == user.id
        )
    if user.role in ("authority", "hod"):
        return (
            complaint.assigned_authority_id == user.id
            or (user.department_id is not None and complaint.department_id == user.department_id)
        )
    return False


def can_modify_complaint(user: User, complaint: Complaint) -> bool:
    if user.role == "student":
        return False
    return can_access_complaint(user, complaint)


# ── Serializers (with anonymous privacy & internal-notes protection) ───────────
def serialize_staff(u: User) -> dict:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "department": u.department_rel.name if u.department_rel else None,
        "department_id": u.department_id,
        "phone": u.phone,
        "designation": u.designation,
        "is_active": u.is_active,
        "created_at": u.created_at,
    }


def serialize_timeline_entry(h: ComplaintStatusHistory, complaint: Complaint, viewer: Optional[User]) -> dict:
    author_name = h.performed_by_name or "System"
    if (
        complaint.is_anonymous
        and h.performed_by_role == "student"
        and viewer is not None
        and viewer.id != complaint.student_id
    ):
        author_name = "Anonymous Student"
    return {
        "id": h.id,
        "event": h.event,
        "status": h.status,
        "description": h.remarks,
        "remarks": h.remarks,
        "performed_by": author_name,
        "performed_by_role": h.performed_by_role,
        "escalation_level": h.escalation_level or 0,
        "created_at": h.created_at,
    }


def serialize_comment_entry(h: ComplaintStatusHistory, complaint: Complaint, viewer: Optional[User]) -> dict:
    author_name = h.performed_by_name or "User"
    if (
        complaint.is_anonymous
        and h.performed_by_role == "student"
        and viewer is not None
        and viewer.id != complaint.student_id
    ):
        author_name = "Anonymous Student"
    return {
        "id": h.id,
        "author_name": author_name,
        "author_role": h.performed_by_role or "user",
        "comment_text": h.remarks or "",
        "is_internal": h.event == "Internal Note",
        "created_at": h.created_at,
    }


def serialize_complaint(c: Complaint, viewer: Optional[User] = None, include_nested: bool = True) -> dict:
    student = c.student_rel
    is_owner = viewer is not None and viewer.id == c.student_id
    is_student_viewer = viewer is not None and viewer.role == "student"

    # Hide anonymous complainant identity from authorities, HODs, principals, and standard views
    if c.is_anonymous and not is_owner:
        student_name = "Anonymous Student"
        student_email = "anonymous@hidden.local"
        admission_number = "ANONYMOUS"
    else:
        student_name = student.name if student else "Unknown Student"
        student_email = student.email if student else ""
        admission_number = (student.admission_number or "") if student else ""

    include_internal = viewer is not None and viewer.role in ("authority", "hod", "principal", "admin")

    timeline = []
    comments = []
    if include_nested:
        for h in (c.history or []):
            if h.event in ("Internal Note", "Duplicate Rejected") and not include_internal:
                continue
            if h.event in ("Comment", "Internal Note"):
                comments.append(serialize_comment_entry(h, c, viewer))
            else:
                timeline.append(serialize_timeline_entry(h, c, viewer))

    merged_code = c.merged_into_rel.complaint_id if getattr(c, "merged_into_rel", None) else None

    return {
        "id": c.id,
        "complaint_id": c.complaint_id,
        "student_name": student_name,
        "student_email": student_email,
        "admission_number": admission_number,
        "is_anonymous": bool(c.is_anonymous),
        "title": c.title,
        "description": c.description,
        "category": c.category,
        "subcategory": c.subcategory,
        "predicted_category": c.predicted_category,
        "priority": c.priority,
        "predicted_priority": c.predicted_priority,
        "status": c.status,
        "admin_remarks": c.resolution_remarks,
        "resolution_remarks": c.resolution_remarks,
        "internal_notes": None if is_student_viewer else c.internal_notes,
        "reopen_reason": c.reopen_reason,
        "assigned_to": c.authority_rel.name if c.authority_rel else None,
        "assigned_staff_id": c.assigned_authority_id,
        "assigned_authority_id": c.assigned_authority_id,
        "assigned_department": c.department_rel.name if c.department_rel else None,
        "department_id": c.department_id,
        "file_path": c.file_path,
        "rating": c.rating,
        "rating_feedback": c.rating_feedback,
        "sla_deadline": c.deadline_at,
        "sla_breached": bool(c.sla_breached),
        "escalation_level": c.escalation_level or 0,
        "is_escalated": bool(c.is_escalated),
        "escalated_at": c.escalated_at,
        "merged_into_id": c.merged_into_id,
        "merged_into_complaint_id": merged_code,
        "created_at": c.created_at,
        "resolved_at": c.resolved_at,
        "timeline": timeline,
        "comments": comments,
    }


# ── Users: Student / Admin / Authority ────────────────────────────────────────
def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).options(joinedload(User.department_rel)).filter(User.id == user_id).first()


def get_student_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email, User.role == "student").first()


def get_student_by_admission(db: Session, admission_number: str) -> Optional[User]:
    return db.query(User).filter(User.admission_number == admission_number, User.role == "student").first()


def register_student(db: Session, student: StudentRegister) -> User:
    if db.query(User).filter(User.email == student.email).first():
        raise ValueError("An account with this email already exists")
    if db.query(User).filter(User.admission_number == student.admission_number).first():
        raise ValueError("An account with this admission number already exists")

    db_s = User(
        name=student.name.strip(),
        email=student.email.lower().strip(),
        admission_number=student.admission_number.strip(),
        hashed_password=get_password_hash(student.password),
        password_setup_required=False,
        role="student",
        phone=student.phone,
        semester=student.semester,
        is_active=True,
    )
    db.add(db_s)
    db.commit()
    db.refresh(db_s)
    return db_s


def issue_student_setup_token(db: Session, user_id: int, expires_hours: int = 24) -> Optional[tuple[User, str, datetime]]:
    user = db.query(User).filter(User.id == user_id, User.role == "student").first()
    if not user or not user.is_active:
        return None
    raw_token, token_hash, expires_at = generate_setup_token(expires_hours=expires_hours)
    user.setup_token_hash = token_hash
    user.setup_token_expires_at = expires_at
    db.commit()
    db.refresh(user)
    return user, raw_token, expires_at


def complete_student_password_setup(db: Session, raw_token: str, new_password: str) -> Optional[User]:
    token_hash = hash_setup_token(raw_token)
    user = (
        db.query(User)
        .filter(
            User.role == "student",
            User.setup_token_hash == token_hash,
            User.is_active == True,
        )
        .first()
    )
    if not user or not user.setup_token_expires_at:
        return None
    if _as_utc(user.setup_token_expires_at) <= utcnow():
        return None

    user.hashed_password = get_password_hash(new_password)
    user.password_setup_required = False
    user.setup_token_hash = None
    user.setup_token_expires_at = None
    db.commit()
    db.refresh(user)
    return user


def get_admin_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username, User.role == "admin").first()


def create_admin(db: Session, username: str, password: str, email: Optional[str] = None) -> User:
    db_a = User(
        name=username,
        username=username,
        email=email or f"{username}@university.edu",
        hashed_password=get_password_hash(password),
        password_setup_required=False,
        role="admin",
        designation="System Administrator",
        is_active=True,
    )
    db.add(db_a)
    db.commit()
    db.refresh(db_a)
    return db_a


def init_admin(db: Session, username: str, password: str):
    existing = db.query(User).filter(User.role == "admin").first()
    if not existing:
        create_admin(db, username, password)


# ── Departments ───────────────────────────────────────────────────────────────
def get_all_departments(db: Session) -> List[Department]:
    return db.query(Department).order_by(Department.name).all()


def get_department_by_id(db: Session, dept_id: int) -> Optional[Department]:
    return db.query(Department).filter(Department.id == dept_id).first()


def get_department_by_name(db: Session, name: str) -> Optional[Department]:
    return db.query(Department).filter(Department.name == name).first()


def get_department_by_category(db: Session, category: str) -> Optional[Department]:
    dept = db.query(Department).filter(Department.handles_category == category, Department.is_active == True).first()
    if dept:
        return dept
    mapped_name = CATEGORY_DEPARTMENT_MAP.get(category)
    if mapped_name:
        dept = db.query(Department).filter(Department.name == mapped_name, Department.is_active == True).first()
        if dept:
            return dept
    if category == "Canteen":
        return db.query(Department).filter(Department.name == "Administration Office", Department.is_active == True).first()
    return None


def create_department(db: Session, dept: DepartmentCreate) -> Department:
    db_d = Department(**dept.model_dump())
    db.add(db_d)
    db.commit()
    db.refresh(db_d)
    return db_d


def update_department(db: Session, dept_id: int, data: DepartmentUpdate) -> Optional[Department]:
    d = get_department_by_id(db, dept_id)
    if not d:
        return None
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(d, field, value)
    db.commit()
    db.refresh(d)
    return d


def init_departments(db: Session):
    if db.query(Department).count() > 0:
        return
    defaults = [
        {"name": "Academic Administration", "code": "ACAD", "handles_category": "Academic", "deadline_hours": 120},
        {"name": "Administration Office",   "code": "ADMIN", "handles_category": "Administration", "deadline_hours": 72},
        {"name": "Examination Cell",        "code": "EXAM",  "handles_category": "Examination", "deadline_hours": 120},
        {"name": "Accounts Department",     "code": "ACCT",  "handles_category": "Fees", "deadline_hours": 72},
        {"name": "Hostel Management",       "code": "HSTL",  "handles_category": "Hostel", "deadline_hours": 48},
        {"name": "IT Team",                 "code": "IT",    "handles_category": "IT Support", "deadline_hours": 24},
        {"name": "Maintenance Team",        "code": "MAINT", "handles_category": "Infrastructure", "deadline_hours": 168},
        {"name": "Library",                 "code": "LIB",   "handles_category": "Library", "deadline_hours": 72},
        {"name": "Security Office",         "code": "SEC",   "handles_category": "Security", "deadline_hours": 24},
        {"name": "Transport Management",    "code": "TRANS", "handles_category": "Transport", "deadline_hours": 72},
    ]
    for d in defaults:
        db.add(Department(**d))
    db.commit()


# ── Authority / Staff ─────────────────────────────────────────────────────────
def get_staff_by_email(db: Session, email: str) -> Optional[User]:
    return (
        db.query(User)
        .options(joinedload(User.department_rel))
        .filter(User.email == email, User.role.in_(["authority", "hod", "principal"]))
        .first()
    )


def get_staff_by_id(db: Session, staff_id: int) -> Optional[User]:
    return (
        db.query(User)
        .options(joinedload(User.department_rel))
        .filter(User.id == staff_id, User.role.in_(["authority", "hod", "principal"]))
        .first()
    )


def get_all_staff(db: Session, active_only: bool = True) -> List[User]:
    q = (
        db.query(User)
        .options(joinedload(User.department_rel))
        .filter(User.role.in_(["authority", "hod", "principal"]))
    )
    if active_only:
        q = q.filter(User.is_active == True)
    return q.order_by(User.name).all()


def get_staff_by_department_id(db: Session, dept_id: int) -> List[User]:
    return (
        db.query(User)
        .options(joinedload(User.department_rel))
        .filter(
            User.department_id == dept_id,
            User.role.in_(["authority", "hod"]),
            User.is_active == True,
        )
        .all()
    )


def get_staff_by_department(db: Session, department_name: str) -> List[User]:
    dept = get_department_by_name(db, department_name)
    if not dept:
        return []
    return get_staff_by_department_id(db, dept.id)


def create_staff(db: Session, staff: StaffCreate) -> User:
    if db.query(User).filter(User.email == staff.email).first():
        raise ValueError("User with this email already exists")

    dept_id = staff.department_id
    if not dept_id and staff.department:
        dept = get_department_by_name(db, staff.department)
        if not dept:
            raise ValueError(f"Department '{staff.department}' not found")
        dept_id = dept.id

    normalized_role = "authority" if staff.role in (None, "staff") else staff.role
    if normalized_role in ("authority", "hod") and not dept_id:
        raise ValueError("Department is required for authority and HOD accounts")

    db_s = User(
        name=staff.name.strip(),
        email=staff.email.lower().strip(),
        hashed_password=get_password_hash(staff.password),
        password_setup_required=False,
        role=normalized_role,
        department_id=dept_id,
        phone=staff.phone,
        designation=staff.designation,
        is_active=True,
    )
    db.add(db_s)
    db.commit()
    db.refresh(db_s)
    return get_staff_by_id(db, db_s.id)


def update_staff(db: Session, staff_id: int, data: StaffUpdate) -> Optional[User]:
    s = get_staff_by_id(db, staff_id)
    if not s:
        return None
    updates = data.model_dump(exclude_none=True)
    if "department" in updates:
        dept_name = updates.pop("department")
        dept = get_department_by_name(db, dept_name)
        if dept:
            s.department_id = dept.id
    if "role" in updates and updates["role"] == "staff":
        updates["role"] = "authority"
    for field, value in updates.items():
        setattr(s, field, value)
    db.commit()
    return get_staff_by_id(db, staff_id)


# ── Complaint Helpers ─────────────────────────────────────────────────────────
def generate_complaint_id() -> str:
    return f"GE-{datetime.now().strftime('%Y%m%d%H%M%S')}-{random.randint(100, 999)}"


def predict_priority(title: str, description: str) -> str:
    text = f"{title or ''} {description or ''}".strip()
    return predict_priority_details(text)["predicted_priority"]


def get_sla_deadline(category: str, dept: Optional[Department] = None) -> datetime:
    if dept and dept.deadline_hours:
        return utcnow() + timedelta(hours=dept.deadline_hours)
    days = SLA_DAYS.get(category, 3)
    return utcnow() + timedelta(days=days)


def detect_duplicates(db: Session, title: str, description: str, student_id: int) -> List[str]:
    words = set(title.lower().split())
    stop_words = {"the", "a", "an", "is", "in", "on", "at", "my", "i", "not", "and", "or", "of"}
    key_words = words - stop_words
    if len(key_words) < 2:
        return []

    recent_complaints = (
        db.query(Complaint)
        .filter(
            Complaint.student_id == student_id,
            Complaint.status.in_(["Pending", "Assigned", "In Progress"]),
        )
        .order_by(desc(Complaint.created_at))
        .limit(20)
        .all()
    )

    duplicates = []
    for c in recent_complaints:
        existing_words = set(c.title.lower().split()) - stop_words
        overlap = key_words & existing_words
        if len(overlap) >= max(2, len(key_words) // 2):
            duplicates.append(c.complaint_id)
    return duplicates


# ── Complaint CRUD ────────────────────────────────────────────────────────────
def create_complaint(
    db: Session,
    complaint: ComplaintCreate,
    student: User,
    predicted_category: Optional[str] = None,
    file_path: Optional[str] = None,
    predicted_priority: Optional[str] = None,
) -> Complaint:
    text = f"{complaint.title} {complaint.description}".strip()
    ml_cat = predicted_category or predict_category_details(text)["predicted_category"]
    ml_pri = predicted_priority or predict_priority_details(text)["predicted_priority"]

    final_category = (complaint.category or "").strip() or ml_cat
    priority = (complaint.priority or "").strip() or ml_pri

    dept = get_department_by_category(db, final_category)
    dept_id = dept.id if dept else None
    deadline_at = get_sla_deadline(final_category, dept)

    dept_staff = get_staff_by_department_id(db, dept_id) if dept_id else []
    assigned_auth = dept_staff[0] if dept_staff else None
    status = "Assigned" if assigned_auth else "Pending"

    db_c = Complaint(
        complaint_id=generate_complaint_id(),
        student_id=student.id,
        is_anonymous=bool(complaint.is_anonymous),
        title=complaint.title.strip(),
        description=complaint.description.strip(),
        category=final_category,
        subcategory=complaint.subcategory,
        predicted_category=ml_cat,
        priority=priority,
        predicted_priority=ml_pri,
        status=status,
        department_id=dept_id,
        assigned_authority_id=assigned_auth.id if assigned_auth else None,
        file_path=file_path,
        deadline_at=deadline_at,
    )
    db.add(db_c)
    db.flush()

    event_name = "Assigned" if assigned_auth else "Submitted"
    actor_display = "Anonymous Student" if db_c.is_anonymous else student.name
    desc_text = f"Complaint submitted by {actor_display}."
    if assigned_auth and dept:
        desc_text += f" Auto-assigned to {assigned_auth.name} ({dept.name})."
    add_history_entry(
        db=db,
        complaint_db_id=db_c.id,
        event=event_name,
        status=status,
        remarks=desc_text,
        changed_by_id=None,
        performed_by_name="System",
        performed_by_role="system",
    )

    db.commit()
    return get_complaint_by_id(db, db_c.complaint_id)


def _complaint_query(db: Session):
    return db.query(Complaint).options(
        joinedload(Complaint.student_rel),
        joinedload(Complaint.authority_rel),
        joinedload(Complaint.department_rel),
        joinedload(Complaint.history),
    )


def get_complaint_by_id(db: Session, complaint_id: str) -> Optional[Complaint]:
    return _complaint_query(db).filter(Complaint.complaint_id == complaint_id).first()


def get_complaints_by_student(db: Session, student_id: int, skip: int = 0, limit: int = 200) -> List[Complaint]:
    return (
        _complaint_query(db)
        .filter(Complaint.student_id == student_id)
        .order_by(desc(Complaint.created_at))
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_complaints_for_authority(db: Session, user: User, skip: int = 0, limit: int = 200) -> List[Complaint]:
    q = _complaint_query(db)
    if user.role == "principal":
        q = q.filter(
            or_(
                Complaint.escalation_level >= 2,
                Complaint.assigned_authority_id == user.id,
            )
        )
    else:
        conditions = [Complaint.assigned_authority_id == user.id]
        if user.department_id is not None:
            conditions.append(Complaint.department_id == user.department_id)
        q = q.filter(or_(*conditions))
    return q.order_by(desc(Complaint.created_at)).offset(skip).limit(limit).all()


def get_complaints_filtered(
    db: Session,
    status: Optional[str] = None,
    category: Optional[str] = None,
    priority: Optional[str] = None,
    department: Optional[str] = None,
    staff_id: Optional[int] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    skip: int = 0,
    limit: int = 200,
) -> List[Complaint]:
    q = _complaint_query(db)
    if status:
        q = q.filter(Complaint.status == status)
    if category:
        q = q.filter(Complaint.category == category)
    if priority:
        q = q.filter(Complaint.priority == priority)
    if department:
        dept = get_department_by_name(db, department)
        if dept:
            q = q.filter(Complaint.department_id == dept.id)
    if staff_id:
        q = q.filter(Complaint.assigned_authority_id == staff_id)
    if date_from:
        q = q.filter(Complaint.created_at >= date_from)
    if date_to:
        q = q.filter(Complaint.created_at <= date_to)
    return q.order_by(desc(Complaint.created_at)).offset(skip).limit(limit).all()


def update_complaint_status(
    db: Session,
    complaint_id: str,
    update_data: ComplaintUpdate,
    actor: User,
) -> Optional[Complaint]:
    c = get_complaint_by_id(db, complaint_id)
    if not c:
        return None

    remarks = update_data.resolution_remarks if update_data.resolution_remarks is not None else update_data.admin_remarks
    if update_data.status == "Resolved":
        effective_remarks = remarks if remarks is not None else c.resolution_remarks
        if not effective_remarks or not effective_remarks.strip():
            raise ValueError("Resolution remarks are required before resolving a complaint")

    old_status = c.status
    c.status = update_data.status

    if remarks is not None:
        c.resolution_remarks = remarks.strip()
    if update_data.internal_notes is not None:
        c.internal_notes = update_data.internal_notes
    if update_data.priority is not None:
        c.priority = update_data.priority

    target_auth_id = update_data.assigned_authority_id or update_data.assigned_staff_id
    if target_auth_id is not None:
        auth_user = get_staff_by_id(db, target_auth_id)
        if not auth_user:
            raise ValueError("Assigned authority user not found")
        if actor.role == "hod" and auth_user.department_id != actor.department_id:
            raise ValueError("HOD can only assign complaints to authorities in their own department")
        c.assigned_authority_id = auth_user.id
        if auth_user.department_id:
            c.department_id = auth_user.department_id

    if update_data.department_id is not None:
        dept = get_department_by_id(db, update_data.department_id)
        if not dept:
            raise ValueError("Department not found")
        c.department_id = dept.id
    elif update_data.assigned_department is not None:
        dept = get_department_by_name(db, update_data.assigned_department)
        if not dept:
            raise ValueError(f"Department '{update_data.assigned_department}' not found")
        c.department_id = dept.id

    now = utcnow()
    if update_data.status == "Escalated":
        c.is_escalated = True
        if (c.escalation_level or 0) < 2:
            c.escalation_level = 2
        if not c.escalated_at:
            c.escalated_at = now
        c.resolved_at = None
    elif update_data.status in ("Resolved", "Closed"):
        if not c.resolved_at:
            c.resolved_at = now
    else:
        c.resolved_at = None

    if c.deadline_at and now > _as_utc(c.deadline_at) and update_data.status not in ("Resolved", "Closed"):
        c.sla_breached = True

    desc_text = f"Status changed from {old_status} to {update_data.status}."
    if update_data.status == "Escalated":
        desc_text += f" Escalation level set to {c.escalation_level}."
    if remarks:
        desc_text += f" Remarks: {remarks}"
    add_history_entry(
        db=db,
        complaint_db_id=c.id,
        event=update_data.status,
        status=update_data.status,
        escalation_level=c.escalation_level or 0,
        remarks=desc_text,
        changed_by_id=actor.id,
        performed_by_name=actor.name,
        performed_by_role=actor.role,
    )

    db.commit()
    return get_complaint_by_id(db, complaint_id)


def edit_complaint(
    db: Session,
    complaint_id: str,
    edit_data: ComplaintEdit,
    student_id: int,
) -> Optional[Complaint]:
    c = get_complaint_by_id(db, complaint_id)
    if not c or c.student_id != student_id or c.status not in ("Pending", "Assigned"):
        return None
    if edit_data.title:
        c.title = edit_data.title.strip()
    if edit_data.description:
        c.description = edit_data.description.strip()
    db.commit()
    return get_complaint_by_id(db, complaint_id)


def reopen_complaint(
    db: Session,
    complaint_id: str,
    reason: str,
    student: User,
) -> Optional[Complaint]:
    c = get_complaint_by_id(db, complaint_id)
    if not c or c.student_id != student.id or c.status != "Resolved":
        return None
    c.status = "Pending"
    c.reopen_reason = reason.strip()
    c.resolved_at = None

    actor_display = "Anonymous Student" if c.is_anonymous else student.name
    add_history_entry(
        db=db,
        complaint_db_id=c.id,
        event="Reopened",
        status="Pending",
        escalation_level=c.escalation_level or 0,
        remarks=f"Complaint reopened by {actor_display}. Reason: {c.reopen_reason}",
        changed_by_id=student.id,
        performed_by_name=actor_display,
        performed_by_role="student",
    )
    db.commit()
    return get_complaint_by_id(db, complaint_id)


def rate_complaint(
    db: Session,
    complaint_id: str,
    rating_data: ComplaintRating,
    student_id: int,
) -> Optional[Complaint]:
    c = get_complaint_by_id(db, complaint_id)
    if not c or c.student_id != student_id or c.status not in ("Resolved", "Closed"):
        return None
    c.rating = rating_data.rating
    if rating_data.rating_feedback:
        c.rating_feedback = rating_data.rating_feedback
    db.commit()
    return get_complaint_by_id(db, complaint_id)


def bulk_update_complaints(
    db: Session,
    complaint_ids: List[str],
    status: str,
    admin_remarks: Optional[str],
    actor: User,
) -> int:
    if status == "Resolved" and (not admin_remarks or not admin_remarks.strip()):
        raise ValueError("Resolution remarks are required when bulk resolving complaints")
    count = 0
    now = utcnow()
    for cid in complaint_ids:
        c = get_complaint_by_id(db, cid)
        if c:
            old = c.status
            c.status = status
            if admin_remarks:
                c.resolution_remarks = admin_remarks
            if status in ("Resolved", "Closed") and not c.resolved_at:
                c.resolved_at = now
            elif status not in ("Resolved", "Closed"):
                c.resolved_at = None
            add_history_entry(
                db=db,
                complaint_db_id=c.id,
                event=status,
                status=status,
                escalation_level=c.escalation_level or 0,
                remarks=f"Bulk update: {old} → {status}",
                changed_by_id=actor.id,
                performed_by_name=actor.name,
                performed_by_role=actor.role,
            )
            count += 1
    db.commit()
    return count


def delete_all_complaints(db: Session):
    db.query(ComplaintStatusHistory).delete()
    db.query(Complaint).delete()
    db.commit()


# ── History & Comments ────────────────────────────────────────────────────────
def add_history_entry(
    db: Session,
    complaint_db_id: int,
    event: str,
    status: Optional[str] = None,
    escalation_level: int = 0,
    remarks: Optional[str] = None,
    changed_by_id: Optional[int] = None,
    performed_by_name: Optional[str] = "System",
    performed_by_role: Optional[str] = "system",
):
    entry = ComplaintStatusHistory(
        complaint_id=complaint_db_id,
        event=event,
        status=status,
        escalation_level=escalation_level,
        remarks=remarks,
        changed_by_id=changed_by_id,
        performed_by_name=performed_by_name,
        performed_by_role=performed_by_role,
    )
    db.add(entry)


def get_complaint_timeline(
    db: Session, complaint_id: str, include_internal: bool = False
) -> List[ComplaintStatusHistory]:
    c = db.query(Complaint).filter(Complaint.complaint_id == complaint_id).first()
    if not c:
        return []
    excluded = ["Comment", "Internal Note"]
    if not include_internal:
        excluded.append("Duplicate Rejected")
    q = db.query(ComplaintStatusHistory).filter(
        ComplaintStatusHistory.complaint_id == c.id,
        ~ComplaintStatusHistory.event.in_(excluded),
    )
    return q.order_by(ComplaintStatusHistory.created_at).all()


def reject_duplicate_suggestion(
    db: Session,
    complaint_id: str,
    candidate_complaint_id: str,
    actor: User,
) -> Optional[ComplaintStatusHistory]:
    c = get_complaint_by_id(db, complaint_id)
    cand = get_complaint_by_id(db, candidate_complaint_id)
    if not c or not cand or c.id == cand.id:
        return None
    entry = ComplaintStatusHistory(
        complaint_id=c.id,
        event="Duplicate Rejected",
        status=c.status,
        escalation_level=c.escalation_level or 0,
        remarks=f"Rejected duplicate suggestion: {cand.complaint_id}",
        changed_by_id=actor.id,
        performed_by_name=actor.name,
        performed_by_role=actor.role,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def merge_duplicate_complaints(
    db: Session,
    duplicate_complaint_id: str,
    primary_complaint_id: str,
    actor: User,
    remarks: Optional[str] = None,
) -> Complaint:
    dup = get_complaint_by_id(db, duplicate_complaint_id)
    primary = get_complaint_by_id(db, primary_complaint_id)
    if not dup or not primary:
        raise ValueError("Complaint or primary complaint not found")
    if dup.id == primary.id:
        raise ValueError("Cannot merge a complaint into itself")
    if dup.merged_into_id is not None:
        raise ValueError("This complaint has already been merged")
    if primary.merged_into_id is not None:
        raise ValueError("Target primary complaint is itself merged; select the root complaint")

    now = utcnow()
    note_suffix = f" ({remarks.strip()})" if remarks and remarks.strip() else ""
    dup.merged_into_id = primary.id
    dup.status = "Closed"
    if not dup.resolved_at:
        dup.resolved_at = now
    dup.resolution_remarks = f"Merged as duplicate into {primary.complaint_id}.{note_suffix}"

    add_history_entry(
        db=db,
        complaint_db_id=dup.id,
        event="Duplicate Merged",
        status="Closed",
        escalation_level=dup.escalation_level or 0,
        remarks=f"Merged into primary complaint {primary.complaint_id}.{note_suffix}",
        changed_by_id=actor.id,
        performed_by_name=actor.name,
        performed_by_role=actor.role,
    )
    add_history_entry(
        db=db,
        complaint_db_id=primary.id,
        event="Duplicate Linked",
        status=primary.status,
        escalation_level=primary.escalation_level or 0,
        remarks=f"Duplicate complaint {dup.complaint_id} merged into this complaint.{note_suffix}",
        changed_by_id=actor.id,
        performed_by_name=actor.name,
        performed_by_role=actor.role,
    )
    db.commit()
    return get_complaint_by_id(db, dup.complaint_id)


def add_comment(
    db: Session,
    complaint_id: str,
    comment: CommentCreate,
    actor: User,
) -> Optional[ComplaintStatusHistory]:
    c = db.query(Complaint).filter(Complaint.complaint_id == complaint_id).first()
    if not c:
        return None
    is_internal = comment.is_internal and actor.role in ("authority", "hod", "principal", "admin")
    event_type = "Internal Note" if is_internal else "Comment"
    display_name = "Anonymous Student" if (c.is_anonymous and actor.role == "student") else actor.name
    entry = ComplaintStatusHistory(
        complaint_id=c.id,
        event=event_type,
        status=c.status,
        escalation_level=c.escalation_level or 0,
        remarks=comment.comment_text.strip(),
        changed_by_id=actor.id,
        performed_by_name=display_name,
        performed_by_role=actor.role,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_comments(
    db: Session, complaint_id: str, include_internal: bool = False
) -> List[ComplaintStatusHistory]:
    c = db.query(Complaint).filter(Complaint.complaint_id == complaint_id).first()
    if not c:
        return []
    allowed_events = ["Comment", "Internal Note"] if include_internal else ["Comment"]
    return (
        db.query(ComplaintStatusHistory)
        .filter(
            ComplaintStatusHistory.complaint_id == c.id,
            ComplaintStatusHistory.event.in_(allowed_events),
        )
        .order_by(ComplaintStatusHistory.created_at)
        .all()
    )


# ── Stats & Analytics ─────────────────────────────────────────────────────────
def get_complaint_statistics(db: Session) -> dict:
    total = db.query(Complaint).count()
    pending = db.query(Complaint).filter(Complaint.status == "Pending").count()
    assigned = db.query(Complaint).filter(Complaint.status == "Assigned").count()
    in_progress = db.query(Complaint).filter(Complaint.status == "In Progress").count()
    resolved = db.query(Complaint).filter(Complaint.status == "Resolved").count()
    escalated = db.query(Complaint).filter(Complaint.status == "Escalated").count()
    closed = db.query(Complaint).filter(Complaint.status == "Closed").count()
    cat_stats = db.query(Complaint.category, func.count(Complaint.id)).group_by(Complaint.category).all()
    pri_stats = db.query(Complaint.priority, func.count(Complaint.id)).group_by(Complaint.priority).all()
    return {
        "total": total,
        "pending": pending + assigned,
        "in_progress": in_progress,
        "resolved": resolved,
        "escalated": escalated,
        "closed": closed,
        "by_category": {c: n for c, n in cat_stats},
        "by_priority": {p: n for p, n in pri_stats},
    }


def get_analytics(db: Session) -> dict:
    total = db.query(Complaint).count()
    resolved = db.query(Complaint).filter(Complaint.status.in_(["Resolved", "Closed"])).count()
    escalated = db.query(Complaint).filter(Complaint.status == "Escalated").count()

    cat_data = db.query(Complaint.category, func.count(Complaint.id)).group_by(Complaint.category).all()
    pri_data = db.query(Complaint.priority, func.count(Complaint.id)).group_by(Complaint.priority).all()
    sts_data = db.query(Complaint.status, func.count(Complaint.id)).group_by(Complaint.status).all()

    monthly = (
        db.query(
            func.strftime("%Y-%m", Complaint.created_at).label("month"),
            func.count(Complaint.id).label("count"),
        )
        .group_by("month")
        .order_by("month")
        .all()
    )

    all_dept_complaints = (
        db.query(Department.name, Complaint.status, func.count(Complaint.id))
        .outerjoin(Department, Complaint.department_id == Department.id)
        .group_by(Department.name, Complaint.status)
        .all()
    )
    dept_agg = defaultdict(lambda: {"total": 0, "resolved": 0, "escalated": 0})
    for dept_name, status, cnt in all_dept_complaints:
        dept = dept_name or "Unassigned"
        dept_agg[dept]["total"] += cnt
        if status in ("Resolved", "Closed"):
            dept_agg[dept]["resolved"] += cnt
        if status == "Escalated":
            dept_agg[dept]["escalated"] += cnt
    dept_data = [(k, v["total"], v["resolved"], v["escalated"]) for k, v in dept_agg.items()]

    resolved_list = (
        db.query(Complaint)
        .filter(Complaint.status.in_(["Resolved", "Closed"]), Complaint.resolved_at != None)
        .all()
    )
    avg_days = 0.0
    if resolved_list:
        days = [
            (_as_utc(c.resolved_at) - _as_utc(c.created_at)).days
            for c in resolved_list
            if c.resolved_at and c.created_at and _as_utc(c.resolved_at) > _as_utc(c.created_at)
        ]
        avg_days = round(sum(days) / len(days), 1) if days else 0.0

    sla_breached = db.query(Complaint).filter(Complaint.sla_breached == True).count()
    ratings = db.query(func.avg(Complaint.rating)).filter(Complaint.rating != None).scalar()
    avg_rating = round(float(ratings), 2) if ratings else 0

    staff_all = (
        db.query(User.name, Complaint.status)
        .join(User, Complaint.assigned_authority_id == User.id)
        .all()
    )
    sp = defaultdict(lambda: {"total": 0, "resolved": 0})
    for staff_name, status in staff_all:
        sp[staff_name]["total"] += 1
        if status in ("Resolved", "Closed"):
            sp[staff_name]["resolved"] += 1
    staff_perf = [(k, v["total"], v["resolved"]) for k, v in sorted(sp.items(), key=lambda x: -x[1]["total"])[:10]]

    return {
        "total": total,
        "resolved": resolved,
        "escalated": escalated,
        "sla_breached": sla_breached,
        "resolution_rate": round(resolved / total * 100, 1) if total else 0,
        "avg_resolution_days": avg_days,
        "avg_rating": avg_rating,
        "by_category": [{"category": c, "count": n} for c, n in cat_data],
        "by_priority": [{"priority": p, "count": n} for p, n in pri_data],
        "by_status": [{"status": s, "count": n} for s, n in sts_data],
        "monthly_trend": [{"month": m, "count": c} for m, c in monthly][-6:],
        "department_performance": [
            {
                "department": d or "Unassigned",
                "total": t,
                "resolved": int(r or 0),
                "escalated": int(e or 0),
                "resolution_rate": round(int(r or 0) / t * 100, 1) if t else 0,
            }
            for d, t, r, e in dept_data
        ],
        "staff_performance": [
            {"staff": s, "total": t, "resolved": int(r or 0)} for s, t, r in staff_perf
        ],
    }


def escalate_complaint(db: Session, complaint_id: str, level: int, performed_by: str = "System"):
    c = get_complaint_by_id(db, complaint_id)
    if not c:
        return
    c.escalation_level = level
    c.is_escalated = True
    c.status = "Escalated"
    c.escalated_at = utcnow()
    c.sla_breached = True
    level_labels = {
        1: "Escalated to Department Head (HOD)",
        2: "Escalated to Principal",
        3: "Escalated to Admin",
        4: "Escalated to Principal",
    }
    desc_text = level_labels.get(level, f"Escalated to level {level}")
    add_history_entry(
        db=db,
        complaint_db_id=c.id,
        event="Escalated",
        status="Escalated",
        escalation_level=level,
        remarks=desc_text,
        changed_by_id=None,
        performed_by_name=performed_by,
        performed_by_role="system",
    )
    db.commit()
