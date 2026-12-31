from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional
from uuid import UUID
from datetime import datetime

class TenantCreate(BaseModel):
    name: str = Field(
        ..., 
        description="The official legal name or trading name of the tenant's business.",
        examples=["Acme Corporation"]
    )
    slug: str = Field(
        ..., 
        pattern=r"^[a-z0-9][a-z0-9-]{1,40}$",
        description="A unique, URL-friendly lowercase identifier for the tenant's workspace.",
        examples=["acme-corp"]
    )
    master_username: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_.-]+$",
        description="Optional custom username for the initial tenant administrator.",
        examples=["admin.acme"]
    )
    master_email: Optional[EmailStr] = Field(
        default=None,
        description="Optional custom email for the initial tenant administrator.",
        examples=["admin@acme-corp.com"]
    )

class TenantResponse(BaseModel):
    id: UUID = Field(..., description="Unique tenant identifier.")
    name: str = Field(..., examples=["Acme Corporation"])
    slug: str = Field(..., examples=["acme-corp"])
    is_active: bool = Field(..., description="Indicates whether the tenant account is active.")
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class TenantProvisionResponse(TenantResponse):
    master_username: str = Field(..., description="Generated username for the initial administrator.")
    master_email: str = Field(..., description="Generated email for the initial administrator.")
    master_user_id: UUID = Field(..., description="ID of the generated master admin user.")
    temporary_password: str = Field(..., description="Strong temporary password (15-minute TTL).")
    expires_in: str = Field("15 minutes")
