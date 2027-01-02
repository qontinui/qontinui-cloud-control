"""
Organization endpoints that qontinui-web does not serve itself.

qontinui-web mounts its own organization, member, invitation and statistics
routes before it mounts this plugin's, so a second copy of one here would never
answer.
"""

from typing import Any
from uuid import UUID

from app.api.deps import get_async_db, get_current_active_user_async
from app.models.user import User
from app.schemas.collaboration import OrganizationSwitchResponse
from app.schemas.project import Project
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from qontinui_cloud_control.services.organization import (
    membership_service,
    organization_projects_service,
)

router = APIRouter()


# ============================================================================
# Organization Switching
# ============================================================================


@router.post("/{organization_id}/switch", response_model=OrganizationSwitchResponse)
async def switch_organization(
    *,
    db: AsyncSession = Depends(get_async_db),
    organization_id: UUID,
    current_user: User = Depends(get_current_active_user_async),
) -> Any:
    """Switch current organization context."""
    await membership_service.switch_organization(
        db=db,
        org_id=organization_id,
        user_id=current_user.id,
    )

    return OrganizationSwitchResponse(
        current_organization_id=organization_id,
        success=True,
        message="Switched to organization context",
    )


# ============================================================================
# Organization Projects
# ============================================================================


@router.get("/{organization_id}/projects", response_model=list[Project])
async def list_organization_projects(
    *,
    db: AsyncSession = Depends(get_async_db),
    organization_id: UUID,
    current_user: User = Depends(get_current_active_user_async),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> Any:
    """
    List all projects in an organization.

    User must be a member of the organization to view its projects.
    Returns the organization's projects that the user can access.
    """
    projects = await organization_projects_service.list_organization_projects(
        db=db,
        org_id=organization_id,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
    )

    return [Project.model_validate(project) for project in projects]
