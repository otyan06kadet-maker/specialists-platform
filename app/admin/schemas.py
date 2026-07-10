from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import (
    AdStatus,
    ComplaintStatus,
    ComplaintTargetType,
    ModerationDecision,
    PaymentStatus,
    PaymentType,
    RequestStatus,
    UserRole,
    VerificationStatus,
)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    telegram_id: int
    username: str | None
    full_name: str | None
    phone: str | None
    phone_verified: bool
    email: str | None
    email_verified: bool
    role: UserRole
    is_blocked: bool
    created_at: datetime


class BlockUserIn(BaseModel):
    reason: str | None = None


class SpecialistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    display_name: str
    city: str
    district: str | None
    services: list[str]
    experience_years: int | None
    price_note: str | None
    description: str | None
    verification_status: VerificationStatus
    rating_avg: float
    reviews_count: int
    created_at: datetime


class SpecialistModerationIn(BaseModel):
    decision: VerificationStatus  # VERIFIED или REJECTED
    notes: str | None = None


class ServiceRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_id: uuid.UUID
    category_id: uuid.UUID
    description: str
    city: str
    district: str | None
    deadline_note: str | None
    budget_note: str | None
    status: RequestStatus
    moderation_decision: ModerationDecision
    moderation_notes: str | None
    created_at: datetime


class RequestModerationIn(BaseModel):
    approve: bool
    notes: str | None = None


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reporter_id: uuid.UUID
    target_type: ComplaintTargetType
    target_id: uuid.UUID
    reason: str
    status: ComplaintStatus
    resolution_notes: str | None
    created_at: datetime


class ComplaintResolutionIn(BaseModel):
    status: ComplaintStatus  # RESOLVED или DISMISSED
    resolution_notes: str | None = None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    type: PaymentType
    provider: str
    amount: float
    currency: str
    status: PaymentStatus
    created_at: datetime


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    is_active: bool


class CategoryIn(BaseModel):
    name: str
    slug: str
    is_active: bool = True


class AdvertisementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_user_id: uuid.UUID
    content: str
    image_url: str | None
    status: AdStatus
    created_at: datetime


class AdModerationIn(BaseModel):
    approve: bool


class StatsOut(BaseModel):
    total_users: int
    total_specialists: int
    verified_specialists: int
    requests_on_moderation: int
    requests_published: int
    complaints_new: int
    payments_succeeded_total: float
    blocked_users: int
