"""
HTML-интерфейс админки (раздел 8 ТЗ: «зручна адмінпанель» — Swagger для
JSON API из app/admin/routers/*.py не в счёт, нужен кликабельный интерфейс
для нетехнического модератора). MVP-реализация: FastAPI + Jinja2,
без отдельного фронтенд-проекта (см. ARCHITECTURE §2.5).

Бизнес-логика (одобрение/отклонение/блокировка) намеренно продублирована в
упрощённом виде из app/admin/routers/*.py, а не переиспользует те функции
напрямую — они рассчитаны на JSON-ответы и Pydantic-схемы, здесь же нужны
HTML-редиректы. Если логика модерации усложнится, стоит вынести общую часть
в отдельный сервисный слой, чтобы не поддерживать две копии.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import get_db
from app.admin.ui_auth import (
    COOKIE_NAME,
    CSRF_COOKIE_NAME,
    generate_csrf_token,
    require_admin_ui,
    verify_csrf,
)
from app.config import settings
from app.services.bootstrap import any_admin_exists, create_or_update_admin
from app.models import (
    BlockTargetType,
    Category,
    Complaint,
    ComplaintStatus,
    ModerationDecision,
    RequestStatus,
    ServiceRequest,
    SpecialistProfile,
    User,
    UserRole,
    VerificationStatus,
)
from app.services.audit import log_action
from app.services.auth import create_access_token, verify_password
from app.services.notifications import notify_user
from app.services.security import block_value, is_telegram_user_blocked, is_value_blocked

router = APIRouter(prefix="/admin/ui", tags=["admin:ui"])
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


# ── Первоначальная настройка (для тех, у кого нет доступа к консоли) ────

@router.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request, session: AsyncSession = Depends(get_db)) -> HTMLResponse:
    already_done = await any_admin_exists(session)
    return templates.TemplateResponse(
        "setup.html", {"request": request, "admin": None, "already_done": already_done}
    )


@router.post("/setup")
async def setup_submit(
    request: Request,
    setup_secret: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    session: AsyncSession = Depends(get_db),
):
    already_done = await any_admin_exists(session)
    if already_done:
        return templates.TemplateResponse(
            "setup.html", {"request": request, "admin": None, "already_done": True}
        )

    if not settings.setup_secret or not secrets.compare_digest(setup_secret, settings.setup_secret):
        return templates.TemplateResponse(
            "setup.html",
            {"request": request, "admin": None, "already_done": False, "error": "Неверный setup secret."},
        )

    if len(password) < 8:
        return templates.TemplateResponse(
            "setup.html",
            {"request": request, "admin": None, "already_done": False, "error": "Пароль должен быть от 8 символов."},
        )

    await create_or_update_admin(session, email.strip(), password)
    return RedirectResponse(url="/admin/ui/login", status_code=303)


# ── Логин / логаут ──────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("login.html", {"request": request, "admin": None})


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    session: AsyncSession = Depends(get_db),
):
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or user.role != UserRole.ADMIN or not user.hashed_password or not verify_password(
        password, user.hashed_password
    ):
        return templates.TemplateResponse(
            "login.html", {"request": request, "admin": None, "error": "Неверный email или пароль"}
        )

    if user.is_blocked:
        return templates.TemplateResponse(
            "login.html", {"request": request, "admin": None, "error": "Аккаунт заблокирован"}
        )

    token = create_access_token(user.id, user.role.value)
    response = RedirectResponse(url="/admin/ui/", status_code=303)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=60 * 60 * 12)
    # НЕ httponly — шаблон должен прочитать это же значение и положить в скрытое
    # поле формы (double-submit CSRF-защита, см. app/admin/ui_auth.py).
    response.set_cookie(
        CSRF_COOKIE_NAME, generate_csrf_token(), httponly=False, samesite="lax", max_age=60 * 60 * 12
    )
    return response


@router.get("/logout")
async def logout() -> RedirectResponse:
    response = RedirectResponse(url="/admin/ui/login", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    response.delete_cookie(CSRF_COOKIE_NAME)
    return response


# ── Обработчик "не авторизован" для UI (регистрируется в app/admin/main.py) ──

async def not_authenticated_handler(request: Request, exc: Exception) -> RedirectResponse:
    return RedirectResponse(url="/admin/ui/login", status_code=303)


# ── Дашборд ──────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request, admin: User = Depends(require_admin_ui), session: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    from app.admin.routers.stats import get_stats

    stats = await get_stats(session)  # переиспользуем готовую агрегацию из JSON API
    return templates.TemplateResponse("dashboard.html", {"request": request, "admin": admin, "stats": stats})


# ── Заявки ───────────────────────────────────────────────────────

@router.get("/requests", response_class=HTMLResponse)
async def requests_page(
    request: Request,
    status: str | None = None,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    query = select(ServiceRequest).order_by(ServiceRequest.created_at.desc()).limit(100)
    if status:
        try:
            query = query.where(ServiceRequest.status == RequestStatus(status))
        except ValueError:
            status = None
    items = (await session.execute(query)).scalars().all()

    return templates.TemplateResponse(
        "requests.html", {"request": request, "admin": admin, "items": items, "status_filter": status}
    )


@router.post("/requests/{request_id}/approve")
async def approve_request_ui(
    request_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    service_request = await session.get(ServiceRequest, request_id)
    if service_request is not None:
        service_request.status = RequestStatus.PUBLISHED
        service_request.moderation_decision = ModerationDecision.MANUAL_APPROVED
        await session.commit()
        await log_action(session, "request.approved", actor_user_id=admin.id, entity_type="service_request", entity_id=request_id)

        author = await session.get(User, service_request.author_id)
        if author is not None:
            await notify_user(author.telegram_id, "✅ Ваша заявка прошла проверку и опубликована для специалистов!")

    return RedirectResponse(url="/admin/ui/requests", status_code=303)


@router.post("/requests/{request_id}/reject")
async def reject_request_ui(
    request_id: uuid.UUID,
    notes: str = Form(default=""),
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    service_request = await session.get(ServiceRequest, request_id)
    if service_request is not None:
        service_request.status = RequestStatus.REJECTED
        service_request.moderation_decision = ModerationDecision.MANUAL_REJECTED
        service_request.moderation_notes = notes or None
        await session.commit()
        await log_action(session, "request.rejected", actor_user_id=admin.id, entity_type="service_request", entity_id=request_id, metadata={"notes": notes})

        author = await session.get(User, service_request.author_id)
        if author is not None:
            text = "❌ Ваша заявка отклонена администратором."
            if notes:
                text += f"\nПричина: {notes}"
            await notify_user(author.telegram_id, text)

    return RedirectResponse(url="/admin/ui/requests", status_code=303)


# ── Специалисты ──────────────────────────────────────────────────

@router.get("/specialists", response_class=HTMLResponse)
async def specialists_page(
    request: Request,
    status: str | None = None,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    query = select(SpecialistProfile).order_by(SpecialistProfile.created_at.desc()).limit(100)
    if status:
        try:
            query = query.where(SpecialistProfile.verification_status == VerificationStatus(status))
        except ValueError:
            status = None
    items = (await session.execute(query)).scalars().all()

    return templates.TemplateResponse(
        "specialists.html", {"request": request, "admin": admin, "items": items, "status_filter": status}
    )


@router.post("/specialists/{specialist_id}/approve")
async def approve_specialist_ui(
    specialist_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    profile = await session.get(SpecialistProfile, specialist_id)
    if profile is not None:
        profile.verification_status = VerificationStatus.VERIFIED
        await session.commit()
        await log_action(session, "specialist.verified", actor_user_id=admin.id, entity_type="specialist_profile", entity_id=specialist_id)

        owner = await session.get(User, profile.user_id)
        if owner is not None:
            await notify_user(owner.telegram_id, "✅ Ваша анкета прошла проверку и опубликована! Доступны заявки клиентов: /requests")

    return RedirectResponse(url="/admin/ui/specialists", status_code=303)


@router.post("/specialists/{specialist_id}/reject")
async def reject_specialist_ui(
    specialist_id: uuid.UUID,
    notes: str = Form(default=""),
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    profile = await session.get(SpecialistProfile, specialist_id)
    if profile is not None:
        profile.verification_status = VerificationStatus.REJECTED
        await session.commit()
        await log_action(session, "specialist.rejected", actor_user_id=admin.id, entity_type="specialist_profile", entity_id=specialist_id, metadata={"notes": notes})

        owner = await session.get(User, profile.user_id)
        if owner is not None:
            text = "❌ Ваша анкета отклонена администратором."
            if notes:
                text += f"\nПричина: {notes}"
            await notify_user(owner.telegram_id, text)

    return RedirectResponse(url="/admin/ui/specialists", status_code=303)


# ── Жалобы ───────────────────────────────────────────────────────

@router.get("/complaints", response_class=HTMLResponse)
async def complaints_page(
    request: Request,
    status: str | None = None,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    query = select(Complaint).order_by(Complaint.created_at.desc()).limit(100)
    if status:
        try:
            query = query.where(Complaint.status == ComplaintStatus(status))
        except ValueError:
            status = None
    items = (await session.execute(query)).scalars().all()

    return templates.TemplateResponse(
        "complaints.html", {"request": request, "admin": admin, "items": items, "status_filter": status}
    )


@router.post("/complaints/{complaint_id}/resolve")
async def resolve_complaint_ui(
    complaint_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    complaint = await session.get(Complaint, complaint_id)
    if complaint is not None:
        complaint.status = ComplaintStatus.RESOLVED
        complaint.resolved_at = datetime.now(timezone.utc)
        complaint.resolved_by_admin_id = admin.id
        await session.commit()
        await log_action(session, "complaint.resolved", actor_user_id=admin.id, entity_type="complaint", entity_id=complaint_id)

    return RedirectResponse(url="/admin/ui/complaints", status_code=303)


@router.post("/complaints/{complaint_id}/dismiss")
async def dismiss_complaint_ui(
    complaint_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    complaint = await session.get(Complaint, complaint_id)
    if complaint is not None:
        complaint.status = ComplaintStatus.DISMISSED
        complaint.resolved_at = datetime.now(timezone.utc)
        complaint.resolved_by_admin_id = admin.id
        await session.commit()
        await log_action(session, "complaint.dismissed", actor_user_id=admin.id, entity_type="complaint", entity_id=complaint_id)

    return RedirectResponse(url="/admin/ui/complaints", status_code=303)


# ── Пользователи ─────────────────────────────────────────────────

@router.get("/users", response_class=HTMLResponse)
async def users_page(
    request: Request, admin: User = Depends(require_admin_ui), session: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    items = (await session.execute(select(User).order_by(User.created_at.desc()).limit(200))).scalars().all()
    return templates.TemplateResponse("users.html", {"request": request, "admin": admin, "items": items})


@router.post("/users/{user_id}/block")
async def block_user_ui(
    user_id: uuid.UUID,
    reason: str = Form(default=""),
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    user = await session.get(User, user_id)
    if user is not None:
        user.is_blocked = True
        user.blocked_reason = reason or None
        user.blocked_at = datetime.now(timezone.utc)
        await session.commit()

        if not await is_telegram_user_blocked(session, user.telegram_id):
            await block_value(session, BlockTargetType.TELEGRAM_ID, str(user.telegram_id), reason or None)
        if user.phone and not await is_value_blocked(session, BlockTargetType.PHONE, user.phone):
            await block_value(session, BlockTargetType.PHONE, user.phone, reason or None)

        await log_action(session, "user.blocked", actor_user_id=admin.id, entity_type="user", entity_id=user_id, metadata={"reason": reason})

    return RedirectResponse(url="/admin/ui/users", status_code=303)


@router.post("/users/{user_id}/unblock")
async def unblock_user_ui(
    user_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    user = await session.get(User, user_id)
    if user is not None:
        user.is_blocked = False
        user.blocked_reason = None
        user.blocked_at = None
        await session.commit()
        await log_action(session, "user.unblocked", actor_user_id=admin.id, entity_type="user", entity_id=user_id)

    return RedirectResponse(url="/admin/ui/users", status_code=303)


# ── Категории ────────────────────────────────────────────────────
# Без хотя бы одной активной категории бот не даёт создать заявку
# (app/bot/handlers/requests.py: "Категории пока не настроены") — поэтому
# это отдельная страница, а не JSON-only API, несмотря на то, что раздел
# невелик.

@router.get("/categories", response_class=HTMLResponse)
async def categories_page(
    request: Request, admin: User = Depends(require_admin_ui), session: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    items = (await session.execute(select(Category).order_by(Category.name))).scalars().all()
    return templates.TemplateResponse("categories.html", {"request": request, "admin": admin, "items": items})


@router.post("/categories/create")
async def create_category_ui(
    name: str = Form(...),
    slug: str = Form(...),
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    name = name.strip()
    slug = slug.strip().lower()
    if name and slug:
        category = Category(name=name, slug=slug, is_active=True)
        session.add(category)
        try:
            await session.commit()
            await log_action(session, "category.created", actor_user_id=admin.id, entity_type="category", entity_id=category.id)
        except IntegrityError:
            await session.rollback()  # категория с таким именем/slug уже существует — молча пропускаем

    return RedirectResponse(url="/admin/ui/categories", status_code=303)


@router.post("/categories/{category_id}/toggle")
async def toggle_category_ui(
    category_id: uuid.UUID,
    admin: User = Depends(require_admin_ui),
    session: AsyncSession = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
) -> RedirectResponse:
    category = await session.get(Category, category_id)
    if category is not None:
        category.is_active = not category.is_active
        await session.commit()
        await log_action(session, "category.toggled", actor_user_id=admin.id, entity_type="category", entity_id=category_id, metadata={"is_active": category.is_active})

    return RedirectResponse(url="/admin/ui/categories", status_code=303)
