"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-10

Написана вручную по app/models.py (не через `alembic revision --autogenerate`,
т.к. в среде разработки не было доступа к реальной PostgreSQL). Имена enum-типов
явно совпадают с `name=` в models.py — если модели поменяются, свежую миграцию
проще всего сгенерировать командой:
    alembic revision --autogenerate -m "some change"
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

user_role = postgresql.ENUM("user", "specialist", "admin", name="user_role", create_type=False)
verification_status = postgresql.ENUM("unverified", "pending", "verified", "rejected", name="verification_status", create_type=False)
request_status = postgresql.ENUM("draft", "on_moderation", "published", "rejected", "closed", "archived", name="request_status", create_type=False)
response_status = postgresql.ENUM("sent", "accepted", "declined", name="response_status", create_type=False)
complaint_status = postgresql.ENUM("new", "in_review", "resolved", "dismissed", name="complaint_status", create_type=False)
complaint_target_type = postgresql.ENUM("request", "specialist", "user", "review", name="complaint_target_type", create_type=False)
payment_type = postgresql.ENUM(
    "profile_listing", "profile_boost", "request_access", "advertisement", "subscription", name="payment_type",
    create_type=False,
)
payment_status = postgresql.ENUM("pending", "succeeded", "failed", "refunded", name="payment_status", create_type=False)
payment_provider = postgresql.ENUM("stripe", "przelewy24", "payu", "fondy", name="payment_provider", create_type=False)
ad_status = postgresql.ENUM("pending_approval", "approved", "rejected", "active", "expired", name="ad_status", create_type=False)
block_target_type = postgresql.ENUM("phone", "ip", "telegram_id", name="block_target_type", create_type=False)
moderation_decision = postgresql.ENUM(
    "auto_approved", "auto_rejected", "manual_approved", "manual_rejected", "needs_review", name="moderation_decision",
    create_type=False,
)

ALL_ENUMS = [
    user_role, verification_status, request_status, response_status, complaint_status,
    complaint_target_type, payment_type, payment_status, payment_provider, ad_status,
    block_target_type, moderation_decision,
]


def upgrade() -> None:
    bind = op.get_bind()
    for e in ALL_ENUMS:
        e.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(64)),
        sa.Column("full_name", sa.String(255)),
        sa.Column("phone", sa.String(20)),
        sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("phone_verification_code", sa.String(10)),
        sa.Column("phone_verification_expires_at", sa.DateTime(timezone=True)),
        sa.Column("email", sa.String(255)),
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("email_verification_token", sa.String(128)),
        sa.Column("email_verification_expires_at", sa.DateTime(timezone=True)),
        sa.Column("role", user_role, nullable=False, server_default="user"),
        sa.Column("hashed_password", sa.String(255)),
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("blocked_reason", sa.Text()),
        sa.Column("blocked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("telegram_id", name="uq_users_telegram_id"),
        sa.UniqueConstraint("phone", name="uq_users_phone"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"])

    op.create_table(
        "categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("name", name="uq_categories_name"),
        sa.UniqueConstraint("slug", name="uq_categories_slug"),
    )

    op.create_table(
        "specialist_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True,
        ),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("district", sa.String(120)),
        sa.Column("services", postgresql.ARRAY(sa.String()), server_default="{}"),
        sa.Column("experience_years", sa.Integer()),
        sa.Column("price_from", sa.Numeric(10, 2)),
        sa.Column("price_to", sa.Numeric(10, 2)),
        sa.Column("price_note", sa.String(255)),
        sa.Column("description", sa.Text()),
        sa.Column("external_links", postgresql.ARRAY(sa.String()), server_default="{}"),
        sa.Column("verification_status", verification_status, nullable=False, server_default="unverified"),
        sa.Column("is_listing_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("listing_expires_at", sa.DateTime(timezone=True)),
        sa.Column("boosted_until", sa.DateTime(timezone=True)),
        sa.Column("rating_avg", sa.Numeric(3, 2), nullable=False, server_default="0"),
        sa.Column("reviews_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_specialist_profiles_city", "specialist_profiles", ["city"])

    op.create_table(
        "portfolio_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "specialist_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("specialist_profiles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("file_url", sa.String(500), nullable=False),
        sa.Column("caption", sa.String(255)),
        sa.Column("moderation_decision", moderation_decision, nullable=False, server_default="needs_review"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "specialist_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("specialist_profiles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "service_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("district", sa.String(120)),
        sa.Column("deadline", sa.DateTime(timezone=True)),
        sa.Column("deadline_note", sa.String(255)),
        sa.Column("budget_from", sa.Numeric(10, 2)),
        sa.Column("budget_to", sa.Numeric(10, 2)),
        sa.Column("budget_note", sa.String(255)),
        sa.Column("photos", postgresql.ARRAY(sa.String()), server_default="{}"),
        sa.Column("contact_info", sa.String(255), nullable=False),
        sa.Column("status", request_status, nullable=False, server_default="draft"),
        sa.Column("moderation_decision", moderation_decision, nullable=False, server_default="needs_review"),
        sa.Column("moderation_notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_service_requests_city", "service_requests", ["city"])

    op.create_table(
        "request_responses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "request_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "specialist_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("specialist_profiles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("message", sa.Text()),
        sa.Column("proposed_price", sa.Numeric(10, 2)),
        sa.Column("status", response_status, nullable=False, server_default="sent"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("request_id", "specialist_id", name="uq_request_specialist"),
    )

    op.create_table(
        "complaints",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("reporter_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_type", complaint_target_type, nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", complaint_status, nullable=False, server_default="new"),
        sa.Column("resolution_notes", sa.Text()),
        sa.Column("resolved_by_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )

    op.create_table(
        "payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", payment_type, nullable=False),
        sa.Column("provider", payment_provider, nullable=False),
        sa.Column("provider_transaction_id", sa.String(255)),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="UAH"),
        sa.Column("status", payment_status, nullable=False, server_default="pending"),
        sa.Column("related_entity_type", sa.String(50)),
        sa.Column("related_entity_id", postgresql.UUID(as_uuid=True)),
        sa.Column("raw_provider_payload", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "specialist_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("specialist_profiles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("plan_name", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("starts_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("auto_renew", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        "advertisements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("image_url", sa.String(500)),
        sa.Column("status", ad_status, nullable=False, server_default="pending_approval"),
        sa.Column("approved_by_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "blocklist_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("target_type", block_target_type, nullable=False),
        sa.Column("value", sa.String(255), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_by_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("target_type", "value", name="uq_block_target_value"),
    )
    op.create_index("ix_blocklist_entries_value", "blocklist_entries", ["value"])

    op.create_table(
        "rate_limit_counters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("scope_id", sa.String(100), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("key", "scope_id", "window_start", name="uq_rate_limit_window"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(50)),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True)),
        sa.Column("metadata_json", postgresql.JSONB()),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "user_agreement_acceptances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agreement_version", sa.String(20), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("user_agreement_acceptances")
    op.drop_table("audit_log")
    op.drop_table("rate_limit_counters")
    op.drop_table("blocklist_entries")
    op.drop_table("advertisements")
    op.drop_table("subscriptions")
    op.drop_table("payments")
    op.drop_table("complaints")
    op.drop_table("request_responses")
    op.drop_table("service_requests")
    op.drop_table("reviews")
    op.drop_table("portfolio_items")
    op.drop_table("specialist_profiles")
    op.drop_table("categories")
    op.drop_table("users")

    bind = op.get_bind()
    for e in reversed(ALL_ENUMS):
        e.drop(bind, checkfirst=True)
    
