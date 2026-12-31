from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_tenant_db
from app.models.user import User
from app.schemas.dashboard import DashboardMetricsResponse
from app.services.dashboard import DashboardService
from app.core.limiter import limiter, user_token_key

router = APIRouter()

@router.get("/summary", response_model=DashboardMetricsResponse)
@limiter.limit("30/minute", key_func=user_token_key)
def get_dashboard_summary(
    request: Request,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieves aggregated metrics and recent activity for the tenant's dashboard.
    """
    return DashboardService.get_summary(db=db)
