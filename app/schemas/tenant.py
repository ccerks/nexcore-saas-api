from pydantic import BaseModel, ConfigDict, Field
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
