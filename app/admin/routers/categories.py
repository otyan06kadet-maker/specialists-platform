from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import CategoryIn, CategoryOut
from app.models import Category, User
from app.services.audit import log_action

router = APIRouter(prefix="/admin/categories", tags=["admin:categories"], dependencies=[RequireAdmin])


@router.get("", response_model=list[CategoryOut])
async def list_categories(session: AsyncSession = DbSession) -> list[Category]:
    result = await session.execute(select(Category).order_by(Category.name))
    return list(result.scalars().all())


@router.post("", response_model=CategoryOut)
async def create_category(
    payload: CategoryIn, session: AsyncSession = DbSession, admin: User = Depends(get_current_admin)
) -> Category:
    category = Category(name=payload.name, slug=payload.slug, is_active=payload.is_active)
    session.add(category)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category with this name/slug already exists")

    await log_action(session, "category.created", actor_user_id=admin.id, entity_type="category", entity_id=category.id)
    return category


@router.patch("/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    category.name = payload.name
    category.slug = payload.slug
    category.is_active = payload.is_active
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category with this name/slug already exists")

    await log_action(session, "category.updated", actor_user_id=admin.id, entity_type="category", entity_id=category.id)
    return category


@router.delete("/{category_id}")
async def delete_category(
    category_id: uuid.UUID, session: AsyncSession = DbSession, admin: User = Depends(get_current_admin)
) -> dict[str, bool]:
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    await session.delete(category)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Нельзя удалить категорию — есть заявки, ссылающиеся на неё. Сначала деактивируйте её (is_active=false).",
        )
    await log_action(session, "category.deleted", actor_user_id=admin.id, entity_type="category", entity_id=category_id)
    return {"deleted": True}
