from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud
from app.auth import (
    AUTHORITY_ROLES,
    authenticate_admin,
    authenticate_authority,
    authenticate_student,
    authenticate_user,
    create_access_token,
    get_current_admin,
    get_current_user,
    get_portal_redirect_url,
)
from app.database import get_db
from app.models import User
from app.schemas import (
    AdminLogin,
    SetupTokenIssueRequest,
    SetupTokenIssueResponse,
    StaffLogin,
    StudentLogin,
    StudentPasswordSetup,
    StudentRegister,
    Token,
    UnifiedLogin,
)

router = APIRouter(prefix="/api/users", tags=["users"])


@router.post("/login", response_model=Token)
def unified_login(login_data: UnifiedLogin, db: Session = Depends(get_db)):
    """Common login endpoint for Student, Authority/HOD/Principal, and Admin portals."""
    identifier = (
        login_data.identifier
        or login_data.email
        or login_data.admission_number
        or login_data.username
        or ""
    ).strip()
    if not identifier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email or admission number is required",
        )
    user = authenticate_user(identifier, login_data.password, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/admission number or password",
        )
    token = create_access_token(data={"sub": user.id, "type": user.role})
    return Token(
        access_token=token,
        user_role=user.role,
        redirect_url=get_portal_redirect_url(user.role),
    )


@router.post("/student/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def student_register(student_data: StudentRegister, db: Session = Depends(get_db)):
    try:
        student = crud.register_student(db, student_data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    token = create_access_token(data={"sub": student.id, "type": "student"})
    return Token(access_token=token, user_role="student", redirect_url=get_portal_redirect_url("student"))


@router.post("/student/login", response_model=Token)
def student_login(login_data: StudentLogin, db: Session = Depends(get_db)):
    identifier = (
        login_data.identifier
        or login_data.email
        or login_data.admission_number
        or ""
    ).strip()
    if not identifier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email or admission number is required",
        )
    student = authenticate_student(identifier, login_data.password, db)
    if not student:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/admission number or password",
        )
    token = create_access_token(data={"sub": student.id, "type": "student"})
    return Token(access_token=token, user_role="student", redirect_url=get_portal_redirect_url("student"))


@router.post("/student/{user_id}/setup-token", response_model=SetupTokenIssueResponse)
def issue_student_setup_token(
    user_id: int,
    payload: SetupTokenIssueRequest = SetupTokenIssueRequest(),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Admin-only: issue a single-use, expiring setup token for an imported/reset student."""
    result = crud.issue_student_setup_token(db, user_id, expires_hours=payload.expires_hours)
    if not result:
        raise HTTPException(status_code=404, detail="Active student account not found")
    student, raw_token, expires_at = result
    return SetupTokenIssueResponse(
        user_id=student.id,
        email=student.email,
        admission_number=student.admission_number,
        setup_token=raw_token,
        expires_at=expires_at,
    )


@router.post("/student/setup-password", response_model=Token)
def student_setup_password(payload: StudentPasswordSetup, db: Session = Depends(get_db)):
    """Complete first-time password setup or reset using a single-use admin-issued token."""
    student = crud.complete_student_password_setup(db, payload.token, payload.new_password)
    if not student:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password setup token",
        )
    token = create_access_token(data={"sub": student.id, "type": "student"})
    return Token(access_token=token, user_role="student", redirect_url=get_portal_redirect_url("student"))


@router.post("/admin/login", response_model=Token)
def admin_login(login_data: AdminLogin, db: Session = Depends(get_db)):
    admin = authenticate_admin(login_data.username, login_data.password, db)
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token = create_access_token(data={"sub": admin.id, "type": admin.role})
    return Token(access_token=token, user_role=admin.role, redirect_url=get_portal_redirect_url(admin.role))


@router.post("/staff/login", response_model=Token)
@router.post("/authority/login", response_model=Token)
def staff_login(login_data: StaffLogin, db: Session = Depends(get_db)):
    user = authenticate_authority(login_data.email, login_data.password, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(data={"sub": user.id, "type": user.role})
    return Token(access_token=token, user_role=user.role, redirect_url=get_portal_redirect_url(user.role))


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    if current_user.role == "admin":
        return {
            "id": current_user.id,
            "type": current_user.role,
            "role": current_user.role,
            "name": current_user.name or current_user.username,
            "username": current_user.username,
            "email": current_user.email,
        }
    elif current_user.role in AUTHORITY_ROLES:
        return {
            "id": current_user.id,
            "type": current_user.role,
            "role": current_user.role,
            "name": current_user.name,
            "email": current_user.email,
            "department": current_user.department_rel.name if current_user.department_rel else None,
            "department_id": current_user.department_id,
        }
    return {
        "id": current_user.id,
        "type": "student",
        "role": "student",
        "name": current_user.name,
        "email": current_user.email,
        "admission_number": current_user.admission_number,
    }


@router.get("/health")
def health():
    return {"status": "ok", "service": "Campus Resolve"}
