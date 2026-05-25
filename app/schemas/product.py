from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, Any, List
from uuid import UUID
from datetime import datetime

class ProductImageResponse(BaseModel):
    """Architectural Fix: Dedicated DTO for the 1:N image relationship."""
    id: UUID
    url: str = Field(..., description="Absolute URL to the S3 bucket object.")
    alt_text: Optional[str] = Field(None, description="SEO-friendly alternative text.")
    is_main: bool = Field(..., description="True if this is the storefront primary thumbnail.")
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class UserNestedResponse(BaseModel):
    """Architectural Pattern: Nested DTO to safely expose user metrics without leaking PII."""
    id: UUID = Field(..., description="Unique Actor ID.")
    username: str = Field(..., description="Actor username.")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "11111111-2222-3333-4444-555555555555",
                "username": "admin_caio"
            }
        }
    )

class ProductBase(BaseModel):
    name: str = Field(..., max_length=255)
    description: Optional[str] = None
    sku: str = Field(..., max_length=100, description="Unique Stock Keeping Unit within the tenant.")
    ean: Optional[str] = Field(None, max_length=13)
    is_variation: bool = Field(default=False)
    price: float = Field(..., ge=0.0)
    promotional_price: Optional[float] = Field(None, gt=0)
    stock: int = Field(default=0, ge=0)
    attributes: Optional[Dict[str, Any]] = None
    parent_id: Optional[UUID] = Field(None, description="Links to a parent product if this is a variation.")

class ProductCreate(ProductBase):
    """DTO for product creation. Swagger UI examples included."""
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Wireless Bluetooth Headphones",
                "description": "High-fidelity noise-canceling headphones.",
                "sku": "WH-1000XM4-BLK",
                "ean": "4548736112100",
                "is_variation": False,
                "price": 349.99,
                "stock": 150,
                "attributes": {"color": "Black", "weight": "254g"},
                "parent_id": None
            }
        }
    )

class ProductUpdate(BaseModel):
    """
    Data Transfer Object for partial product updates.
    All fields are optional to support HTTP PATCH semantics.
    """
    name: Optional[str] = Field(None, description="Updated product name.")
    description: Optional[str] = Field(None, description="Updated rich text description.")
    sku: Optional[str] = Field(None, description="Updated SKU (Must remain unique).")
    ean: Optional[str] = Field(None, description="Updated European Article Number.")
    is_active: Optional[bool] = Field(None, description="Toggle product visibility in storefront.")
    price: Optional[float] = Field(None, description="Base price.", ge=0.0)
    promotional_price: Optional[float] = Field(None, description="Discounted price.", gt=0)
    stock: Optional[int] = Field(None, description="Available inventory count.", ge=0)
    attributes: Optional[Dict[str, Any]] = Field(None, description="Dynamic JSON attributes (e.g. Size, Color).")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "price": 299.99,
                "promotional_price": 249.99,
                "is_active": True,
                "stock": 120
            }
        }
    )

class ProductResponse(ProductBase):
    """
    Complete serialization schema exposing orthogonal states and relational tracking.
    """
    id: UUID
    friendly_id: int = Field(..., description="Regional Pokédex ID (Auto-incremented integer).")
    tenant_id: UUID
    
    # Orthogonal Business State
    is_active: bool = Field(..., description="True if the product is active and visible.")
    reserved_stock: int = Field(..., description="Stock locked by pending checkout sessions.")
    
    # Temporal Audit States
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = Field(None, description="Timestamp of logical deletion.")
    deactivation_count: int = Field(..., description="Number of times this product was deactivated.")
    
    # Relational Audit Entities
    last_deleted_by: Optional[UUID] = Field(None, description="ID of the user who deleted the product.")
    updated_by_user: Optional[UserNestedResponse] = Field(None, description="Nested payload of the last modifier.")
    deleted_by_user: Optional[UserNestedResponse] = Field(None, description="Nested payload of the user who deleted it.")
    
    # 1:N Image Collection
    images: List[ProductImageResponse] = Field(default_factory=list, description="Collection of associated product media.")

    model_config = ConfigDict(from_attributes=True)
