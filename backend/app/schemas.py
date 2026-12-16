from datetime import datetime
import re
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


def validate_password_strength(password: str) -> str:
    """Enforce at least 8 characters with both letters and digits."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("Password must contain at least one letter")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit")
    return password


# Student Auth
class StudentRegister(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    admission_number: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=8, max_length=128)
    phone: Optional[str] = None
    semester: Optional[int] = Field(None, ge=1, le=12)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class UnifiedLogin(BaseModel):
    identifier: Optional[str] = None
    email: Optional[str] = None
    admission_number: Optional[str] = None
    username: Optional[str] = None
    password: str = Field(..., min_length=1, max_length=128)


class StudentLogin(BaseModel):
    email: Optional[str] = None
    admission_number: Optional[str] = None
    identifier: Optional[str] = None
    password: str = Field(..., min_length=1, max_length=128)


class StudentPasswordSetup(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class SetupTokenIssueRequest(BaseModel):
    expires_hours: int = Field(24, ge=1, le=72)


class SetupTokenIssueResponse(BaseModel):
    user_id: int
    email: str
    admission_number: Optional[str]
    setup_token: str
    expires_at: datetime


# Admin Auth
class AdminLogin(BaseModel):
    username: str = Field(..., min_length=3)
    password: str = Field(..., min_length=4)


# Department
class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    code: str = Field(..., min_length=2, max_length=20)
    handles_category: str = Field(..., min_length=2, max_length=50)
    head_name: Optional[str] = None
    head_email: Optional[str] = None
    deadline_hours: int = Field(72, ge=1, le=720)


class DepartmentUpdate(BaseModel):
    head_name: Optional[str] = None
    head_email: Optional[str] = None
    handles_category: Optional[str] = None
    deadline_hours: Optional[int] = Field(None, ge=1, le=720)
    is_active: Optional[bool] = None


class DepartmentResponse(BaseModel):
    id: int
    name: str
    code: str
    handles_category: Optional[str]
    head_name: Optional[str]
    head_email: Optional[str]
    deadline_hours: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# Authority / Staff
class StaffCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    department: Optional[str] = None
    department_id: Optional[int] = None
    phone: Optional[str] = None
    designation: Optional[str] = None
    role: Optional[str] = Field("authority", pattern="^(staff|authority|hod|principal)$")

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class StaffLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=4)


class StaffUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    designation: Optional[str] = None
    is_active: Optional[bool] = None
    department: Optional[str] = None
    department_id: Optional[int] = None
    role: Optional[str] = Field(None, pattern="^(staff|authority|hod|principal)$")


class StaffResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    department: Optional[str] = None
    department_id: Optional[int] = None
    phone: Optional[str] = None
    designation: Optional[str] = None
    is_active: bool
    created_at: datetime


class UserSummaryResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    admission_number: Optional[str] = None
    department_id: Optional[int] = None
    department: Optional[str] = None
    password_setup_required: bool = False
    is_active: bool
    created_at: datetime


class UserStatusUpdate(BaseModel):
    is_active: bool


# Complaint
class ComplaintCreate(BaseModel):
    student_name: Optional[str] = Field(None, min_length=2, max_length=100)
    student_email: Optional[EmailStr] = None
    admission_number: Optional[str] = Field(None, min_length=3, max_length=50)
    title: str = Field(..., min_length=5, max_length=200)
    description: str = Field(..., min_length=10)
    category: Optional[str] = None
    subcategory: Optional[str] = None
    priority: Optional[str] = None
    is_anonymous: bool = False


class ComplaintUpdate(BaseModel):
    """Authority/Admin update"""
    status: str = Field(..., pattern="^(Pending|Assigned|In Progress|Escalated|Resolved|Closed)$")
    admin_remarks: Optional[str] = None
    resolution_remarks: Optional[str] = None
    internal_notes: Optional[str] = None
    priority: Optional[str] = Field(None, pattern="^(Low|Medium|High|Critical)$")
    assigned_to: Optional[str] = None
    assigned_staff_id: Optional[int] = None
    assigned_authority_id: Optional[int] = None
    assigned_department: Optional[str] = None
    department_id: Optional[int] = None


class ComplaintEdit(BaseModel):
    """Student edit — only while Pending or Assigned"""
    title: Optional[str] = Field(None, min_length=5, max_length=200)
    description: Optional[str] = Field(None, min_length=10)


class ComplaintReopen(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class DuplicateSuggestion(BaseModel):
    complaint_id: str
    title: str
    category: str
    status: str
    similarity_score: float
    student_name: str
    admission_number: str
    created_at: datetime


class DuplicateRejectRequest(BaseModel):
    candidate_complaint_id: str = Field(..., min_length=3, max_length=50)


class DuplicateMergeRequest(BaseModel):
    primary_complaint_id: str = Field(..., min_length=3, max_length=50)
    remarks: Optional[str] = Field(None, max_length=500)


class ComplaintRating(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    rating_feedback: Optional[str] = None


class TimelineEntry(BaseModel):
    id: int
    event: str
    status: Optional[str] = None
    description: Optional[str] = None
    remarks: Optional[str] = None
    performed_by: Optional[str] = None
    performed_by_role: Optional[str] = None
    escalation_level: int = 0
    created_at: datetime


class CommentCreate(BaseModel):
    comment_text: str = Field(..., min_length=2)
    is_internal: bool = False


class CommentResponse(BaseModel):
    id: int
    author_name: str
    author_role: str
    comment_text: str
    is_internal: bool
    created_at: datetime


class ComplaintResponse(BaseModel):
    id: int
    complaint_id: str
    student_name: str
    student_email: str
    admission_number: str
    is_anonymous: bool = False
    title: str
    description: str
    category: str
    subcategory: Optional[str] = None
    predicted_category: Optional[str] = None
    priority: str
    predicted_priority: Optional[str] = None
    status: str
    admin_remarks: Optional[str] = None
    resolution_remarks: Optional[str] = None
    internal_notes: Optional[str] = None
    reopen_reason: Optional[str] = None
    is_reopened: bool = False
    reopen_count: int = 0
    reopened_at: Optional[datetime] = None
    assigned_to: Optional[str] = None
    assigned_staff_id: Optional[int] = None
    assigned_authority_id: Optional[int] = None
    assigned_department: Optional[str] = None
    department_id: Optional[int] = None
    file_path: Optional[str] = None
    rating: Optional[int] = None
    rating_feedback: Optional[str] = None
    sla_deadline: Optional[datetime] = None
    sla_breached: bool = False
    escalation_level: int = 0
    is_escalated: bool = False
    escalated_at: Optional[datetime] = None
    merged_into_id: Optional[int] = None
    merged_into_complaint_id: Optional[str] = None
    potential_duplicate_count: Optional[int] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    resolution_time_seconds: Optional[int] = None
    resolution_time_hours: Optional[float] = None
    timeline: List[TimelineEntry] = []
    comments: List[CommentResponse] = []


class ComplaintStats(BaseModel):
    total: int
    pending: int
    in_progress: int
    resolved: int
    reopened: int = 0
    total_reopened: int = 0
    escalated: int = 0
    closed: int = 0
    overdue: int = 0
    resolution_percentage: float = 0.0
    resolution_rate: float = 0.0
    avg_resolution_hours: float = 0.0
    avg_resolution_days: float = 0.0
    by_category: dict
    by_priority: dict


# Notification (derived from status history)
class NotificationResponse(BaseModel):
    id: int
    title: str
    message: str
    event_type: str
    complaint_id: Optional[str] = None
    is_read: bool = False
    created_at: datetime


# Audit Log (derived from status history)
class AuditLogResponse(BaseModel):
    id: int
    action: str
    performed_by: str
    performed_by_role: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    details: Optional[str] = None
    created_at: datetime


# Bulk Ops
class BulkUpdateRequest(BaseModel):
    complaint_ids: List[str]
    new_status: str = Field(..., pattern="^(Pending|Assigned|In Progress|Escalated|Resolved|Closed)$")
    admin_remarks: Optional[str] = None


# Auth Token
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_role: Optional[str] = None
    redirect_url: Optional[str] = None


class TokenData(BaseModel):
    user_id: int
    user_type: str
