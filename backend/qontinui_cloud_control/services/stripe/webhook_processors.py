"""Webhook event processors for Stripe events."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import stripe
from app.models.user import User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from qontinui_cloud_control.models.subscription import (
    Subscription,
    SubscriptionStatus,
    SubscriptionTier,
)
from qontinui_cloud_control.services.stripe.tier_service import TierService


def _billing_period(stripe_sub: dict) -> tuple[datetime, datetime]:
    """When the subscription's current billing period starts and ends.

    Stripe API versions from 2025-03-31 hold the period on the subscription's item,
    earlier ones on the subscription. An event has its webhook endpoint's version.
    """
    item = stripe_sub["items"]["data"][0]
    holder = item if "current_period_start" in item else stripe_sub
    return (
        datetime.fromtimestamp(holder["current_period_start"], tz=UTC),
        datetime.fromtimestamp(holder["current_period_end"], tz=UTC),
    )


class CheckoutCompletedProcessor:
    """Processes checkout.session.completed events."""

    def __init__(self, tier_service: TierService, stripe_client: Any = stripe):
        """Initialize the processor."""
        self.tier_service = tier_service
        self.stripe = stripe_client

    async def process(self, session: dict, db: AsyncSession) -> None:
        """
        Handle successful checkout session completion.

        Args:
            session: Stripe checkout session object
            db: Database session
        """
        user_id = UUID(session["metadata"]["user_id"])
        subscription_id = session["subscription"]

        # Retrieve the subscription from Stripe (run in thread pool)
        stripe_sub = await asyncio.to_thread(
            self.stripe.Subscription.retrieve, subscription_id
        )

        # Determine tier based on price ID
        price_id = stripe_sub["items"]["data"][0]["price"]["id"]
        tier = self.tier_service.get_tier_from_price_id(price_id)

        # Update subscription in database
        result = await db.execute(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        subscription = result.scalar_one_or_none()

        if subscription:
            subscription.stripe_subscription_id = subscription_id
            subscription.stripe_price_id = price_id
            subscription.tier = tier  # type: ignore[assignment]
            subscription.status = SubscriptionStatus.ACTIVE.value  # type: ignore[assignment]
            start, end = _billing_period(stripe_sub)
            subscription.current_period_start = start  # type: ignore[assignment]
            subscription.current_period_end = end  # type: ignore[assignment]
            subscription.cancel_at_period_end = stripe_sub["cancel_at_period_end"]

            # Also update user subscription_tier
            result_user = await db.execute(
                select(User).where(User.id == user_id)  # type: ignore[arg-type]
            )
            user = result_user.scalar_one_or_none()
            if user:
                user.subscription_tier = tier

            await db.commit()


class SubscriptionUpdatedProcessor:
    """Processes customer.subscription.updated events."""

    async def process(self, stripe_sub: dict, db: AsyncSession) -> None:
        """
        Handle subscription update events.

        Args:
            stripe_sub: Stripe subscription object
            db: Database session
        """
        result = await db.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_sub["id"]
            )
        )
        subscription = result.scalar_one_or_none()

        if subscription:
            subscription.status = stripe_sub["status"]
            start, end = _billing_period(stripe_sub)
            subscription.current_period_start = start  # type: ignore[assignment]
            subscription.current_period_end = end  # type: ignore[assignment]
            subscription.cancel_at_period_end = stripe_sub["cancel_at_period_end"]

            if stripe_sub["cancel_at_period_end"]:
                subscription.canceled_at = datetime.now(UTC)  # type: ignore[assignment]

            await db.commit()


class SubscriptionDeletedProcessor:
    """Processes customer.subscription.deleted events."""

    async def process(self, stripe_sub: dict, db: AsyncSession) -> None:
        """
        Handle subscription deletion (cancellation).

        Args:
            stripe_sub: Stripe subscription object
            db: Database session
        """
        result = await db.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_sub["id"]
            )
        )
        subscription = result.scalar_one_or_none()

        if subscription:
            subscription.status = SubscriptionStatus.CANCELED.value  # type: ignore[assignment]
            subscription.tier = SubscriptionTier.FREE.value  # type: ignore[assignment]
            subscription.canceled_at = datetime.now(UTC)  # type: ignore[assignment]

            # Also update user subscription_tier
            result_user = await db.execute(
                select(User).where(User.id == subscription.user_id)  # type: ignore[arg-type]
            )
            user = result_user.scalar_one_or_none()
            if user:
                user.subscription_tier = SubscriptionTier.FREE.value

            await db.commit()


class PaymentFailedProcessor:
    """Processes invoice.payment_failed events."""

    async def process(self, invoice: dict, db: AsyncSession) -> None:
        """
        Handle failed payment events.

        Args:
            invoice: Stripe invoice object
            db: Database session
        """
        customer_id = invoice["customer"]

        result = await db.execute(
            select(Subscription).where(Subscription.stripe_customer_id == customer_id)
        )
        subscription = result.scalar_one_or_none()

        if subscription:
            subscription.status = SubscriptionStatus.PAST_DUE.value  # type: ignore[assignment]
            await db.commit()
