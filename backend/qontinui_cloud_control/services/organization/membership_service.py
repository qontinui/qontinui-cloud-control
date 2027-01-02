"""Membership service for switching the current organization."""

from uuid import UUID

import structlog
from app.core.error_codes import ErrorCode
from app.middleware.error_handler import forbidden_error
from app.repositories.organization import team_member_repo
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class MembershipService:
    """Service for team membership operations."""

    async def switch_organization(
        self,
        db: AsyncSession,
        org_id: UUID,
        user_id: UUID,
    ) -> None:
        """
        Switch current organization context.

        Verifies user is a member of the organization.
        In production, this would update session/JWT claims.
        """
        membership = await team_member_repo.get_membership(db, org_id, user_id)
        if not membership:
            raise forbidden_error(
                "You are not a member of this organization",
                ErrorCode.INSUFFICIENT_PERMISSIONS,
            )

        logger.info("organization_switched", user_id=user_id, org_id=org_id)


# Singleton instance
membership_service = MembershipService()
