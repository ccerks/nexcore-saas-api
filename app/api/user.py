from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from sqlalchemy import text
from uuid import UUID

from app.db.session import get_db, reset_search_path
from app.schemas.user import UserCreate, UserResponse, UserUpdatePassword, UserUpdateRole
from app.services.user import UserService
from app.api.deps import ensure_admin_privileges, get_current_user
from app.models.user import User
from app.models.tenant import Tenant
from app.core.limiter import limiter
from app.core.security import generate_temporary_password, verify_password
from app.services.audit import AuditService

router = APIRouter()

@router.post("/employee", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def create_employee(
    request: Request, 
    user_in: UserCreate, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Creates a new user bound to the authenticated admin's tenant.
    Superadmins can resolve the target tenant via the x-tenant-id header
    (taking precedence) or the request body.
    """
    ensure_admin_privileges(current_user)
    
    db.execute(text('SET search_path TO "public"'))
    
    if user_in.role == "superadmin" and current_user.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Only existing superadmins can create superadmin accounts."
        )

    existing_user = UserService.get_by_email(db, email=user_in.email)
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered.")
        
    existing_username = UserService.get_by_username(db, username=user_in.username)
    if existing_username:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken.")

    # Superadmins resolve tenant_id from x-tenant-id impersonation header first, falling back to body.
    if current_user.role == "superadmin":
        target_tenant_id = current_user.tenant_id or user_in.tenant_id
    else:
        target_tenant_id = current_user.tenant_id

    if not target_tenant_id and user_in.role != "superadmin":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Standard users must be bound to a tenant.")

    if target_tenant_id:
        target_tenant = db.get(Tenant, target_tenant_id)
        if not target_tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The specified tenant does not exist."
            )

    user_in.tenant_id = target_tenant_id
    new_user = UserService.create(db, user_in=user_in)
    
    if new_user.tenant_id:
        tenant = db.get(Tenant, new_user.tenant_id)
        if tenant:
            schema_name = f"tenant_{tenant.slug}"
            try:
                db.execute(text(f'SET search_path TO "{schema_name}"'))
                AuditService.log_action(
                    db=db, tenant_id=new_user.tenant_id, user_id=current_user.id, 
                    action="CREATE_USER", entity_name="User", entity_id=new_user.email,
                    changes={"role": new_user.role}
                )
                db.commit()
            finally:
                reset_search_path(db)

    return new_user

@router.get("/me", response_model=UserResponse)
def read_user_me(current_user: User = Depends(get_current_user)):
    return current_user

@router.patch("/me/password", response_model=UserResponse)
@limiter.limit("5/minute")
def update_own_password(
    request: Request,
    payload: UserUpdatePassword,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Secure password rotation endpoint requiring verification of the current password."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Current password verification failed."
        )
    return UserService.update_password(db, user=current_user, new_password=payload.new_password)

@router.patch("/{user_id}/reset-password")
@limiter.limit("5/minute")
def reset_employee_password(
    request: Request, user_id: UUID, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Forces a secure, time-bound password reset for employees.
    Generates a cryptographically strong 12-character password with a 15-minute TTL.
    """
    ensure_admin_privileges(current_user)

    target_user = UserService.get(db, user_id)
    if not target_user or (target_user.tenant_id != current_user.tenant_id and current_user.role != "superadmin"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    temp_pwd = generate_temporary_password()
    UserService.force_temp_password(db, user=target_user, temp_password=temp_pwd, expires_in_minutes=15)
    
    return {
        "message": "Temporary password generated successfully.", 
        "temporary_password": temp_pwd,
        "expires_in": "15 minutes"
    }

@router.patch("/{user_id}/role", response_model=UserResponse)
def update_employee_role(
    user_id: UUID,
    payload: UserUpdateRole,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Updates an employee's RBAC role within tenant isolation boundaries."""
    ensure_admin_privileges(current_user)
    
    if payload.role == "superadmin" and current_user.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Only an existing superadmin can elevate a user to superadmin status."
        )

    target_user = UserService.get(db, user_id)
    if not target_user or (target_user.tenant_id != current_user.tenant_id and current_user.role != "superadmin"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target_user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Administrators cannot modify their own role. Request superadmin intervention."
        )

    return UserService.update_role(db, user=target_user, new_role=payload.role)

@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def soft_delete_employee(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Revokes access by soft-deleting the user entity.
    Maintains relational integrity for historical audit logs.
    """
    ensure_admin_privileges(current_user)

    target_user = UserService.get(db, user_id)
    if not target_user or (target_user.tenant_id != current_user.tenant_id and current_user.role != "superadmin"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target_user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Self-deletion is prohibited.")

    if target_user.role == "admin":
        if UserService.count_active_admins(db, target_user.tenant_id) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete the last active administrator."
            )

    UserService.set_active_status(db, user=target_user, is_active=False)
    
    schema_name = f"tenant_{target_user.tenant.slug}" if target_user.tenant else "public"
    try:
        db.execute(text(f'SET search_path TO "{schema_name}"'))
        AuditService.log_action(
            db=db, tenant_id=target_user.tenant_id, user_id=current_user.id,
            action="REVOKE_ACCESS", entity_name="User", entity_id=str(target_user.id),
            changes={"email": target_user.email, "status": "soft_deleted"}
        )
        db.commit()
    finally:
        reset_search_path(db)
    return None
