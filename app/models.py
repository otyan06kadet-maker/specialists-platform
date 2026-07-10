"""
Схема базы данных платформы "Поиск специалистов".
SQLAlchemy 2.0 (async-ready), PostgreSQL.

Запуск миграций (после настройки Alembic):
    alembic revision --autogenerate -m "init"
    alembic upgrade head
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _enum_column(enum_class, name: str):
    """
    ВАЖНО: SQLAlchemy по умолчанию хранит в БД .name перечисления Python
    (например, "USER", заглавными), а не .value ("user"), даже если класс
    дополнительно наследуется от str. Везде в проекте (Pydantic-схемы,
    фильтры в query-параметрах, Jinja-шаблоны типа `r.status.value ==
    "on_moderation"`) используется именно .value в нижнем регистре — поэтому
    явно указываем values_callable, иначе первая же запись в БД упадёт с
    ошибкой "invalid input value for enum" (в Postgres-тип попадут только
    строчные значения — см. migrations/versions/0001_initial.py).
    """
    return Enum(enum_class, name=name, values_callable=lambda obj: [e.value for e in obj])


def _money(precision: int, scale: int):
    """
    Numeric без asdecimal=False возвращает decimal.Decimal при чтении из БД,
    а не float — при этом везде в моделях денежные поля аннотированы как
    Mapped[float]. Decimal и float нельзя свободно смешивать в арифметике
    (TypeError), а Pydantic хоть и коэрсит Decimal->float на границе API,
    лучше не полагаться на неявное поведение — явно просим float здесь,
    чтобы рантайм-тип совпадал с аннотацией.
    """
    return Numeric(precision, scale, asdecimal=False)


# ──────────────────────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────────────────────

class UserRole(str, enum.Enum):
    USER = "user"
    SPECIALIST = "specialist"
    ADMIN = "admin"


class VerificationStatus(str, enum.Enum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class RequestStatus(str, enum.Enum):
    DRAFT = "draft"
    ON_MODERATION = "on_moderation"
    PUBLISHED = "published"
    REJECTED = "rejected"
    CLOSED = "closed"
    ARCHIVED = "archived"


class ResponseStatus(str, enum.Enum):
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"


class ComplaintStatus(str, enum.Enum):
    NEW = "new"
    IN_REVIEW = "in_review"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ComplaintTargetType(str, enum.Enum):
    REQUEST = "request"
    SPECIALIST = "specialist"
    USER = "user"
    REVIEW = "review"


class PaymentType(str, enum.Enum):
    PROFILE_LISTING = "profile_listing"      # платное размещение анкеты
    PROFILE_BOOST = "profile_boost"          # платное поднятие анкеты
    REQUEST_ACCESS = "request_access"        # платный доступ к заявкам
    ADVERTISEMENT = "advertisement"          # реклама
    SUBSCRIPTION = "subscription"            # подписка специалиста


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUNDED = "refunded"


class PaymentProvider(str, enum.Enum):
    STRIPE = "stripe"
    PRZELEWY24 = "przelewy24"
    PAYU = "payu"
    FONDY = "fondy"


class AdStatus(str, enum.Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    ACTIVE = "active"
    EXPIRED = "expired"


class BlockTargetType(str, enum.Enum):
    PHONE = "phone"
    IP = "ip"
    TELEGRAM_ID = "telegram_id"


class ModerationDecision(str, enum.Enum):
    AUTO_APPROVED = "auto_approved"
    AUTO_REJECTED = "auto_rejected"
    MANUAL_APPROVED = "manual_approved"
    MANUAL_REJECTED = "manual_rejected"
    NEEDS_REVIEW = "needs_review"


# ──────────────────────────────────────────────────────────────
# Пользователи и роли
# ──────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phone_verification_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    phone_verification_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verification_token: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email_verification_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    role: Mapped[UserRole] = mapped_column(_enum_column(UserRole, "user_role"), default=UserRole.USER)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)  # только для role=ADMIN

    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    specialist_profile: Mapped["SpecialistProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    requests: Mapped[list["ServiceRequest"]] = relationship(back_populates="author")
    payments: Mapped[list["Payment"]] = relationship(back_populates="user")

    @property
    def is_verified(self) -> bool:
        """Заявка не публикуется без подтверждения телефона и email."""
        return self.phone_verified and self.email_verified


# ──────────────────────────────────────────────────────────────
# Специалисты
# ──────────────────────────────────────────────────────────────

class SpecialistProfile(Base):
    __tablename__ = "specialist_profiles"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)

    display_name: Mapped[str] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(120), index=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)

    services: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    experience_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_from: Mapped[float | None] = mapped_column(_money(10, 2), nullable=True)
    price_to: Mapped[float | None] = mapped_column(_money(10, 2), nullable=True)
    price_note: Mapped[str | None] = mapped_column(String(255), nullable=True)  # свободный текст, если не удалось распарсить в price_from/price_to

    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_links: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    verification_status: Mapped[VerificationStatus] = mapped_column(
        _enum_column(VerificationStatus, "verification_status"), default=VerificationStatus.UNVERIFIED
    )

    # платное продвижение
    is_listing_active: Mapped[bool] = mapped_column(Boolean, default=False)
    listing_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    boosted_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    rating_avg: Mapped[float] = mapped_column(_money(3, 2), default=0)
    reviews_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="specialist_profile")
    portfolio_items: Mapped[list["PortfolioItem"]] = relationship(
        back_populates="specialist", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["Review"]] = relationship(back_populates="specialist", cascade="all, delete-orphan")
    responses: Mapped[list["RequestResponse"]] = relationship(back_populates="specialist")


class PortfolioItem(Base):
    """Фото выполненных работ специалиста."""
    __tablename__ = "portfolio_items"

    id: Mapped[uuid.UUID] = uuid_pk()
    specialist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("specialist_profiles.id", ondelete="CASCADE")
    )
    file_url: Mapped[str] = mapped_column(String(500))
    caption: Mapped[str | None] = mapped_column(String(255), nullable=True)
    moderation_decision: Mapped[ModerationDecision] = mapped_column(
        _enum_column(ModerationDecision, "moderation_decision"), default=ModerationDecision.NEEDS_REVIEW
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    specialist: Mapped["SpecialistProfile"] = relationship(back_populates="portfolio_items")


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = uuid_pk()
    specialist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("specialist_profiles.id", ondelete="CASCADE")
    )
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)  # 1..5
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    specialist: Mapped["SpecialistProfile"] = relationship(back_populates="reviews")


# ──────────────────────────────────────────────────────────────
# Категории и заявки
# ──────────────────────────────────────────────────────────────

class Category(Base):
    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120), unique=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    requests: Mapped[list["ServiceRequest"]] = relationship(back_populates="category")


class ServiceRequest(Base):
    __tablename__ = "service_requests"

    id: Mapped[uuid.UUID] = uuid_pk()
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("categories.id"))

    description: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(String(120), index=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline_note: Mapped[str | None] = mapped_column(String(255), nullable=True)  # свободный текст ("до 15 июля", "срочно")
    budget_from: Mapped[float | None] = mapped_column(_money(10, 2), nullable=True)
    budget_to: Mapped[float | None] = mapped_column(_money(10, 2), nullable=True)
    budget_note: Mapped[str | None] = mapped_column(String(255), nullable=True)  # свободный текст, если не удалось распарсить в budget_from/to
    photos: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    contact_info: Mapped[str] = mapped_column(String(255))

    status: Mapped[RequestStatus] = mapped_column(_enum_column(RequestStatus, "request_status"), default=RequestStatus.DRAFT)
    moderation_decision: Mapped[ModerationDecision] = mapped_column(
        _enum_column(ModerationDecision, "moderation_decision"), default=ModerationDecision.NEEDS_REVIEW
    )
    moderation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    author: Mapped["User"] = relationship(back_populates="requests")
    category: Mapped["Category"] = relationship(back_populates="requests")
    responses: Mapped[list["RequestResponse"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )


class RequestResponse(Base):
    """Отклик специалиста на заявку."""
    __tablename__ = "request_responses"
    __table_args__ = (UniqueConstraint("request_id", "specialist_id", name="uq_request_specialist"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("service_requests.id", ondelete="CASCADE"))
    specialist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("specialist_profiles.id", ondelete="CASCADE")
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_price: Mapped[float | None] = mapped_column(_money(10, 2), nullable=True)
    status: Mapped[ResponseStatus] = mapped_column(_enum_column(ResponseStatus, "response_status"), default=ResponseStatus.SENT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    request: Mapped["ServiceRequest"] = relationship(back_populates="responses")
    specialist: Mapped["SpecialistProfile"] = relationship(back_populates="responses")


# ──────────────────────────────────────────────────────────────
# Жалобы / модерация
# ──────────────────────────────────────────────────────────────

class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[uuid.UUID] = uuid_pk()
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    target_type: Mapped[ComplaintTargetType] = mapped_column(_enum_column(ComplaintTargetType, "complaint_target_type"))
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[ComplaintStatus] = mapped_column(_enum_column(ComplaintStatus, "complaint_status"), default=ComplaintStatus.NEW)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ──────────────────────────────────────────────────────────────
# Платежи
# ──────────────────────────────────────────────────────────────

class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    type: Mapped[PaymentType] = mapped_column(_enum_column(PaymentType, "payment_type"))
    provider: Mapped[PaymentProvider] = mapped_column(_enum_column(PaymentProvider, "payment_provider"))
    provider_transaction_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    amount: Mapped[float] = mapped_column(_money(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default="UAH")
    status: Mapped[PaymentStatus] = mapped_column(_enum_column(PaymentStatus, "payment_status"), default=PaymentStatus.PENDING)

    related_entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)  # напр. "specialist_profile"
    related_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    raw_provider_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="payments")


class Subscription(Base):
    """Подписка специалиста (регулярная монетизация)."""
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = uuid_pk()
    specialist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("specialist_profiles.id", ondelete="CASCADE")
    )
    plan_name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=True)


class Advertisement(Base):
    __tablename__ = "advertisements"

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[AdStatus] = mapped_column(_enum_column(AdStatus, "ad_status"), default=AdStatus.PENDING_APPROVAL)
    approved_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ──────────────────────────────────────────────────────────────
# Безопасность / антифрод
# ──────────────────────────────────────────────────────────────

class BlockListEntry(Base):
    """Блокировка по номеру телефона, IP или Telegram ID."""
    __tablename__ = "blocklist_entries"
    __table_args__ = (UniqueConstraint("target_type", "value", name="uq_block_target_value"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    target_type: Mapped[BlockTargetType] = mapped_column(_enum_column(BlockTargetType, "block_target_type"))
    value: Mapped[str] = mapped_column(String(255), index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RateLimitCounter(Base):
    """
    Учёт лимитов: заявок в сутки, сообщений и т.п.
    Пример: key="requests_per_day", scope=user_id, window_start=00:00 текущих суток.
    """
    __tablename__ = "rate_limit_counters"
    __table_args__ = (UniqueConstraint("key", "scope_id", "window_start", name="uq_rate_limit_window"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(100))          # напр. "requests_per_day"
    scope_id: Mapped[str] = mapped_column(String(100))      # user_id / telegram_id / ip
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    """Журналирование всех значимых действий (пользователей, специалистов, админов)."""
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = uuid_pk()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100))        # напр. "request.created", "user.blocked"
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserAgreementAcceptance(Base):
    """Фиксация согласия с пользовательским соглашением (раздел 10 ТЗ)."""
    __tablename__ = "user_agreement_acceptances"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    agreement_version: Mapped[str] = mapped_column(String(20))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
