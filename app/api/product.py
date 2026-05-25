from fastapi import APIRouter, Depends, HTTPException, Query, status, File, UploadFile, Response, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from uuid import UUID
from typing import List
from app.core.idempotency import IdempotentRoute

from app.api.deps import get_current_user, get_tenant_db
from app.models.user import User
from app.models.product import Product
from app.schemas.product import ProductCreate, ProductResponse, ProductUpdate
from app.schemas.pagination import PaginatedResponse
from app.services.product import ProductService
from app.services.storage import StorageService
from app.services.audit import AuditService
from app.core.limiter import limiter

router = APIRouter(route_class=IdempotentRoute)

def user_token_key(request: Request) -> str:
    """Extracts the client IP or Authorization header to be used as a rate-limiting key."""
    fallback_ip = request.client.host if request.client else "127.0.0.1"
    return request.headers.get("Authorization", fallback_ip)

def ensure_tenant_context(user: User):
    """
    Architectural Shield: Prevents global Superadmins from executing tenant-bound queries without Impersonation.
    """
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant context required. Superadmins must provide x-tenant-id header."
        )

def ensure_admin_privileges(user: User):
    """
    Architectural Shield: Enforces strict Role-Based Access Control (RBAC) constraints for orthogonal mutations.
    """
    if user.role not in ["admin", "superadmin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient privileges. Admin access required."
        )

@router.post("/", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute", key_func=user_token_key)
def create_product(
    request: Request,
    product_in: ProductCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Creates a new product entity.
    Enforces Free Tier subscription limits using raw cross-schema SQL queries for performance.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)

    tenant_record = db.execute(
        text("SELECT stripe_subscription_id FROM public.tenants WHERE id = :tid"),
        {"tid": str(current_user.tenant_id)}
    ).fetchone()
    
    is_free_tier = tenant_record is None or tenant_record[0] is None
    
    active_products_count = db.query(Product).filter(
        Product.tenant_id == current_user.tenant_id,
        Product.deleted_at == None
    ).count()

    free_limit = 5

    if is_free_tier and active_products_count >= free_limit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Product limit reached for Free Tier. Please upgrade to the Pro plan (US$ 99/month)."
        )

    product = ProductService.create(
        db=db, 
        product_in=product_in, 
        tenant_id=current_user.tenant_id,
        user_id=current_user.id
    )
    
    if not product:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product with this SKU already exists and is active."
        )

    return product

@router.post("/bulk", response_model=List[ProductResponse], status_code=status.HTTP_201_CREATED)
@limiter.limit("20/minute", key_func=user_token_key)
def bulk_create_products(
    request: Request,
    products_in: List[ProductCreate],
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Processes batch insertion of multiple products while enforcing tenant subscription tier limits.
    Executes within a single transactional boundary.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)

    tenant_record = db.execute(
        text("SELECT stripe_subscription_id FROM public.tenants WHERE id = :tid"),
        {"tid": str(current_user.tenant_id)}
    ).fetchone()
    
    is_free_tier = tenant_record is None or tenant_record[0] is None
    
    active_products_count = db.query(Product).filter(
        Product.tenant_id == current_user.tenant_id,
        Product.deleted_at == None
    ).count()

    free_limit = 5

    if is_free_tier and (active_products_count + len(products_in)) > free_limit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Bulk insert rejected. This batch would exceed your Free Tier limit of {free_limit} products."
        )

    created_products = ProductService.bulk_create(
        db=db,
        products_in=products_in,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id
    )

    if not created_products:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bulk insertion failed. One or more products caused a SKU conflict. The entire batch was rolled back."
        )

    return created_products

@router.get("/", response_model=PaginatedResponse[ProductResponse])
@limiter.limit("120/minute", key_func=user_token_key)
def list_products(
    request: Request,
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Items per page"),
    search: str | None = Query(None, description="Search by name, sku, description, ean, or ID"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieves paginated catalog items.
    Dynamically filters by tenant boundary and supports multi-field wildcard searching.
    """
    ensure_tenant_context(current_user)
    # Architectural Bypass: Standard 'user' roles are permitted to perform GET operations
    return ProductService.get_paginated_products(
        db=db,
        tenant_id=current_user.tenant_id,
        page=page,
        size=size,
        search_query=search
    )

@router.get("/{product_ref}", response_model=ProductResponse)
@limiter.limit("120/minute", key_func=user_token_key)
def get_product(
    request: Request,
    product_ref: str,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieves a single product entity utilizing a universal resolver strategy.
    Supports querying via strict UUID, strictly numerical Friendly ID, or generic SKU.
    """
    ensure_tenant_context(current_user)
    
    product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return product

@router.patch("/{product_ref}", response_model=ProductResponse)
@limiter.limit("60/minute", key_func=user_token_key)
def update_product(
    request: Request,
    product_ref: str,
    product_in: ProductUpdate,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Applies partial modifications to a product resource.
    Enforces tenant context isolation, applies universal resolution, and explicitly tracks the actor via Audit Trails.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)
    
    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    update_data = product_in.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid fields provided for update.")

    product = ProductService.update(
        db=db,
        product_id=target_product.id,
        product_in=update_data,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or soft-deleted.")
    return product

@router.post("/{product_ref}/images", response_model=ProductResponse)
@limiter.limit("30/minute", key_func=user_token_key)
async def upload_product_images(
    request: Request,
    product_ref: str,
    files: List[UploadFile] = File(...),
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Handles bulk product image uploads via Multipart Form-Data.
    Streams payloads directly to the storage provider and records metadata within an atomic PostgreSQL transaction.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)
    
    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    for file in files:
        image_url = await StorageService.save_product_image(file, str(current_user.tenant_id), str(target_product.id))
        ProductService.add_image_record(db, target_product.id, current_user.tenant_id, image_url, file.filename)
        
    db.commit()
    db.refresh(target_product)

    AuditService.log_action(db, current_user.tenant_id, current_user.id, "UPLOAD_IMAGES", "Product", str(target_product.id), {"file_count": len(files)})
    db.commit()
    return target_product

@router.patch("/{product_ref}/images/{image_id}/main", response_model=ProductResponse)
@limiter.limit("30/minute", key_func=user_token_key)
def set_main_product_image(
    request: Request,
    product_ref: str,
    image_id: UUID,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Sets a specified uploaded image as the primary storefront thumbnail.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)
    
    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    success = ProductService.set_main_image(db, target_product.id, image_id, current_user.tenant_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product or Image not found.")
        
    AuditService.log_action(db, current_user.tenant_id, current_user.id, "SET_MAIN_IMAGE", "Product", str(target_product.id), {"image_id": str(image_id)})
    db.commit()
    db.refresh(target_product)
    return target_product

@router.delete("/{product_ref}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=user_token_key)
def delete_product_image(
    request: Request,
    product_ref: str,
    image_id: UUID,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Purges a specific product image entity. 
    Triggers asynchronous storage cleanup mechanisms via RabbitMQ.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)
    
    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    success = ProductService.delete_image_record(db, target_product.id, image_id, current_user.tenant_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image or Product not found.")
        
    AuditService.log_action(db, current_user.tenant_id, current_user.id, "DELETE_IMAGE", "Product", str(target_product.id), {"image_id": str(image_id)})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.delete("/{product_ref}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=user_token_key)
def delete_product(
    request: Request,
    product_ref: str,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Soft-deletes a product resource, removing it from the public catalog interface.
    Preserves referential integrity for historical orders.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)
    
    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    success = ProductService.delete(db, target_product.id, current_user.tenant_id, current_user.id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or already deleted.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.patch("/{product_ref}/restore", response_model=ProductResponse)
@limiter.limit("30/minute", key_func=user_token_key)
def restore_product(
    request: Request,
    product_ref: str,
    resolve_by: str = Query("auto", description="Resolution Strategy: auto, uuid, friendly_id, sku"),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Restores a previously soft-deleted product resource.
    Reactivates visibility across the tenant's storefront.
    """
    ensure_tenant_context(current_user)
    ensure_admin_privileges(current_user)

    target_product = ProductService.resolve_product(db, current_user.tenant_id, product_ref, include_deleted=True, strategy=resolve_by)
    if not target_product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    product = ProductService.restore(db, target_product.id, current_user.tenant_id, current_user.id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or already active.")
    return product
