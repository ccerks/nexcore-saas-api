import uuid
from unittest.mock import patch

import jwt
from fastapi import status

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.tenant import Tenant
from app.models.user import User
from tests.conftest import TEST_ADMIN_PASSWORD


def _create_superadmin_headers(db) -> dict:
    email = f"superadmin_{uuid.uuid4().hex[:8]}@nexcore.test"
    superadmin = User(
        id=uuid.uuid4(),
        tenant_id=None,
        username=f"super_{uuid.uuid4().hex[:8]}",
        email=email,
        hashed_password=get_password_hash(TEST_ADMIN_PASSWORD),
        role="superadmin",
        is_active=True,
    )
    db.add(superadmin)
    db.commit()

    token = jwt.encode(
        {"sub": email},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@patch("app.services.tenant.DiscordService.send_alert")
@patch("app.services.tenant.StripeService.create_customer")
def test_create_tenant_with_custom_master_credentials(mock_stripe, mock_discord, client, db):
    headers = _create_superadmin_headers(db)
    slug = f"acme-{uuid.uuid4().hex[:6]}"
    custom_username = f"admin.{uuid.uuid4().hex[:6]}"
    custom_email = f"admin.{uuid.uuid4().hex[:6]}@acme-corp.com"
    mock_stripe.return_value = f"cus_{uuid.uuid4().hex[:14]}"

    response = client.post(
        "/api/v1/tenants/",
        json={
            "name": "Acme Corporation",
            "slug": slug,
            "master_username": custom_username,
            "master_email": custom_email,
        },
        headers=headers,
    )

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["slug"] == slug
    assert data["master_username"] == custom_username
    assert data["master_email"] == custom_email
    assert data["temporary_password"]

    created_user = db.query(User).filter(User.email == custom_email).first()
    assert created_user is not None
    assert created_user.username == custom_username
    assert created_user.role == "admin"

    mock_discord.assert_called_once()
    alert_message = mock_discord.call_args[0][0]
    assert custom_username in alert_message
    assert custom_email in alert_message


@patch("app.services.tenant.DiscordService.send_alert")
@patch("app.services.tenant.StripeService.create_customer")
def test_create_tenant_with_default_master_fallback(mock_stripe, mock_discord, client, db):
    headers = _create_superadmin_headers(db)
    slug = f"globex-{uuid.uuid4().hex[:6]}"
    mock_stripe.return_value = f"cus_{uuid.uuid4().hex[:14]}"

    response = client.post(
        "/api/v1/tenants/",
        json={"name": "Globex Corp", "slug": slug},
        headers=headers,
    )

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    expected_email = f"master@{slug}.com"
    assert data["master_username"].startswith("master_")
    assert data["master_email"] == expected_email

    mock_discord.assert_called_once()
    alert_message = mock_discord.call_args[0][0]
    assert data["master_username"] in alert_message
    assert expected_email in alert_message


@patch("app.services.tenant.DiscordService.send_alert")
@patch("app.services.tenant.StripeService.create_customer")
def test_create_tenant_rejects_duplicate_master_username(mock_stripe, mock_discord, client, db):
    headers = _create_superadmin_headers(db)
    existing_username = f"taken_user_{uuid.uuid4().hex[:6]}"
    existing_user = User(
        id=uuid.uuid4(),
        tenant_id=None,
        username=existing_username,
        email=f"{existing_username}@nexcore.test",
        hashed_password=get_password_hash(TEST_ADMIN_PASSWORD),
        role="admin",
        is_active=True,
    )
    db.add(existing_user)
    db.commit()

    slug = f"dupuser-{uuid.uuid4().hex[:6]}"
    response = client.post(
        "/api/v1/tenants/",
        json={
            "name": "Duplicate User Corp",
            "slug": slug,
            "master_username": existing_username,
            "master_email": f"fresh_{uuid.uuid4().hex[:6]}@dupuser.com",
        },
        headers=headers,
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "already in use" in response.json()["detail"]
    mock_stripe.assert_not_called()
    mock_discord.assert_not_called()
    assert db.query(Tenant).filter(Tenant.slug == slug).first() is None


@patch("app.services.tenant.DiscordService.send_alert")
@patch("app.services.tenant.StripeService.create_customer")
def test_create_tenant_rejects_duplicate_master_email(mock_stripe, mock_discord, client, db):
    headers = _create_superadmin_headers(db)
    existing_email = f"taken_{uuid.uuid4().hex[:6]}@acme-corp.com"
    existing_user = User(
        id=uuid.uuid4(),
        tenant_id=None,
        username=f"existing_{uuid.uuid4().hex[:6]}",
        email=existing_email,
        hashed_password=get_password_hash(TEST_ADMIN_PASSWORD),
        role="admin",
        is_active=True,
    )
    db.add(existing_user)
    db.commit()

    slug = f"dupemail-{uuid.uuid4().hex[:6]}"
    response = client.post(
        "/api/v1/tenants/",
        json={
            "name": "Duplicate Email Corp",
            "slug": slug,
            "master_username": f"fresh_{uuid.uuid4().hex[:6]}",
            "master_email": existing_email,
        },
        headers=headers,
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "already in use" in response.json()["detail"]
    mock_stripe.assert_not_called()
    mock_discord.assert_not_called()
    assert db.query(Tenant).filter(Tenant.slug == slug).first() is None
