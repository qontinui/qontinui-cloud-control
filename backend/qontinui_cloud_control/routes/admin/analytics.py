"""Admin analytics endpoints."""

from typing import Any

from app.api.admin_deps import require_admin
from app.api.deps import get_async_db
from app.models.user import User
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from qontinui_cloud_control.repositories.admin_user import admin_user_repository

router = APIRouter()


@router.get("/analytics")
async def get_analytics(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(require_admin),
) -> Any:
    """Get analytics metrics including DAU, WAU, MAU, and retention."""
    return await admin_user_repository.get_user_activity_metrics(db)
