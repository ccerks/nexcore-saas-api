import logging
import math
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import text
import uuid

from app.core.security import generate_temporary_password
from app.models.tenant import Tenant
from app.models.product import Product
from app.models.audit import AuditLog
from app.models.product_image import ProductImage
from app.schemas.tenant import TenantCreate
from app.services.stripe_service import StripeService
from app.db.session import Base, reset_search_path

from app.services.user import UserService
from app.schemas.user import UserCreate
from app.services.audit import AuditService
from app.services.discord import DiscordService

logger = logging.getLogger(__name__)

class TenantService:
    """
    Manages Tenant lifecycle, including Stripe integration, 
    physical DDL schema provisioning, and global entity retrieval.
    """
    
    @staticmethod
    def get(db: Session, tenant_id: str) -> Tenant | None:
        db.execute(text('SET search_path TO "public"'))
        return db.get(Tenant, tenant_id)

    @staticmethod
    def get_by_slug(db: Session, slug: str) -> Tenant | None:
        """Retrieves a tenant by slug for validation purposes."""
        db.execute(text('SET search_path TO "public"'))
        return db.query(Tenant).filter(Tenant.slug == slug).first()

    @staticmethod
    def get_by_stripe_id(db: Session, stripe_id: str) -> Tenant | None:
        """Retrieves a tenant associated with a specific Stripe Customer ID."""
        db.execute(text('SET search_path TO "public"'))
        return db.query(Tenant).filter(Tenant.stripe_customer_id == stripe_id).first()

    @staticmethod
    def set_active_status(db: Session, tenant: Tenant, is_active: bool) -> Tenant:
        """
        Toggles the tenant's operational status (e.g., due to billing events).
        Uses an atomic ORM update to bypass SQLAlchemy's session caching.
        """
        db.execute(text('SET search_path TO "public"'))
        db.query(Tenant).filter(Tenant.id == tenant.id).update({"is_active": is_active})
        db.commit()
        db.refresh(tenant)
        return tenant

    @staticmethod
    def get_paginated(db: Session, page: int = 1, size: int = 20, name: str = None, is_active: bool = None) -> dict:
        """Global tenant search restricted to Superadmin."""
        db.execute(text('SET search_path TO "public"'))
        query = db.query(Tenant)
        
        if name:
            query = query.filter(Tenant.name.ilike(f"%{name}%"))
        if is_active is not None:
            query = query.filter(Tenant.is_active == is_active)
            
        total = query.count()
        pages = math.ceil(total / size) if total > 0 else 1
        items = query.order_by(Tenant.created_at.desc()).offset((page - 1) * size).limit(size).all()
        return {"items": items, "total": total, "page": page, "size": size, "pages": pages}

    # -------------------------------------------------------------------------
    # Stripe Billing Lifecycle Methods
    # -------------------------------------------------------------------------

    @staticmethod
    def activate_subscription(db: Session, tenant_id: str, stripe_subscription_id: str) -> Tenant | None:
        """
        Called when Stripe fires 'checkout.session.completed'.
        Links the completed subscription to the tenant using client_reference_id.
        """
        db.execute(text('SET search_path TO "public"'))
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        if not tenant:
            return None
        db.query(Tenant).filter(Tenant.id == tenant.id).update({
            "stripe_subscription_id": stripe_subscription_id,
            "is_active": True
        })
        db.commit()
        db.refresh(tenant)
        return tenant

    @staticmethod
    def reactivate(db: Session, stripe_customer_id: str) -> Tenant | None:
        """
        Called when Stripe fires 'invoice.payment_succeeded'.

        Restores tenant access after a successful subscription renewal. Designed to
        recover from a previously suspended state caused by 'invoice.payment_failed'.
        """
        db.execute(text('SET search_path TO "public"'))
        tenant = db.query(Tenant).filter(Tenant.stripe_customer_id == stripe_customer_id).first()
        if not tenant:
            return None
        db.query(Tenant).filter(Tenant.id == tenant.id).update({"is_active": True})
        db.commit()
        db.refresh(tenant)
        return tenant

    @staticmethod
    def suspend(db: Session, stripe_customer_id: str) -> Tenant | None:
        """
        Called when Stripe fires 'invoice.payment_failed'.

        Suspends tenant access due to a billing failure. This is a reversible state —
        the tenant is reactivated if a subsequent payment succeeds before Stripe
        cancels the subscription entirely.
        """
        db.execute(text('SET search_path TO "public"'))
        tenant = db.query(Tenant).filter(Tenant.stripe_customer_id == stripe_customer_id).first()
        if not tenant:
            return None
        db.query(Tenant).filter(Tenant.id == tenant.id).update({"is_active": False})
        db.commit()
        db.refresh(tenant)
        return tenant

    @staticmethod
    def clear_subscription(db: Session, stripe_customer_id: str) -> Tenant | None:
        """
        Called when Stripe fires 'customer.subscription.deleted'.

        Permanently deactivates the tenant and clears the subscription reference.
        Unlike 'suspend', this is a terminal state triggered by full cancellation —
        the subscription ID is nullified to prevent stale billing references.
        """
        db.execute(text('SET search_path TO "public"'))
        tenant = db.query(Tenant).filter(Tenant.stripe_customer_id == stripe_customer_id).first()
        if not tenant:
            return None
        db.query(Tenant).filter(Tenant.id == tenant.id).update({
            "is_active": False,
            "stripe_subscription_id": None
        })
        db.commit()
        db.refresh(tenant)
        return tenant

    @staticmethod
    def create(db: Session, tenant_in: TenantCreate) -> dict:
        """
        Provisions a new tenant, orchestrating global record creation, 
        Stripe billing generation, physical schema materialization,
        default master user injection, and initial audit logs.
        Returns a rich dictionary to prevent SQLAlchemy post-commit expiration issues.
        """
        db.execute(text('SET search_path TO "public"'))

        master_email = str(tenant_in.master_email) if tenant_in.master_email else f"master@{tenant_in.slug}.com"
        master_username = tenant_in.master_username or f"master_{uuid.uuid4().hex[:6]}"

        if UserService.get_by_username(db, username=master_username):
            raise ValueError(f"Master username '{master_username}' is already in use.")

        if UserService.get_by_email(db, email=master_email):
            raise ValueError(f"Master email '{master_email}' is already in use.")

        db_tenant = Tenant(name=tenant_in.name, slug=tenant_in.slug)
        db.add(db_tenant)
        db.flush() 

        try:
            billing_email = f"billing@{db_tenant.slug}.com"
            stripe_id = StripeService.create_customer(
                email=billing_email, name=db_tenant.name, tenant_id=str(db_tenant.id)
            )
            db_tenant.stripe_customer_id = stripe_id
            db.commit()
            db.refresh(db_tenant)
            
            schema_name = f"tenant_{db_tenant.slug}"
            db.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
            db.commit()
            
            conn = db.connection().execution_options(schema_translate_map={None: schema_name})
            Base.metadata.create_all(
                conn,
                tables=[Product.__table__, ProductImage.__table__, AuditLog.__table__]
            )
            db.commit()
                
            temp_pwd = generate_temporary_password()
            
            admin_in = UserCreate(
                tenant_id=db_tenant.id,
                username=master_username,
                email=master_email,
                password=temp_pwd,
                full_name=f"Master {db_tenant.name}",
                role="admin"
            )
            master_user = UserService.create(db, user_in=admin_in)
            master_user.password_expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
            db.commit()

            try:
                db.execute(text(f'SET search_path TO "{schema_name}"'))
                AuditService.log_action(
                    db=db, tenant_id=db_tenant.id, user_id=None, action="PROVISION_TENANT",
                    entity_name="Tenant", entity_id=str(db_tenant.id),
                    changes={"name": db_tenant.name, "slug": db_tenant.slug}
                )
                AuditService.log_action(
                    db=db, tenant_id=db_tenant.id, user_id=None, action="PROVISION_MASTER_USER",
                    entity_name="User", entity_id=master_email,
                    changes={"username": master_username, "email": master_email, "role": "admin"}
                )
                db.commit()
            finally:
                reset_search_path(db)
            
            DiscordService.send_alert(
                f"[TENANT PROVISIONED]\n"
                f"Tenant: {db_tenant.name}\n"
                f"Slug: {db_tenant.slug}\n"
                f"Master Username: {master_username}\n"
                f"Master Email: {master_email}"
            )

            return {
                "id": db_tenant.id,
                "name": db_tenant.name,
                "slug": db_tenant.slug,
                "stripe_customer_id": db_tenant.stripe_customer_id,
                "is_active": db_tenant.is_active,
                "created_at": db_tenant.created_at,
                "master_username": master_username,
                "master_email": master_email,
                "master_user_id": master_user.id,
                "temporary_password": temp_pwd,
                "expires_in": "15 minutes"
            }
            
        except Exception as e:
            logger.exception("Failed to provision tenant %s", tenant_in.slug)
            db.rollback()
            reset_search_path(db)
            raise ValueError(f"Failed to provision tenant: {str(e)}")
