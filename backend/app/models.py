from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class Department(Base):
    """Campus departments handling complaint categories."""
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    code = Column(String(20), unique=True, nullable=False)
    handles_category = Column(String(50), nullable=False, index=True)
    head_name = Column(String(100), nullable=True)
    head_email = Column(String(100), nullable=True)
    deadline_hours = Column(Integer, nullable=False, default=72)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    users = relationship("User", back_populates="department_rel")
    complaints = relationship("Complaint", back_populates="department_rel")

    def __repr__(self):
        return f"<Department {self.code}: {self.name}>"


class User(Base):
    """Unified user table for students, authorities, HODs, principals, and admins."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    username = Column(String(50), unique=True, index=True, nullable=True)
    admission_number = Column(String(50), unique=True, index=True, nullable=True)
    hashed_password = Column(String(255), nullable=True)
    password_setup_required = Column(Boolean, nullable=False, default=False)
    setup_token_hash = Column(String(64), nullable=True, index=True)
    setup_token_expires_at = Column(DateTime(timezone=True), nullable=True)
    role = Column(String(30), nullable=False, index=True, default="student")
    # Roles: student | authority | hod | principal | admin
    department_id = Column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    designation = Column(String(100), nullable=True)
    phone = Column(String(20), nullable=True)
    semester = Column(Integer, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    department_rel = relationship("Department", back_populates="users")
    submitted_complaints = relationship(
        "Complaint",
        back_populates="student_rel",
        foreign_keys="Complaint.student_id",
    )
    assigned_complaints = relationship(
        "Complaint",
        back_populates="authority_rel",
        foreign_keys="Complaint.assigned_authority_id",
    )

    def __repr__(self):
        return f"<User {self.id} [{self.role}]: {self.email}>"


class Complaint(Base):
    """Grievance record with ML predictions, assignment, escalation, and merge support."""
    __tablename__ = "complaints"

    id = Column(Integer, primary_key=True, index=True)
    complaint_id = Column(String(50), unique=True, index=True, nullable=False)
    student_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    is_anonymous = Column(Boolean, nullable=False, default=False)

    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(50), nullable=False, index=True)
    subcategory = Column(String(100), nullable=True)
    predicted_category = Column(String(50), nullable=True)
    priority = Column(String(20), nullable=False, default="Medium")
    predicted_priority = Column(String(20), nullable=True)
    status = Column(String(30), nullable=False, default="Pending", index=True)

    department_id = Column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_authority_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    resolution_remarks = Column(Text, nullable=True)
    internal_notes = Column(Text, nullable=True)
    reopen_reason = Column(Text, nullable=True)
    is_reopened = Column(Boolean, nullable=False, default=False)
    reopen_count = Column(Integer, nullable=False, default=0)
    reopened_at = Column(DateTime(timezone=True), nullable=True)
    file_path = Column(String(500), nullable=True)
    rating = Column(Integer, nullable=True)
    rating_feedback = Column(Text, nullable=True)

    deadline_at = Column(DateTime(timezone=True), nullable=True)
    sla_breached = Column(Boolean, nullable=False, default=False)
    escalation_level = Column(Integer, nullable=False, default=0)
    is_escalated = Column(Boolean, nullable=False, default=False)
    escalated_at = Column(DateTime(timezone=True), nullable=True)
    merged_into_id = Column(
        Integer,
        ForeignKey("complaints.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_time_seconds = Column(Integer, nullable=True)

    student_rel = relationship(
        "User",
        back_populates="submitted_complaints",
        foreign_keys=[student_id],
    )
    authority_rel = relationship(
        "User",
        back_populates="assigned_complaints",
        foreign_keys=[assigned_authority_id],
    )
    department_rel = relationship("Department", back_populates="complaints")
    merged_into_rel = relationship("Complaint", remote_side=[id])
    history = relationship(
        "ComplaintStatusHistory",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ComplaintStatusHistory.created_at",
    )

    def __repr__(self):
        return f"<Complaint {self.complaint_id}: {self.status}>"


class ComplaintStatusHistory(Base):
    """Audit trail of complaint lifecycle, status updates, and escalation events."""
    __tablename__ = "complaint_status_history"

    id = Column(Integer, primary_key=True, index=True)
    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event = Column(String(100), nullable=False)
    status = Column(String(30), nullable=True)
    escalation_level = Column(Integer, nullable=False, default=0)
    remarks = Column(Text, nullable=True)
    changed_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    performed_by_name = Column(String(100), nullable=True)
    performed_by_role = Column(String(30), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    complaint = relationship("Complaint", back_populates="history")
    changed_by_rel = relationship("User", foreign_keys=[changed_by_id])

    def __repr__(self):
        return f"<History complaint={self.complaint_id}: {self.event}>"
