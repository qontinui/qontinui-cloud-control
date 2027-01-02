"""Service that lists an organization's projects."""

from uuid import UUID

import structlog
from app.services.permission_service import permission_service
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class OrganizationProjectsService:
    """Service for an organization's projects."""

    async def list_organization_projects(
        self,
        db: AsyncSession,
        org_id: UUID,
        user_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ) -> list:
        """
        List all projects in an organization.

        User must be a member of the organization to view its projects.
        Returns all projects where organization_id matches that the user can access.
        """
        from app.core.error_codes import ErrorCode
        from app.middleware.error_handler import forbidden_error

        logger.info(
            "list_org_projects_request",
            user_id=user_id,
            organization_id=org_id,
        )

        # Verify user is a member of the organization
        membership = await permission_service.check_organization_membership(
            db, user_id, org_id, "member"
        )
        if not membership:
            raise forbidden_error(
                "You are not a member of this organization",
                ErrorCode.INSUFFICIENT_PERMISSIONS,
            )

        # Get all accessible projects for this user
        all_projects = await permission_service.get_user_accessible_projects(
            db, user_id
        )

        # Filter to only projects in this organization
        org_projects = [p for p in all_projects if p.organization_id == org_id]

        # Apply pagination
        paginated_projects = org_projects[skip : skip + limit]

        logger.info(
            "list_org_projects_response",
            organization_id=org_id,
            project_count=len(paginated_projects),
            total_org_projects=len(org_projects),
        )

        return paginated_projects


# Singleton instance
organization_projects_service = OrganizationProjectsService()
